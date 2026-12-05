"""深度学习推理引擎：按 modelVersion 加载/缓存已训练模型，提供 NER 与关系推理。"""
import json
import os
import re
import threading
from typing import Any, Dict, List, Optional

import torch

from core.dl_model import BiLSTMCRF, RelationClassifier

MODEL_STORE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "model_store",
)

# modelVersion -> TrainedModel
_CACHE: Dict[str, "TrainedModel"] = {}
_CACHE_LOCK = threading.Lock()

# 模型版本名同时用于目录名，仅允许安全字符，防止路径穿越
_VERSION_RE = re.compile(r"^[A-Za-z0-9_\-]+$")


class TrainedModel:
    """一次训练产物在内存中的完整表示。

    kind 为 "bilstm" 或 "bert"。BERT 路径下 ner/relation 分别承载 HF 的
    ner_model/rel_model，BiLSTM 专用的 vocab/tag2idx/rel2idx/type2idx 置空，
    推理改由 ner_model/rel_model/tokenizer/rel_tokenizer/label_list/rel_label_list 完成。
    """

    def __init__(self, ner: BiLSTMCRF, relation: Optional[RelationClassifier],
                 vocab: Dict[str, int], tag2idx: Dict[str, int],
                 rel2idx: Dict[str, int], type2idx: Dict[str, int],
                 model_config: Dict[str, Any], meta: Dict[str, Any],
                 kind: str = "bilstm", tokenizer: Any = None,
                 rel_tokenizer: Any = None, ner_model: Any = None,
                 rel_model: Any = None, label_list: Optional[List[str]] = None,
                 rel_label_list: Optional[List[str]] = None,
                 bert_model_name: str = "", max_seq_len: int = 128):
        self.kind = kind
        self.ner = ner
        self.relation = relation
        self.vocab = vocab
        self.tag2idx = tag2idx
        self.idx2tag = {idx: tag for tag, idx in tag2idx.items()}
        self.rel2idx = rel2idx
        self.idx2rel = {idx: label for label, idx in rel2idx.items()}
        self.type2idx = type2idx
        self.model_config = model_config
        self.meta = meta
        # BERT 路径字段
        self.tokenizer = tokenizer
        self.rel_tokenizer = rel_tokenizer
        self.ner_model = ner_model
        self.rel_model = rel_model
        self.label_list = label_list or []
        self.rel_label_list = rel_label_list or []
        self.bert_model_name = bert_model_name
        self.max_seq_len = max_seq_len


def clear_cache(model_version: Optional[str] = None) -> None:
    """清除模型缓存（训练/覆盖模型后调用）。"""
    with _CACHE_LOCK:
        if model_version is None:
            _CACHE.clear()
        else:
            _CACHE.pop(model_version, None)


BERT_ARCHITECTURES = ("BERT-CRF", "SPAN-BERT", "BERT-RE")


