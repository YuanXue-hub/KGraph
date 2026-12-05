"""基于预训练 BERT 的实体对关系分类。

复用同一预训练编码器做实体对分类：句子中在头/尾实体两侧插入 [E1]/[/E1]、[E2]/[/E2]
标记，走 AutoModelForSequenceClassification。标记若 tokenizer 不支持，则作为 additional
special tokens 加入并 resize 词表。
"""
import json
import os
import random
import threading
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import torch

from core.dl_dataset import build_dataset
from core.pretrained_ner import (
    DEFAULT_MODEL_NAME,
    _cfg,
    _cfg_float,
    _cfg_int,
    _cfg_str,
    _parse_list,
    _set_hf_endpoint,
    _load_via_modelscope,
    _batch_indices,
    _linear_warmup_lr,
)

# 关系标记（作为 additional special tokens 加入 tokenizer）
_MARKERS = ["[E1]", "[/E1]", "[E2]", "[/E2]"]

_REL_CACHE: Dict[Any, Tuple[Any, Any]] = {}
_REL_CACHE_LOCK = threading.Lock()


def _load_relation_tokenizer_and_model(model_name: str, num_labels: int) -> Tuple[Any, Any]:
    _set_hf_endpoint()
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    try:
        tokenizer = AutoTokenizer.from_pretrained(model_name)
        model = AutoModelForSequenceClassification.from_pretrained(model_name, num_labels=num_labels)
        return tokenizer, model
    except Exception as hf_error:
        return _load_via_modelscope(model_name, num_labels, hf_error, "rel")


def load_relation_model(model_name: str, num_labels: int) -> Tuple[Any, Any]:
    """懒加载 + 模块级缓存（按 model_name + num_labels）。"""
    model_name = str(model_name or DEFAULT_MODEL_NAME)
    key = ("rel", model_name, int(num_labels))
    with _REL_CACHE_LOCK:
        cached = _REL_CACHE.get(key)
    if cached is not None:
        return cached
    tokenizer, model = _load_relation_tokenizer_and_model(model_name, num_labels)
    with _REL_CACHE_LOCK:
        _REL_CACHE[key] = (tokenizer, model)
    return tokenizer, model


def _build_marked_sentence(sentence: str, head_start: int, head_end: int,
                           tail_start: int, tail_end: int) -> str:
    """在头/尾实体两侧插入 [E1]/[/E1]、[E2]/[/E2] 标记。"""
    boundaries = sorted([
        (int(head_start), "[E1]"), (int(head_end), "[/E1]"),
        (int(tail_start), "[E2]"), (int(tail_end), "[/E2]"),
    ])
    parts: List[str] = []
    prev = 0
    for pos, marker in boundaries:
        pos = max(prev, min(pos, len(sentence)))
        if pos > prev:
            parts.append(sentence[prev:pos])
        parts.append(marker)
        prev = pos
    if prev < len(sentence):
        parts.append(sentence[prev:])
    return "".join(parts)


def encode_entity_pair(sentence: str, head_start: int, head_end: int,
                       tail_start: int, tail_end: int, tokenizer: Any,
                       max_seq_len: int) -> Tuple[List[int], List[int]]:
    """实体对编码：[CLS] 含标记句子 [SEP]，返回 (input_ids, attention_mask)。"""
    marked = _build_marked_sentence(sentence, head_start, head_end, tail_start, tail_end)
    encoding = tokenizer(
        marked,
        truncation=True,
        max_length=int(max_seq_len),
        padding=False,
        add_special_tokens=True,
    )
    return list(encoding["input_ids"]), list(encoding["attention_mask"])


def _collate(batch_x: List[List[int]], batch_mask: List[List[int]],
             labels: List[int], pad_id: int) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    max_len = max(len(x) for x in batch_x)
    input_ids = torch.full((len(batch_x), max_len), pad_id, dtype=torch.long)
    mask = torch.zeros((len(batch_x), max_len), dtype=torch.long)
    label_t = torch.tensor(labels, dtype=torch.long)
    for i, (x, m) in enumerate(zip(batch_x, batch_mask)):
        input_ids[i, :len(x)] = torch.tensor(x, dtype=torch.long)
        mask[i, :len(m)] = torch.tensor(m, dtype=torch.long)
    return input_ids, mask, label_t


