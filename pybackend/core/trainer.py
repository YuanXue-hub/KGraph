"""真实深度学习训练器：字符级 BiLSTM-CRF NER + 神经关系分类。

训练真实执行前向/反向传播，逐 epoch 记录 CRF 负对数似然与验证集实体级 P/R/F1，
并把模型权重、字符表、标签表与元信息落盘到 model_store/<modelVersion>/。
"""
import json
import os
import random
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import torch

from core.dl_dataset import build_dataset, decode_bio_tags
from core.dl_engine import MODEL_STORE_DIR, clear_cache
from core.dl_model import BiLSTMCRF, RelationClassifier

MODEL_ARCHITECTURE = "BiLSTM-CRF"

# 走预训练 BERT 路径的架构（BERT-CRF / SPAN-BERT / BERT-RE 均按同一 NER+RE 流程处理）
BERT_ARCHITECTURES = {"BERT-CRF", "SPAN-BERT", "BERT-RE"}


def _sanitize_version(model_version: str) -> str:
    return re.sub(r"[^A-Za-z0-9_\-]", "_", model_version).strip("_") or "train_unknown"


# ---------------------------------------------------------------- 配置读取
def _to_snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def _cfg(cfg: Any, key: str, default: Any = None) -> Any:
    """兼容 dict / pydantic 对象的取参（同时接受 camelCase 与 snake_case）。"""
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
    # pydantic v2：若模型允许额外字段，则从 model_extra 读取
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
    """entities/relations 可能是 list，也可能是 JSON 字符串。"""
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except (ValueError, TypeError):
            return []
    return []


# ---------------------------------------------------------------- 张量构造
def _build_vocab(sentences: List[str]) -> Dict[str, int]:
    vocab: Dict[str, int] = {"<PAD>": 0, "<UNK>": 1}
    for sentence in sentences:
        for ch in sentence:
            if ch not in vocab:
                vocab[ch] = len(vocab)
    return vocab


def _build_tag2idx(entity_types: List[str]) -> Dict[str, int]:
    tags = ["O"]
    for etype in entity_types:
        tags.append(f"B-{etype}")
        tags.append(f"I-{etype}")
    return {tag: idx for idx, tag in enumerate(tags)}


def _batch_indices(total: int, batch_size: int, shuffle: bool, rng: random.Random) -> List[List[int]]:
    indices = list(range(total))
    if shuffle:
        rng.shuffle(indices)
    return [indices[i:i + batch_size] for i in range(0, total, batch_size)]


def _make_ner_tensors(samples: List[Dict[str, Any]], vocab: Dict[str, int],
                      tag2idx: Dict[str, int]) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    lengths = [len(s["chars"]) for s in samples]
    max_len = max(lengths)
    seqs = torch.zeros(len(samples), max_len, dtype=torch.long)
    tags = torch.zeros(len(samples), max_len, dtype=torch.long)
    mask = torch.zeros(len(samples), max_len, dtype=torch.float)
    for row, sample in enumerate(samples):
        length = lengths[row]
        seqs[row, :length] = torch.tensor(
            [vocab.get(ch, 1) for ch in sample["chars"]], dtype=torch.long
        )
        tags[row, :length] = torch.tensor(
            [tag2idx.get(tag, 0) for tag in sample["tags"]], dtype=torch.long
        )
        mask[row, :length] = 1.0
    return seqs, tags, mask


