"""基于预训练 BERT 的 TokenClassification 命名实体识别。

加载 / 微调 / 推理一条链路：用 transformers AutoTokenizer + AutoModelForTokenClassification
做字符级 BIO 序列标注，子词与字符对齐（词首 token 取原 BIO 标签，非首 token 置 -100）。

下载策略：优先 HF 镜像（HF_ENDPOINT=https://hf-mirror.com），失败回退 ModelScope。
"""
import json
import os
import random
import re
import threading
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import torch

from core.dl_dataset import build_dataset, decode_bio_tags

DEFAULT_MODEL_NAME = "hfl/rbt3"

# model_store 目录（与 dl_engine 保持一致；此处本地定义避免循环 import）
MODEL_STORE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "model_store",
)

# 模块级缓存：key -> (tokenizer, model)
_CACHE: Dict[Any, Tuple[Any, Any]] = {}
_CACHE_LOCK = threading.Lock()


# ---------------------------------------------------------------- 配置读取
def _to_snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def _cfg(cfg: Any, key: str, default: Any = None) -> Any:
    if cfg is None:
        return default
    snake = _to_snake(key)
    parts = snake.split("_")
    camel = parts[0] + "".join(p.capitalize() for p in parts[1:])
    candidates = list(dict.fromkeys([key, snake, camel]))
    for candidate in candidates:
        if isinstance(cfg, dict):
            if candidate in cfg and cfg[candidate] is not None:
                return cfg[candidate]
        else:
            if hasattr(cfg, candidate):
                value = getattr(cfg, candidate)
                if value is not None:
                    return value
    extra = getattr(cfg, "model_extra", None)
    if isinstance(extra, dict):
        for candidate in candidates:
            if extra.get(candidate) is not None:
                return extra[candidate]
    return default


def _cfg_int(cfg: Any, key: str, default: int) -> int:
    try:
        return int(_cfg(cfg, key, default))
    except (TypeError, ValueError):
        return default


def _cfg_float(cfg: Any, key: str, default: float) -> float:
    try:
        return float(_cfg(cfg, key, default))
    except (TypeError, ValueError):
        return default


def _cfg_str(cfg: Any, key: str, default: str = "") -> str:
    value = _cfg(cfg, key, default)
    return str(value) if value is not None else default