def _evaluate_relations(model: Any, tokenizer: Any, id2rel: Dict[int, str],
                        samples: List[Dict[str, Any]], max_seq_len: int) -> Dict[str, float]:
    """验证集关系 P/R/F1（no_relation 不作为正类）。"""
    if not samples:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}

    model.eval()
    true_positive = false_positive = false_negative = 0
    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else 0
    with torch.no_grad():
        for sample in samples:
            input_ids, attn = encode_entity_pair(
                sample["sentence"], sample["head_start"], sample["head_end"],
                sample["tail_start"], sample["tail_end"], tokenizer, max_seq_len,
            )
            ids_t = torch.tensor([input_ids], dtype=torch.long)
            mask_t = torch.tensor([attn], dtype=torch.long)
            logits = model(input_ids=ids_t, attention_mask=mask_t).logits
            pred_idx = int(torch.argmax(logits, dim=-1).item())
            gold_label = sample["label"]
            pred_label = id2rel.get(pred_idx, "no_relation")
            gold_positive = gold_label != "no_relation"
            pred_positive = pred_label != "no_relation"
            if gold_positive and pred_positive and gold_label == pred_label:
                true_positive += 1
            elif gold_positive:
                false_negative += 1
            elif pred_positive:
                false_positive += 1

    precision = true_positive / (true_positive + false_positive) if (true_positive + false_positive) else 0.0
    recall = true_positive / (true_positive + false_negative) if (true_positive + false_negative) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def train_relation(annotation_data: Dict[str, Any], entities_resolved: List[Dict[str, Any]],
                   config: Any, rel_dir: Optional[str] = None,
                   max_seq_len: Optional[int] = None) -> Tuple[str, Dict[str, Any]]:
    """BERT 实体对关系分类微调。

    Returns:
        (rel_dir, rel_metrics)，无正例关系时返回 ("", {})。
    """
    annotation_data = annotation_data if isinstance(annotation_data, dict) else {}
    if not annotation_data.get("text"):
        return "", {}
    entities = _parse_list(annotation_data.get("entities")) or entities_resolved or []
    if not entities:
        return "", {}

    bert_model_name = _cfg_str(config, "bertModelName", DEFAULT_MODEL_NAME)
    if max_seq_len is None:
        max_seq_len = max(16, _cfg_int(config, "maxSeqLen", 128))
    learning_rate = _cfg_float(config, "learningRate", 2e-5)
    epochs = max(1, _cfg_int(config, "epochs", 3))
    batch_size = max(1, _cfg_int(config, "batchSize", 8))
    weight_decay = _cfg_float(config, "weightDecay", 0.01)
    warmup_ratio = min(max(_cfg_float(config, "warmupRatio", 0.1), 0.0), 1.0)
    validation_split = _cfg_float(config, "validationSplit", 0.2)
    random_seed = _cfg_int(config, "randomSeed", 42)
    grad_clip = _cfg_float(config, "gradClip", 1.0)

    torch.manual_seed(random_seed)
    np.random.seed(random_seed)
    rng = random.Random(random_seed)

    dataset = build_dataset(annotation_data, validation_split, random_seed)
    relation_labels: List[str] = dataset["relation_labels"]
    rel_train: List[Dict[str, Any]] = dataset["rel_train"]
    rel_val: List[Dict[str, Any]] = dataset["rel_val"]
    positive_labels = [label for label in relation_labels if label != "no_relation"]
    if not positive_labels or not rel_train:
        return "", {}

    rel2idx = {label: idx for idx, label in enumerate(relation_labels)}
    id2rel = {idx: label for label, idx in rel2idx.items()}
    num_labels = len(relation_labels)

    tokenizer, model = load_relation_model(bert_model_name, num_labels)
    num_added = tokenizer.add_special_tokens({"additional_special_tokens": _MARKERS})
    if num_added > 0:
        model.resize_token_embeddings(len(tokenizer))
    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else 0

    def _prepare(samples: List[Dict[str, Any]]) -> Tuple[List[List[int]], List[List[int]], List[int]]:
        xs: List[List[int]] = []
        masks: List[List[int]] = []
        ys: List[int] = []
        for sample in samples:
            input_ids, attn = encode_entity_pair(
                sample["sentence"], sample["head_start"], sample["head_end"],
                sample["tail_start"], sample["tail_end"], tokenizer, max_seq_len,
            )
            xs.append(input_ids)
            masks.append(attn)
            ys.append(rel2idx[sample["label"]])
        return xs, masks, ys

    train_x, train_mask, train_y = _prepare(rel_train)

    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate, weight_decay=weight_decay)
    total_steps = max(len(_batch_indices(len(train_x), batch_size, False, rng)) * epochs, 1)
    warmup_steps = int(total_steps * warmup_ratio)

    global_step = 0
    for _epoch in range(1, epochs + 1):
        model.train()
        for batch_ids in _batch_indices(len(train_x), batch_size, True, rng):
            lr = _linear_warmup_lr(global_step, learning_rate, warmup_steps)
            for param_group in optimizer.param_groups:
                param_group["lr"] = lr
            x = [train_x[i] for i in batch_ids]
            m = [train_mask[i] for i in batch_ids]
            y = [train_y[i] for i in batch_ids]
            input_ids, mask, labels = _collate(x, m, y, pad_id)
            optimizer.zero_grad()
            outputs = model(input_ids=input_ids, attention_mask=mask, labels=labels)
            loss = outputs.loss
            loss.backward()
            if grad_clip > 0:
                torch.nn.utils.clip_grad_norm_(model.parameters(), grad_clip)
            optimizer.step()
            global_step += 1

    eval_samples = rel_val or rel_train
    if not any(s["label"] != "no_relation" for s in eval_samples):
        eval_samples = rel_train
    rel_metrics = _evaluate_relations(model, tokenizer, id2rel, eval_samples, max_seq_len)
    model.eval()

    if rel_dir is None:
        rel_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "model_store", "bert_rel",
        )
    os.makedirs(rel_dir, exist_ok=True)
    model.save_pretrained(rel_dir)
    tokenizer.save_pretrained(rel_dir)
    with open(os.path.join(rel_dir, "rel_label_map.json"), "w", encoding="utf-8") as fh:
        json.dump({
            "labels": relation_labels,
            "rel2idx": rel2idx,
            "id2rel": {str(k): v for k, v in id2rel.items()},
            "bert_model_name": bert_model_name,
            "num_labels": num_labels,
            "max_seq_len": max_seq_len,
        }, fh, ensure_ascii=False, indent=2)

    return rel_dir, rel_metrics