def _evaluate_ner(model: BiLSTMCRF, samples: List[Dict[str, Any]], vocab: Dict[str, int],
                  tag2idx: Dict[str, int], batch_size: int = 64) -> Dict[str, float]:
    """验证集实体级（span + type 完全匹配）micro P/R/F1。"""
    idx2tag = {idx: tag for tag, idx in tag2idx.items()}
    model.eval()
    true_positive = false_positive = false_negative = 0
    with torch.no_grad():
        for start in range(0, len(samples), batch_size):
            batch = samples[start:start + batch_size]
            seqs, _, mask = _make_ner_tensors(batch, vocab, tag2idx)
            paths = model.decode(seqs, mask)
            for sample, path in zip(batch, paths):
                gold = set(decode_bio_tags(sample["tags"]))
                pred = set(decode_bio_tags([idx2tag.get(i, "O") for i in path]))
                true_positive += len(gold & pred)
                false_positive += len(pred - gold)
                false_negative += len(gold - pred)
    model.train()

    precision = true_positive / (true_positive + false_positive) if (true_positive + false_positive) else 0.0
    recall = true_positive / (true_positive + false_negative) if (true_positive + false_negative) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def _make_rel_tensors(samples: List[Dict[str, Any]], vocab: Dict[str, int],
                      type2idx: Dict[str, int], rel2idx: Dict[str, int]
                      ) -> Tuple[torch.Tensor, ...]:
    lengths = [len(s["sentence"]) for s in samples]
    max_len = max(lengths)
    seqs = torch.zeros(len(samples), max_len, dtype=torch.long)
    for row, sample in enumerate(samples):
        length = lengths[row]
        seqs[row, :length] = torch.tensor(
            [vocab.get(ch, 1) for ch in sample["sentence"]], dtype=torch.long
        )

    head_start = torch.tensor([s["head_start"] for s in samples], dtype=torch.long)
    head_end = torch.tensor([s["head_end"] for s in samples], dtype=torch.long)
    tail_start = torch.tensor([s["tail_start"] for s in samples], dtype=torch.long)
    tail_end = torch.tensor([s["tail_end"] for s in samples], dtype=torch.long)
    head_type = torch.tensor(
        [type2idx.get(s["head_type"], 0) for s in samples], dtype=torch.long
    )
    tail_type = torch.tensor(
        [type2idx.get(s["tail_type"], 0) for s in samples], dtype=torch.long
    )
    dist_bucket = torch.tensor(
        [min(abs(s["head_start"] - s["tail_start"]), 20) for s in samples], dtype=torch.long
    )
    labels = torch.tensor([rel2idx[s["label"]] for s in samples], dtype=torch.long)
    return seqs, head_start, head_end, tail_start, tail_end, head_type, tail_type, dist_bucket, labels


def _evaluate_relations(model: RelationClassifier, samples: List[Dict[str, Any]],
                        vocab: Dict[str, int], type2idx: Dict[str, int],
                        rel2idx: Dict[str, int], idx2rel: Dict[int, str],
                        batch_size: int = 64) -> Dict[str, float]:
    """验证集关系 P/R/F1（no_relation 不作为正类）。"""
    if not samples:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}

    model.eval()
    true_positive = false_positive = false_negative = 0
    with torch.no_grad():
        for start in range(0, len(samples), batch_size):
            batch = samples[start:start + batch_size]
            tensors = _make_rel_tensors(batch, vocab, type2idx, rel2idx)
            logits = model(*tensors[:-1])
            predictions = logits.argmax(dim=-1).tolist()
            for sample, pred_idx in zip(batch, predictions):
                gold_label = sample["label"]
                pred_label = idx2rel.get(pred_idx, "no_relation")
                gold_positive = gold_label != "no_relation"
                pred_positive = pred_label != "no_relation"
                if gold_positive and pred_positive and gold_label == pred_label:
                    true_positive += 1
                elif gold_positive:
                    false_negative += 1
                elif pred_positive:
                    false_positive += 1
    model.train()

    precision = true_positive / (true_positive + false_positive) if (true_positive + false_positive) else 0.0
    recall = true_positive / (true_positive + false_negative) if (true_positive + false_negative) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def _create_optimizer(name: str, parameters, learning_rate: float):
    key = str(name or "Adam").strip().lower()
    if key == "sgd":
        return torch.optim.SGD(parameters, lr=learning_rate)
    if key == "adamw":
        return torch.optim.AdamW(parameters, lr=learning_rate)
    return torch.optim.Adam(parameters, lr=learning_rate)


def _resolve_model_version(train_config: Any, annotation_data: Dict[str, Any]) -> str:
    raw = _cfg(train_config, "modelVersion", None)
    if not raw:
        raw = annotation_data.get("modelVersion")
    if raw:
        return str(raw)

    version = _cfg(train_config, "version", None)
    if version is None:
        version = annotation_data.get("version")
    if version is not None:
        return f"train_{version}"

    task_id = annotation_data.get("taskId")
    if task_id is not None:
        return f"train_{task_id}"
    return "train_unknown"