def _read_meta(model_dir: str) -> Dict[str, Any]:
    meta_path = os.path.join(model_dir, "meta.json")
    if os.path.isfile(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return {}
    return {}


def _load_bilstm_model(model_dir: str, meta: Dict[str, Any]) -> Optional["TrainedModel"]:
    ner_path = os.path.join(model_dir, "ner.pt")
    if not os.path.isfile(ner_path):
        return None
    try:
        ner_data = torch.load(ner_path, map_location="cpu", weights_only=False)
        vocab: Dict[str, int] = dict(ner_data.get("vocab") or {})
        tag2idx: Dict[str, int] = dict(ner_data.get("tag2idx") or {})
        model_config: Dict[str, Any] = dict(ner_data.get("model_config") or {})
        if not vocab or not tag2idx:
            return None

        embed_dim = int(model_config.get("embed_dim", 64))
        hidden_dim = int(model_config.get("hidden_dim", 128))
        dropout = float(model_config.get("dropout", 0.3))

        ner = BiLSTMCRF(len(vocab), len(tag2idx), embed_dim, hidden_dim, dropout)
        ner.load_state_dict(ner_data["state_dict"])
        ner.eval()

        relation: Optional[RelationClassifier] = None
        rel2idx: Dict[str, int] = {}
        type2idx: Dict[str, int] = {}
        relation_path = os.path.join(model_dir, "relation.pt")
        if os.path.isfile(relation_path):
            rel_data = torch.load(relation_path, map_location="cpu", weights_only=False)
            rel2idx = dict(rel_data.get("rel2idx") or {})
            type2idx = dict(rel_data.get("entity_type2idx") or {})
            rel_config = dict(rel_data.get("model_config") or model_config)
            if rel2idx and type2idx:
                relation = RelationClassifier(
                    len(vocab),
                    len(type2idx),
                    len(rel2idx),
                    int(rel_config.get("embed_dim", embed_dim)),
                    int(rel_config.get("hidden_dim", hidden_dim)),
                    float(rel_config.get("dropout", dropout)),
                    int(rel_config.get("num_dist_buckets", 21)),
                )
                relation.load_state_dict(rel_data["state_dict"])
                relation.eval()

        return TrainedModel(
            ner=ner,
            relation=relation,
            vocab=vocab,
            tag2idx=tag2idx,
            rel2idx=rel2idx,
            type2idx=type2idx,
            model_config=model_config,
            meta=meta,
            kind="bilstm",
        )
    except Exception:
        return None


def _load_bert_model(model_dir: str, meta: Dict[str, Any]) -> Optional["TrainedModel"]:
    ner_dir = os.path.join(model_dir, "bert_ner")
    rel_dir = os.path.join(model_dir, "bert_rel")
    if not os.path.isdir(ner_dir):
        return None
    try:
        from core import pretrained_ner, pretrained_relation

        tokenizer, ner_model, label_list, bert_model_name, max_seq_len = pretrained_ner.load_ner_from_dir(ner_dir)

        rel_tokenizer = None
        rel_model = None
        rel_label_list: List[str] = []
        if os.path.isdir(rel_dir) and os.path.isfile(os.path.join(rel_dir, "rel_label_map.json")):
            rel_tokenizer, rel_model, rel_label_list, _, rel_max_seq_len = pretrained_relation.load_relation_from_dir(rel_dir)
            max_seq_len = max(max_seq_len, rel_max_seq_len)

        model_config: Dict[str, Any] = {
            "architecture": meta.get("architecture", "BERT-CRF"),
            "embed_dim": 768,
            "hidden_dim": 768,
        }

        return TrainedModel(
            ner=ner_model,
            relation=rel_model,
            vocab={},
            tag2idx={},
            rel2idx={},
            type2idx={},
            model_config=model_config,
            meta=meta,
            kind="bert",
            tokenizer=tokenizer,
            rel_tokenizer=rel_tokenizer,
            ner_model=ner_model,
            rel_model=rel_model,
            label_list=label_list,
            rel_label_list=rel_label_list,
            bert_model_name=bert_model_name,
            max_seq_len=max_seq_len,
        )
    except Exception:
        return None


def load_model(model_version: str) -> Optional["TrainedModel"]:
    """加载指定版本模型；按 meta.architecture 分流 BiLSTM / BERT。"""
    version = str(model_version or "").strip()
    if not version or not _VERSION_RE.match(version):
        return None

    with _CACHE_LOCK:
        cached = _CACHE.get(version)
    if cached is not None:
        return cached

    model_dir = os.path.join(MODEL_STORE_DIR, version)
    if not os.path.isdir(model_dir):
        return None

    meta = _read_meta(model_dir)
    architecture = str(meta.get("architecture") or "")
    if architecture in BERT_ARCHITECTURES:
        trained = _load_bert_model(model_dir, meta)
    else:
        trained = _load_bilstm_model(model_dir, meta)

    if trained is None:
        return None

    with _CACHE_LOCK:
        _CACHE[version] = trained
    return trained


def encode(sentence: str, vocab: Dict[str, int]) -> List[int]:
    """字符序列 → id 序列（未知字符 = 1 UNK）。"""
    return [int(vocab.get(ch, 1)) for ch in sentence]


def _tensor(ids: List[int]) -> torch.Tensor:
    return torch.tensor([ids], dtype=torch.long)


def predict_entities(model: "TrainedModel", sentence: str) -> List[Dict[str, Any]]:
    """单句 NER 推理：按模型类型分发到 BiLSTM 或 BERT 实现。"""
    if model.kind == "bert":
        from core import pretrained_ner
        return pretrained_ner.predict_entities(
            model.ner_model, model.tokenizer, model.label_list, sentence, model.max_seq_len
        )
    return _predict_entities_bilstm(model, sentence)


def _predict_entities_bilstm(model: "TrainedModel", sentence: str) -> List[Dict[str, Any]]:
    """单句 NER 推理（BiLSTM-CRF）：Viterbi 解码 + 发射概率均值置信度。"""
    if not sentence:
        return []
    ids = encode(sentence, model.vocab)
    if not ids:
        return []

    seqs = _tensor(ids)
    mask = torch.ones_like(seqs, dtype=torch.float)
    with torch.no_grad():
        emissions = model.ner.emission_logits(seqs, mask)
        paths = model.ner.decode(seqs, mask)
        probs = torch.softmax(emissions, dim=-1)[0]

    if not paths:
        return []
    path = paths[0]

    entities: List[Dict[str, Any]] = []
    i = 0
    while i < len(path):
        tag = model.idx2tag.get(path[i], "O")
        if tag.startswith("B-"):
            etype = tag[2:]
            start = i
            i += 1
            while i < len(path) and model.idx2tag.get(path[i], "O") == f"I-{etype}":
                i += 1
            end = i
            confidences = [float(probs[pos, path[pos]].item()) for pos in range(start, end)]
            confidence = sum(confidences) / len(confidences) if confidences else 0.0
            entities.append({
                "name": "".join(sentence[start:end]),
                "type": etype,
                "start": start,
                "end": end,
                "confidence": round(confidence, 4),
            })
        else:
            i += 1
    return entities


def predict_relations(model: "TrainedModel", sentence: str, entities: List[Dict[str, Any]],
                      window: int, threshold: float) -> List[Dict[str, Any]]:
    """对同句候选实体对做关系分类（按模型类型分发）。"""
    if model.kind == "bert":
        if model.rel_model is None or len(entities) < 2:
            return []
        from core import pretrained_relation
        return pretrained_relation.predict_relations(
            model.rel_model, model.rel_tokenizer, model.rel_label_list,
            sentence, entities, window, threshold, max_seq_len=model.max_seq_len,
        )
    return _predict_relations_bilstm(model, sentence, entities, window, threshold)


def _predict_relations_bilstm(model: "TrainedModel", sentence: str, entities: List[Dict[str, Any]],
                              window: int, threshold: float) -> List[Dict[str, Any]]:
    """BiLSTM 关系分类：对同句候选实体对做分类（排除 no_relation，按阈值过滤）。"""
    if model.relation is None or len(entities) < 2:
        return []

    ids = encode(sentence, model.vocab)
    if not ids:
        return []

    max_dist = max(int(window), 1) * 20
    candidates: List[Dict[str, Any]] = []
    for head in entities:
        for tail in entities:
            if head is tail:
                continue
            if abs(int(head["start"]) - int(tail["start"])) > max_dist:
                continue
            candidates.append({"head": head, "tail": tail})
    if not candidates:
        return []

    seqs = _tensor(ids)
    head_start = torch.tensor([c["head"]["start"] for c in candidates], dtype=torch.long)
    head_end = torch.tensor([c["head"]["end"] for c in candidates], dtype=torch.long)
    tail_start = torch.tensor([c["tail"]["start"] for c in candidates], dtype=torch.long)
    tail_end = torch.tensor([c["tail"]["end"] for c in candidates], dtype=torch.long)
    head_type = torch.tensor(
        [model.type2idx.get(c["head"]["type"], 0) for c in candidates], dtype=torch.long
    )
    tail_type = torch.tensor(
        [model.type2idx.get(c["tail"]["type"], 0) for c in candidates], dtype=torch.long
    )
    dist_bucket = torch.tensor(
        [min(abs(int(c["head"]["start"]) - int(c["tail"]["start"])), 20) for c in candidates],
        dtype=torch.long,
    )
    seqs = seqs.expand(len(candidates), -1)

    with torch.no_grad():
        logits = model.relation(
            seqs, head_start, head_end, tail_start, tail_end, head_type, tail_type, dist_bucket
        )
        probs = torch.softmax(logits, dim=-1)

    results: List[Dict[str, Any]] = []
    for idx, cand in enumerate(candidates):
        best = int(torch.argmax(probs[idx]).item())
        confidence = float(probs[idx, best].item())
        relation = model.idx2rel.get(best, "no_relation")
        if relation == "no_relation" or confidence < threshold:
            continue
        head = cand["head"]
        tail = cand["tail"]
        results.append({
            "head": head["name"],
            "relation": relation,
            "tail": tail["name"],
            "confidence": round(confidence, 4),
            "headType": head["type"],
            "tailType": tail["type"],
        })
    return results