def predict_relations(model: Any, tokenizer: Any, rel_label_list: List[str],
                      sentence: str, entities: List[Dict[str, Any]],
                      window: int, threshold: float,
                      max_seq_len: Optional[int] = None) -> List[Dict[str, Any]]:
    """对同句候选实体对做关系分类（排除 no_relation，按阈值过滤）。"""
    if model is None or not rel_label_list or len(entities) < 2:
        return []

    id2rel = {i: label for i, label in enumerate(rel_label_list)}
    if max_seq_len is None:
        max_seq_len = tokenizer.model_max_length or 128

    max_dist = max(int(window), 1) * 20
    candidates: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    for head in entities:
        for tail in entities:
            if head is tail:
                continue
            if abs(int(head["start"]) - int(tail["start"])) > max_dist:
                continue
            candidates.append((head, tail))
    if not candidates:
        return []

    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else 0
    model.eval()
    results: List[Dict[str, Any]] = []
    with torch.no_grad():
        for head, tail in candidates:
            input_ids, attn = encode_entity_pair(
                sentence, head["start"], head["end"], tail["start"], tail["end"],
                tokenizer, max_seq_len,
            )
            ids_t = torch.tensor([input_ids], dtype=torch.long)
            mask_t = torch.tensor([attn], dtype=torch.long)
            logits = model(input_ids=ids_t, attention_mask=mask_t).logits
            probs = torch.softmax(logits, dim=-1)[0]
            best = int(torch.argmax(probs).item())
            confidence = float(probs[best].item())
            relation = id2rel.get(best, "no_relation")
            if relation == "no_relation" or confidence < threshold:
                continue
            results.append({
                "head": head["name"],
                "relation": relation,
                "tail": tail["name"],
                "confidence": round(confidence, 4),
                "headType": head["type"],
                "tailType": tail["type"],
            })
    return results


def load_relation_from_dir(rel_dir: str) -> Tuple[Any, Any, List[str], str, int]:
    """从落盘目录加载已微调关系模型（离线，不触发下载）。"""
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    label_map_path = os.path.join(rel_dir, "rel_label_map.json")
    with open(label_map_path, "r", encoding="utf-8") as fh:
        label_map = json.load(fh)
    rel_label_list: List[str] = list(label_map.get("labels") or [])
    bert_model_name = str(label_map.get("bert_model_name") or "")
    max_seq_len = int(label_map.get("max_seq_len") or 128)

    tokenizer = AutoTokenizer.from_pretrained(rel_dir)
    model = AutoModelForSequenceClassification.from_pretrained(rel_dir)
    model.eval()
    return tokenizer, model, rel_label_list, bert_model_name, max_seq_len