def _parse_list(value: Any) -> List[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except (ValueError, TypeError):
            return []
    return []


# ---------------------------------------------------------------- 下载与加载
def _set_hf_endpoint() -> None:
    os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")


def _load_via_modelscope(model_name: str, num_labels: int, hf_error: Exception,
                         token_cls: str) -> Tuple[Any, Any]:
    """HF 镜像失败后的 ModelScope 回退；modelscope 未安装则抛出明确错误。"""
    try:
        import modelscope  # noqa: F401
    except ImportError:
        raise RuntimeError(
            f"无法从 hf-mirror.com 下载预训练模型 {model_name}（{hf_error}），"
            "且未安装 modelscope。请确认设置了 HF_ENDPOINT=https://hf-mirror.com，"
            "或安装 modelscope 后重试。"
        )
    try:
        from modelscope import AutoTokenizer as MsTokenizer
        if token_cls == "ner":
            from modelscope import AutoModelForTokenClassification as MsModel
        else:
            from modelscope import AutoModelForSequenceClassification as MsModel
        tokenizer = MsTokenizer.from_pretrained(model_name)
        try:
            model = MsModel.from_pretrained(model_name, num_labels=num_labels)
        except TypeError:
            model = MsModel.from_pretrained(model_name)
        return tokenizer, model
    except Exception as ms_error:
        raise RuntimeError(
            f"预训练模型 {model_name} 下载失败：hf-mirror 报错（{hf_error}），"
            f"modelscope 报错（{ms_error}）。请确认模型名正确且网络可达。"
        )


def _load_tokenizer_and_model(model_name: str, num_labels: int,
                              token_cls: str) -> Tuple[Any, Any]:
    _set_hf_endpoint()
    from transformers import AutoModelForSequenceClassification, AutoModelForTokenClassification, AutoTokenizer

    cls_hf = AutoModelForTokenClassification if token_cls == "ner" else AutoModelForSequenceClassification
    try:
        tokenizer = AutoTokenizer.from_pretrained(model_name)
        model = cls_hf.from_pretrained(model_name, num_labels=num_labels)
        return tokenizer, model
    except Exception as hf_error:
        return _load_via_modelscope(model_name, num_labels, hf_error, token_cls)


def load_tokenizer_and_model(model_name: str, num_labels: int,
                             use_crf: bool = False) -> Tuple[Any, Any]:
    """懒加载 + 模块级缓存（按 model_name + num_labels + use_crf）。"""
    model_name = str(model_name or DEFAULT_MODEL_NAME)
    key = ("ner", model_name, int(num_labels), bool(use_crf))
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
    if cached is not None:
        return cached
    tokenizer, model = _load_tokenizer_and_model(model_name, num_labels, "ner")
    with _CACHE_LOCK:
        _CACHE[key] = (tokenizer, model)
    return tokenizer, model


# ---------------------------------------------------------------- 数据转换
def _tokenize_chars(sentence: str, tokenizer: Any, max_seq_len: int) -> Tuple[List[int], List[Optional[int]]]:
    """按字符切词 + is_split_into_words，返回 (input_ids, word_ids)。"""
    chars = list(sentence)
    encoding = tokenizer(
        chars,
        is_split_into_words=True,
        truncation=True,
        max_length=int(max_seq_len),
        padding=False,
        add_special_tokens=True,
    )
    word_ids = encoding.word_ids()
    input_ids = list(encoding["input_ids"])
    return input_ids, word_ids


def align_labels_with_tokens(sentence: str, tags: List[str], tokenizer: Any,
                             max_seq_len: int) -> Tuple[List[int], List[Any]]:
    """子词对齐：每个字符对应若干 token，词首 token 取原 BIO 标签，非首/特殊 token 置 -100。

    Returns:
        (input_ids, token_labels)，其中 token_labels 元素为 BIO 标签字符串或 -100。
    """
    input_ids, word_ids = _tokenize_chars(sentence, tokenizer, max_seq_len)
    token_labels: List[Any] = []
    prev_word: Optional[int] = None
    for wid in word_ids:
        if wid is None:
            token_labels.append(-100)
        elif wid != prev_word:
            token_labels.append(tags[wid] if wid < len(tags) else -100)
        else:
            token_labels.append(-100)
        prev_word = wid
    return input_ids, token_labels


def _token_preds_to_char_tags(token_preds: List[int], word_ids: List[Optional[int]],
                              id2label: Dict[int, str]) -> List[str]:
    """token 级预测 → 字符级 BIO 标签（每个字符取首个子词 token 的预测）。"""
    num_chars = max((w for w in word_ids if w is not None), default=-1) + 1
    char_tags = ["O"] * max(num_chars, 0)
    prev_word: Optional[int] = None
    for t, wid in enumerate(word_ids):
        if wid is None:
            continue
        if wid != prev_word:
            char_tags[wid] = id2label.get(int(token_preds[t]), "O")
        prev_word = wid
    return char_tags


def _token_preds_to_char_probs(probs: torch.Tensor, token_preds: List[int],
                               word_ids: List[Optional[int]]) -> Dict[int, float]:
    """每个字符的预测置信度（取首个子词 token 在预测标签上的 softmax 概率）。"""
    char_probs: Dict[int, float] = {}
    prev_word: Optional[int] = None
    for t, wid in enumerate(word_ids):
        if wid is None:
            continue
        if wid != prev_word:
            char_probs[wid] = float(probs[t, int(token_preds[t])].item())
        prev_word = wid
    return char_probs


# ---------------------------------------------------------------- 推理
def predict_entities(model: Any, tokenizer: Any, label_list: List[str],
                     sentence: str, max_seq_len: int) -> List[Dict[str, Any]]:
    """单句 NER 推理：子词合并回字符 span，置信度取 span 内 token 概率均值。"""
    if not sentence:
        return []
    input_ids, word_ids = _tokenize_chars(sentence, tokenizer, max_seq_len)
    if not input_ids:
        return []

    id2label = {i: label for i, label in enumerate(label_list)}
    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else 0
    ids_t = torch.tensor([input_ids], dtype=torch.long)
    mask_t = (ids_t != pad_id).long()

    model.eval()
    with torch.no_grad():
        logits = model(input_ids=ids_t, attention_mask=mask_t).logits[0]
        probs = torch.softmax(logits, dim=-1)
        preds = torch.argmax(logits, dim=-1).tolist()

    char_tags = _token_preds_to_char_tags(preds, word_ids, id2label)
    char_probs = _token_preds_to_char_probs(probs, preds, word_ids)

    entities: List[Dict[str, Any]] = []
    for start, end, etype in decode_bio_tags(char_tags):
        confidences = [char_probs.get(p, 0.0) for p in range(start, end)]
        confidence = sum(confidences) / len(confidences) if confidences else 0.0
        entities.append({
            "name": sentence[start:end],
            "type": etype,
            "start": start,
            "end": end,
            "confidence": round(confidence, 4),
        })
    return entities


# ---------------------------------------------------------------- 微调
def _build_label_list(entity_types: List[str]) -> List[str]:
    labels = ["O"]
    for etype in entity_types:
        labels.append(f"B-{etype}")
        labels.append(f"I-{etype}")
    return labels


def _collate(batch_x: List[List[int]], batch_y: List[List[int]],
             pad_id: int) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    max_len = max(len(x) for x in batch_x)
    input_ids = torch.full((len(batch_x), max_len), pad_id, dtype=torch.long)
    mask = torch.zeros((len(batch_x), max_len), dtype=torch.long)
    labels = torch.full((len(batch_x), max_len), -100, dtype=torch.long)
    for i, (x, y) in enumerate(zip(batch_x, batch_y)):
        input_ids[i, :len(x)] = torch.tensor(x, dtype=torch.long)
        mask[i, :len(x)] = 1
        labels[i, :len(y)] = torch.tensor(y, dtype=torch.long)
    return input_ids, mask, labels


def _batch_indices(total: int, batch_size: int, shuffle: bool,
                   rng: random.Random) -> List[List[int]]:
    indices = list(range(total))
    if shuffle:
        rng.shuffle(indices)
    return [indices[i:i + batch_size] for i in range(0, total, batch_size)]


def _linear_warmup_lr(step: int, learning_rate: float, warmup_steps: int) -> float:
    if warmup_steps <= 0:
        return learning_rate
    if step < warmup_steps:
        return learning_rate * (step + 1) / float(warmup_steps)
    return learning_rate


def _evaluate_ner(model: Any, tokenizer: Any, label_list: List[str],
                  samples: List[Dict[str, Any]], max_seq_len: int) -> Dict[str, float]:
    """验证集实体级（span + type 完全匹配）micro P/R/F1。"""
    true_positive = false_positive = false_negative = 0
    for sample in samples:
        sentence = "".join(sample["chars"])
        gold = set(decode_bio_tags(sample["tags"]))
        pred = set(
            (e["start"], e["end"], e["type"])
            for e in predict_entities(model, tokenizer, label_list, sentence, max_seq_len)
        )
        true_positive += len(gold & pred)
        false_positive += len(pred - gold)
        false_negative += len(gold - pred)

    precision = true_positive / (true_positive + false_positive) if (true_positive + false_positive) else 0.0
    recall = true_positive / (true_positive + false_negative) if (true_positive + false_negative) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def train_ner(annotation_data: Dict[str, Any], config: Any,
              model_dir: Optional[str] = None) -> Tuple[str, List[Dict[str, Any]], Dict[str, Any]]:
    """BERT TokenClassification NER 微调。

    Returns:
        (model_dir, history, metrics)，metrics = {loss, precision, recall, f1}（验证集最优 epoch）。
    """
    annotation_data = annotation_data if isinstance(annotation_data, dict) else {}
    text = str(annotation_data.get("text") or "")
    entities = _parse_list(annotation_data.get("entities"))
    if not text.strip() or not entities:
        raise ValueError("标注数据为空，无法训练")

    bert_model_name = _cfg_str(config, "bertModelName", DEFAULT_MODEL_NAME)
    max_seq_len = max(16, _cfg_int(config, "maxSeqLen", 128))
    learning_rate = _cfg_float(config, "learningRate", 2e-5)
    epochs = max(1, _cfg_int(config, "epochs", 3))
    batch_size = max(1, _cfg_int(config, "batchSize", 8))
    weight_decay = _cfg_float(config, "weightDecay", 0.01)
    warmup_ratio = min(max(_cfg_float(config, "warmupRatio", 0.1), 0.0), 1.0)
    validation_split = _cfg_float(config, "validationSplit", 0.2)
    random_seed = _cfg_int(config, "randomSeed", 42)
    grad_clip = _cfg_float(config, "gradClip", 1.0)
    use_crf = bool(_cfg(config, "useCrf", False))

    torch.manual_seed(random_seed)
    np.random.seed(random_seed)
    rng = random.Random(random_seed)

    dataset = build_dataset(annotation_data, validation_split, random_seed)
    sentences = dataset["sentences"]
    entity_types: List[str] = dataset["entity_types"]
    ner_train: List[Dict[str, Any]] = dataset["ner_train"]
    ner_val: List[Dict[str, Any]] = dataset["ner_val"]
    if not sentences or not entity_types or not ner_train:
        raise ValueError("未能从标注数据构建有效的实体训练样本（实体文本与分句结果无法对齐）")

    label_list = _build_label_list(entity_types)
    label2id = {label: idx for idx, label in enumerate(label_list)}
    id2label = {idx: label for label, idx in label2id.items()}
    num_labels = len(label_list)

    tokenizer, model = load_tokenizer_and_model(bert_model_name, num_labels, use_crf=use_crf)
    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else 0

    def _prepare(samples: List[Dict[str, Any]]) -> Tuple[List[List[int]], List[List[int]]]:
        xs: List[List[int]] = []
        ys: List[List[int]] = []
        for sample in samples:
            sentence = "".join(sample["chars"])
            input_ids, token_labels = align_labels_with_tokens(
                sentence, sample["tags"], tokenizer, max_seq_len
            )
            label_ids = [label2id[t] if t != -100 else -100 for t in token_labels]
            xs.append(input_ids)
            ys.append(label_ids)
        return xs, ys

    train_x, train_y = _prepare(ner_train)

    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate, weight_decay=weight_decay)
    total_steps = max(len(_batch_indices(len(train_x), batch_size, False, rng)) * epochs, 1)
    warmup_steps = int(total_steps * warmup_ratio)

    history: List[Dict[str, Any]] = []
    best_state: Optional[Dict[str, torch.Tensor]] = None
    best_metrics: Dict[str, Any] = {"loss": 0.0, "precision": 0.0, "recall": 0.0, "f1": 0.0}
    best_f1 = -1.0
    global_step = 0

    for epoch in range(1, epochs + 1):
        model.train()
        total_loss = 0.0
        total_samples = 0
        for batch_ids in _batch_indices(len(train_x), batch_size, True, rng):
            lr = _linear_warmup_lr(global_step, learning_rate, warmup_steps)
            for param_group in optimizer.param_groups:
                param_group["lr"] = lr
            x = [train_x[i] for i in batch_ids]
            y = [train_y[i] for i in batch_ids]
            input_ids, mask, labels = _collate(x, y, pad_id)
            optimizer.zero_grad()
            outputs = model(input_ids=input_ids, attention_mask=mask, labels=labels)
            loss = outputs.loss
            loss.backward()
            if grad_clip > 0:
                torch.nn.utils.clip_grad_norm_(model.parameters(), grad_clip)
            optimizer.step()
            total_loss += float(loss.item()) * len(batch_ids)
            total_samples += len(batch_ids)
            global_step += 1

        epoch_loss = total_loss / max(total_samples, 1)
        evaluation = _evaluate_ner(model, tokenizer, label_list, ner_val, max_seq_len)
        history.append({
            "epoch": epoch,
            "loss": round(epoch_loss, 4),
            "precision": evaluation["precision"],
            "recall": evaluation["recall"],
            "f1": evaluation["f1"],
        })

        better = evaluation["f1"] > best_f1 or (
            evaluation["f1"] == best_f1 and epoch_loss < best_metrics["loss"]
        )
        if better:
            best_f1 = evaluation["f1"]
            best_metrics = {
                "loss": round(epoch_loss, 4),
                "precision": evaluation["precision"],
                "recall": evaluation["recall"],
                "f1": evaluation["f1"],
            }
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)
    model.eval()

    if model_dir is None:
        model_dir = os.path.join(MODEL_STORE_DIR, "bert_ner")
    os.makedirs(model_dir, exist_ok=True)
    model.save_pretrained(model_dir)
    tokenizer.save_pretrained(model_dir)
    with open(os.path.join(model_dir, "label_map.json"), "w", encoding="utf-8") as fh:
        json.dump({
            "labels": label_list,
            "label2id": label2id,
            "id2label": {str(k): v for k, v in id2label.items()},
            "bert_model_name": bert_model_name,
            "num_labels": num_labels,
            "max_seq_len": max_seq_len,
            "use_crf": bool(use_crf),
        }, fh, ensure_ascii=False, indent=2)

    return model_dir, history, best_metrics


def load_ner_from_dir(model_dir: str) -> Tuple[Any, Any, List[str], str, int]:
    """从落盘目录加载已微调 NER 模型（离线，不触发下载）。"""
    from transformers import AutoModelForTokenClassification, AutoTokenizer

    label_map_path = os.path.join(model_dir, "label_map.json")
    with open(label_map_path, "r", encoding="utf-8") as fh:
        label_map = json.load(fh)
    label_list: List[str] = list(label_map.get("labels") or [])
    bert_model_name = str(label_map.get("bert_model_name") or "")
    max_seq_len = int(label_map.get("max_seq_len") or 128)

    tokenizer = AutoTokenizer.from_pretrained(model_dir)
    model = AutoModelForTokenClassification.from_pretrained(model_dir)
    model.eval()
    return tokenizer, model, label_list, bert_model_name, max_seq_len