def _train_bert(annotation_data_norm: Dict[str, Any], entities: List[Any],
                relations: List[Any], train_config: Any, architecture: str,
                safe_version: str, start_time: float) -> Dict[str, Any]:
    """BERT 系列架构的训练路径：BERT-CRF / SPAN-BERT / BERT-RE 走同一 NER+RE 流程。"""
    from core import pretrained_ner, pretrained_relation

    # 修正 BERT 微调学习率：schemas 默认 0.001 是为 BiLSTM 设计，对 BERT 过高（标准 2e-5）
    bert_config = train_config.model_dump() if hasattr(train_config, "model_dump") else (
        dict(train_config) if isinstance(train_config, dict) else {})
    bert_lr = _cfg_float(train_config, "learningRate", 2e-5)
    if bert_lr >= 1e-3:
        bert_lr = 2e-5
    bert_config["learningRate"] = bert_lr

    model_dir = os.path.join(MODEL_STORE_DIR, safe_version)
    os.makedirs(model_dir, exist_ok=True)
    ner_dir = os.path.join(model_dir, "bert_ner")
    rel_dir = os.path.join(model_dir, "bert_rel")

    _, history, ner_metrics = pretrained_ner.train_ner(
        annotation_data_norm, bert_config, model_dir=ner_dir,
    )
    _, rel_metrics = pretrained_relation.train_relation(
        annotation_data_norm, entities, bert_config, rel_dir=rel_dir,
        max_seq_len=max(16, _cfg_int(bert_config, "maxSeqLen", 128)),
    )

    bert_model_name = _cfg_str(train_config, "bertModelName", pretrained_ner.DEFAULT_MODEL_NAME)
    max_seq_len = max(16, _cfg_int(train_config, "maxSeqLen", 128))

    random_seed = _cfg_int(train_config, "randomSeed", 42)
    validation_split = _cfg_float(train_config, "validationSplit", 0.2)
    dataset = build_dataset(annotation_data_norm, validation_split, random_seed)
    entity_types: List[str] = dataset["entity_types"]
    relation_labels: List[str] = dataset["relation_labels"]
    val_is_train: bool = dataset["val_is_train"]

    metrics: Dict[str, Any] = {
        "loss": ner_metrics.get("loss", 0.0),
        "precision": ner_metrics.get("precision", 0.0),
        "recall": ner_metrics.get("recall", 0.0),
        "f1": ner_metrics.get("f1", 0.0),
        "modelArchitecture": architecture,
        "bertModelName": bert_model_name,
    }
    relation_trained = bool(rel_metrics)
    if relation_trained:
        metrics["relationPrecision"] = rel_metrics.get("precision", 0.0)
        metrics["relationRecall"] = rel_metrics.get("recall", 0.0)
        metrics["relationF1"] = rel_metrics.get("f1", 0.0)

    meta: Dict[str, Any] = {
        "architecture": architecture,
        "requested_architecture": architecture,
        "kind": "bert",
        "bert_model_name": bert_model_name,
        "max_seq_len": max_seq_len,
        "entity_types": entity_types,
        "relation_labels": relation_labels,
        "metrics": metrics,
        "val_is_train": val_is_train,
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "model_version": safe_version,
        "relation_trained": relation_trained,
    }
    with open(os.path.join(model_dir, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)

    clear_cache(safe_version)

    duration = int((time.time() - start_time) * 1000)
    return {
        "history": history,
        "metrics": metrics,
        "duration": duration,
        "modelVersion": safe_version,
    }


# ---------------------------------------------------------------- 主入口
def train(annotation_data: Dict[str, Any], train_config: Any) -> Dict[str, Any]:
    """真实训练入口，返回 {history, metrics, duration, modelVersion}。"""
    start_time = time.time()

    annotation_data = annotation_data if isinstance(annotation_data, dict) else {}
    text = str(annotation_data.get("text") or "")
    entities = _parse_list(annotation_data.get("entities"))
    relations = _parse_list(annotation_data.get("relations"))

    if not text.strip() or not entities:
        raise ValueError("标注数据为空，无法训练")

    epochs = max(1, _cfg_int(train_config, "epochs", 10))
    batch_size = max(1, _cfg_int(train_config, "batchSize", 16))
    learning_rate = _cfg_float(train_config, "learningRate", 1e-3)
    embed_dim = max(4, _cfg_int(train_config, "embeddingDim", 64))
    hidden_dim = max(4, _cfg_int(train_config, "hiddenDim", 128))
    dropout = _cfg_float(train_config, "dropout", 0.3)
    optimizer_name = _cfg_str(train_config, "optimizer", "Adam")
    validation_split = _cfg_float(train_config, "validationSplit", 0.2)
    grad_clip = _cfg_float(train_config, "gradClip", 5.0)
    random_seed = _cfg_int(train_config, "randomSeed", 42)
    requested_architecture = _cfg_str(train_config, "architecture", MODEL_ARCHITECTURE)
    model_version = _resolve_model_version(train_config, annotation_data)

    if requested_architecture in BERT_ARCHITECTURES:
        safe_version = _sanitize_version(model_version)
        annotation_data_norm = dict(annotation_data)
        annotation_data_norm["entities"] = entities
        annotation_data_norm["relations"] = relations
        return _train_bert(
            annotation_data_norm, entities, relations, train_config,
            requested_architecture, safe_version, start_time,
        )

    # 可复现
    torch.manual_seed(random_seed)
    np.random.seed(random_seed)
    rng = random.Random(random_seed)

    dataset = build_dataset(annotation_data, validation_split, random_seed)
    sentences = dataset["sentences"]
    entity_types: List[str] = dataset["entity_types"]
    ner_train: List[Dict[str, Any]] = dataset["ner_train"]
    ner_val: List[Dict[str, Any]] = dataset["ner_val"]
    rel_train: List[Dict[str, Any]] = dataset["rel_train"]
    rel_val: List[Dict[str, Any]] = dataset["rel_val"]
    relation_labels: List[str] = dataset["relation_labels"]
    val_is_train: bool = dataset["val_is_train"]

    if not sentences:
        raise ValueError("标注数据为空，无法训练")
    if not entity_types or not ner_train:
        raise ValueError("未能从标注数据构建有效的实体训练样本（实体文本与分句结果无法对齐）")

    vocab = _build_vocab(sentences)
    tag2idx = _build_tag2idx(entity_types)
    idx2tag = {idx: tag for tag, idx in tag2idx.items()}

    # ---------------- NER 训练 ----------------
    ner_model = BiLSTMCRF(len(vocab), len(tag2idx), embed_dim, hidden_dim, dropout)
    ner_optimizer = _create_optimizer(optimizer_name, ner_model.parameters(), learning_rate)

    history: List[Dict[str, Any]] = []
    best_state: Optional[Dict[str, torch.Tensor]] = None
    best_metrics: Dict[str, Any] = {"loss": 0.0, "precision": 0.0, "recall": 0.0, "f1": 0.0}
    best_f1 = -1.0

    for epoch in range(1, epochs + 1):
        ner_model.train()
        total_loss = 0.0
        total_samples = 0
        for batch_ids in _batch_indices(len(ner_train), batch_size, True, rng):
            batch = [ner_train[i] for i in batch_ids]
            seqs, tags, mask = _make_ner_tensors(batch, vocab, tag2idx)
            loss = ner_model(seqs, tags, mask)
            ner_optimizer.zero_grad()
            loss.backward()
            if grad_clip > 0:
                torch.nn.utils.clip_grad_norm_(ner_model.parameters(), grad_clip)
            ner_optimizer.step()
            total_loss += float(loss.item()) * len(batch)
            total_samples += len(batch)

        epoch_loss = total_loss / max(total_samples, 1)
        evaluation = _evaluate_ner(ner_model, ner_val, vocab, tag2idx)
        history.append({
            "epoch": epoch,
            "loss": round(epoch_loss, 4),
            "precision": evaluation["precision"],
            "recall": evaluation["recall"],
            "f1": evaluation["f1"],
        })

        if evaluation["f1"] > best_f1:
            best_f1 = evaluation["f1"]
            best_metrics = {
                "loss": round(epoch_loss, 4),
                "precision": evaluation["precision"],
                "recall": evaluation["recall"],
                "f1": evaluation["f1"],
            }
            best_state = {k: v.detach().cpu().clone() for k, v in ner_model.state_dict().items()}

    if best_state is not None:
        ner_model.load_state_dict(best_state)
    ner_model.eval()

    # ---------------- 关系分类训练 ----------------
    relation_model: Optional[RelationClassifier] = None
    relation_metrics: Dict[str, float] = {}
    positive_labels = [label for label in relation_labels if label != "no_relation"]
    if positive_labels and rel_train:
        rel2idx = {label: idx for idx, label in enumerate(relation_labels)}
        type2idx = {"<UNK>": 0}
        for idx, etype in enumerate(entity_types):
            type2idx[etype] = idx + 1
        idx2rel = {idx: label for label, idx in rel2idx.items()}

        relation_model = RelationClassifier(
            len(vocab), len(type2idx), len(rel2idx), embed_dim, hidden_dim, dropout
        )
        relation_optimizer = _create_optimizer(
            optimizer_name, relation_model.parameters(), learning_rate
        )

        for _epoch in range(1, epochs + 1):
            relation_model.train()
            for batch_ids in _batch_indices(len(rel_train), batch_size, True, rng):
                batch = [rel_train[i] for i in batch_ids]
                tensors = _make_rel_tensors(batch, vocab, type2idx, rel2idx)
                logits = relation_model(*tensors[:-1])
                loss = torch.nn.functional.cross_entropy(logits, tensors[-1])
                relation_optimizer.zero_grad()
                loss.backward()
                if grad_clip > 0:
                    torch.nn.utils.clip_grad_norm_(relation_model.parameters(), grad_clip)
                relation_optimizer.step()

        eval_samples = rel_val or rel_train
        if not any(s["label"] != "no_relation" for s in eval_samples):
            eval_samples = rel_train
        relation_metrics = _evaluate_relations(
            relation_model, eval_samples, vocab, type2idx, rel2idx, idx2rel
        )
        relation_model.eval()

    # ---------------- 落盘 ----------------
    safe_version = re.sub(r"[^A-Za-z0-9_\-]", "_", model_version).strip("_") or "train_unknown"
    model_dir = os.path.join(MODEL_STORE_DIR, safe_version)
    os.makedirs(model_dir, exist_ok=True)

    ner_payload = {
        "state_dict": ner_model.state_dict(),
        "vocab": vocab,
        "tag2idx": tag2idx,
        "model_config": {
            "architecture": MODEL_ARCHITECTURE,
            "embed_dim": embed_dim,
            "hidden_dim": hidden_dim,
            "dropout": dropout,
            "num_tags": len(tag2idx),
        },
    }
    torch.save(ner_payload, os.path.join(model_dir, "ner.pt"))

    if relation_model is not None:
        relation_payload = {
            "state_dict": relation_model.state_dict(),
            "rel2idx": rel2idx,
            "entity_type2idx": type2idx,
            "model_config": {
                "embed_dim": embed_dim,
                "hidden_dim": hidden_dim,
                "dropout": dropout,
                "num_dist_buckets": 21,
            },
        }
        torch.save(relation_payload, os.path.join(model_dir, "relation.pt"))

    metrics: Dict[str, Any] = {
        "loss": best_metrics["loss"],
        "precision": best_metrics["precision"],
        "recall": best_metrics["recall"],
        "f1": best_metrics["f1"],
        "modelArchitecture": MODEL_ARCHITECTURE,
    }
    if relation_model is not None:
        metrics["relationPrecision"] = relation_metrics.get("precision", 0.0)
        metrics["relationRecall"] = relation_metrics.get("recall", 0.0)
        metrics["relationF1"] = relation_metrics.get("f1", 0.0)

    meta = {
        "architecture": MODEL_ARCHITECTURE,
        "requested_architecture": requested_architecture,
        "embed_dim": embed_dim,
        "hidden_dim": hidden_dim,
        "dropout": dropout,
        "optimizer": optimizer_name,
        "epochs": epochs,
        "batch_size": batch_size,
        "learning_rate": learning_rate,
        "entity_types": entity_types,
        "relation_labels": relation_labels,
        "metrics": metrics,
        "val_is_train": val_is_train,
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "model_version": safe_version,
        "train_sentences": len({s["sentence_idx"] for s in ner_train}),
        "val_sentences": len({s["sentence_idx"] for s in ner_val}),
        "relation_trained": relation_model is not None,
    }
    with open(os.path.join(model_dir, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)

    clear_cache(safe_version)

    duration = int((time.time() - start_time) * 1000)
    return {
        "history": history,
        "metrics": metrics,
        "duration": duration,
        "modelVersion": safe_version,
    }
