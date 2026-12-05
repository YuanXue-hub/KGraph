"""深度学习抽取的数据转换层。

把前端标注数据（句子内字符偏移 + 实体/关系）转换为：
- 字符级 BIO 序列标注样本（NER）
- 关系分类样本（正例来自标注关系，同句未标注实体对作为 no_relation 负例）

分句规则与前端标注页严格一致：
    text.split(/(?<=[。！？；])/).map(s => s.trim()).filter(Boolean)
"""
import random
import re
from typing import Any, Dict, List, Optional, Tuple

# 与前端 DataAnnotation 一致的分句正则（后向断言，分隔符保留在句尾）
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？；])")


def split_sentences(text: str) -> List[str]:
    """按前端规则分句：句末标点后切分、trim、过滤空串。"""
    if not text:
        return []
    return [s.strip() for s in _SENTENCE_SPLIT_RE.split(text) if s.strip()]


def resolve_entity_span(sentence: str, entity: Dict[str, Any]) -> Optional[Tuple[int, int]]:
    """解析实体在句子内的字符区间。

    优先使用标注的 start/end（句子内偏移），越界时回退到 sentence.find(entity.text)。
    返回 (start, end)；无法定位返回 None。
    """
    if not sentence:
        return None
    start = entity.get("start")
    end = entity.get("end")
    try:
        if start is not None and end is not None:
            start_i, end_i = int(start), int(end)
            if 0 <= start_i < end_i <= len(sentence):
                return start_i, end_i
    except (TypeError, ValueError):
        pass

    text = entity.get("text")
    if text:
        idx = sentence.find(str(text))
        if idx >= 0:
            return idx, idx + len(str(text))
    return None


def _entity_type(entity: Dict[str, Any]) -> str:
    return str(entity.get("type") or "").strip()


def _locate_entity(sentences: List[str], entity: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """确定实体所属句子与句子内 span（sentenceIdx 优先，缺失时按文本回退）。"""
    if not sentences:
        return None
    sentence_idx = entity.get("sentenceIdx")
    try:
        sentence_idx = int(sentence_idx) if sentence_idx is not None else None
    except (TypeError, ValueError):
        sentence_idx = None

    if sentence_idx is not None and 0 <= sentence_idx < len(sentences):
        span = resolve_entity_span(sentences[sentence_idx], entity)
        if span is not None:
            return {
                "sentence_idx": sentence_idx,
                "start": span[0],
                "end": span[1],
            }

    text = entity.get("text")
    if text:
        for i, sentence in enumerate(sentences):
            span = resolve_entity_span(sentence, {"text": text})
            if span is not None:
                return {
                    "sentence_idx": i,
                    "start": span[0],
                    "end": span[1],
                }
    return None


def build_ner_samples(text: str, entities: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """构建字符级 BIO 样本。

    Returns:
        (samples, entity_types)
        samples: [{chars, tags, sentence_idx}]
        entity_types: 标注数据中实际出现的类型（排序后，不含 O）
    """
    sentences = split_sentences(text)
    entity_types = sorted({_entity_type(e) for e in (entities or []) if _entity_type(e)})

    # 每个句子一个样本（即使没有实体，也提供 O 上下文）
    samples: List[Dict[str, Any]] = []
    for idx, sentence in enumerate(sentences):
        samples.append({
            "chars": list(sentence),
            "tags": ["O"] * len(sentence),
            "sentence_idx": idx,
        })

    # 按句子归集实体
    entities_by_sentence: Dict[int, List[Tuple[int, int, str]]] = {}
    for ent in entities or []:
        etype = _entity_type(ent)
        if not etype:
            continue
        located = _locate_entity(sentences, ent)
        if located is None:
            continue
        entities_by_sentence.setdefault(located["sentence_idx"], []).append(
            (located["start"], located["end"], etype)
        )

    for sentence_idx, sample in enumerate(samples):
        occupied = [False] * len(sample["chars"])
        # 稳定顺序：按起点排序，保证可复现
        for start, end, etype in sorted(entities_by_sentence.get(sentence_idx, [])):
            if start >= end or end > len(sample["chars"]):
                continue
            if any(occupied[start:end]):
                continue  # 重叠实体跳过
            sample["tags"][start] = f"B-{etype}"
            for pos in range(start + 1, end):
                sample["tags"][pos] = f"I-{etype}"
            for pos in range(start, end):
                occupied[pos] = True

    return samples, entity_types


def _as_int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _find_entity_index(entities: List[Dict[str, Any]], text: Any) -> Optional[int]:
    if not text:
        return None
    target = str(text)
    for idx, ent in enumerate(entities):
        if str(ent.get("text") or "") == target:
            return idx
    return None


def build_relation_samples(
    text: str,
    entities: List[Dict[str, Any]],
    relations: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """构建关系分类样本。

    正例 = 标注关系；负例 = 同句内未被标注为关系的实体对（no_relation）。
    若不存在任何正例，返回空样本与空标签表。
    """
    sentences = split_sentences(text)
    if not sentences or not entities:
        return [], []

    resolved: Dict[int, Dict[str, Any]] = {}
    for idx, ent in enumerate(entities):
        etype = _entity_type(ent)
        located = _locate_entity(sentences, ent)
        if located is None or not etype:
            continue
        resolved[idx] = {
            "sentence_idx": located["sentence_idx"],
            "start": located["start"],
            "end": located["end"],
            "type": etype,
            "text": str(ent.get("text") or ""),
        }

    def _make_sample(head_idx: int, tail_idx: int, label: str) -> Dict[str, Any]:
        head = resolved[head_idx]
        tail = resolved[tail_idx]
        return {
            "sentence_idx": head["sentence_idx"],
            "sentence": sentences[head["sentence_idx"]],
            "head_start": head["start"],
            "head_end": head["end"],
            "head_type": head["type"],
            "tail_start": tail["start"],
            "tail_end": tail["end"],
            "tail_type": tail["type"],
            "head_text": head["text"],
            "tail_text": tail["text"],
            "label": label,
        }

    samples: List[Dict[str, Any]] = []
    positive_pairs: set = set()

    for rel in relations or []:
        label = rel.get("relation")
        if not label:
            continue
        head_idx = _as_int(rel.get("headId"))
        tail_idx = _as_int(rel.get("tailId"))
        if head_idx is None:
            head_idx = _find_entity_index(entities, rel.get("head"))
        if tail_idx is None:
            tail_idx = _find_entity_index(entities, rel.get("tail"))
        if head_idx is None or tail_idx is None or head_idx == tail_idx:
            continue
        if head_idx not in resolved or tail_idx not in resolved:
            continue
        if resolved[head_idx]["sentence_idx"] != resolved[tail_idx]["sentence_idx"]:
            continue
        pair = (head_idx, tail_idx)
        if pair in positive_pairs:
            continue
        positive_pairs.add(pair)
        samples.append(_make_sample(head_idx, tail_idx, str(label)))

    if not positive_pairs:
        return [], []

    # 同句负例：未被标注（任一方向）的实体对
    by_sentence: Dict[int, List[int]] = {}
    for idx, info in resolved.items():
        by_sentence.setdefault(info["sentence_idx"], []).append(idx)

    for sentence_idx in sorted(by_sentence):
        ids = sorted(by_sentence[sentence_idx])
        for head_idx in ids:
            for tail_idx in ids:
                if head_idx == tail_idx:
                    continue
                if (head_idx, tail_idx) in positive_pairs or (tail_idx, head_idx) in positive_pairs:
                    continue
                samples.append(_make_sample(head_idx, tail_idx, "no_relation"))

    labels = sorted({s["label"] for s in samples})
    samples.sort(key=lambda s: (s["sentence_idx"], s["head_start"], s["tail_start"], s["label"]))
    return samples, labels


def build_dataset(
    annotation_data: Dict[str, Any],
    validation_split: float = 0.2,
    seed: int = 42,
) -> Dict[str, Any]:
    """把标注数据切分为训练/验证集（以句子为最小单元，避免同句泄漏）。"""
    text = str(annotation_data.get("text") or "") if isinstance(annotation_data, dict) else ""
    entities = annotation_data.get("entities") if isinstance(annotation_data, dict) else []
    relations = annotation_data.get("relations") if isinstance(annotation_data, dict) else []
    entities = entities if isinstance(entities, list) else []
    relations = relations if isinstance(relations, list) else []

    sentences = split_sentences(text)
    ner_samples, entity_types = build_ner_samples(text, entities)
    rel_samples, relation_labels = build_relation_samples(text, entities, relations)

    val_is_train = True
    if len(sentences) >= 5 and validation_split and validation_split > 0:
        try:
            split = float(validation_split)
        except (TypeError, ValueError):
            split = 0.2
        val_count = int(round(len(sentences) * split))
        if 0 < val_count < len(sentences):
            rng = random.Random(seed)
            indices = list(range(len(sentences)))
            rng.shuffle(indices)
            val_indices = set(indices[:val_count])
            ner_train = [s for s in ner_samples if s["sentence_idx"] not in val_indices]
            ner_val = [s for s in ner_samples if s["sentence_idx"] in val_indices]
            rel_train = [s for s in rel_samples if s["sentence_idx"] not in val_indices]
            rel_val = [s for s in rel_samples if s["sentence_idx"] in val_indices]
            if ner_train and ner_val:
                val_is_train = False
                return {
                    "sentences": sentences,
                    "ner_train": ner_train,
                    "ner_val": ner_val,
                    "rel_train": rel_train,
                    "rel_val": rel_val,
                    "entity_types": entity_types,
                    "relation_labels": relation_labels,
                    "val_is_train": val_is_train,
                }

    # 样本过少 / 验证集为空：退化为全集
    return {
        "sentences": sentences,
        "ner_train": ner_samples,
        "ner_val": ner_samples,
        "rel_train": rel_samples,
        "rel_val": rel_samples,
        "entity_types": entity_types,
        "relation_labels": relation_labels,
        "val_is_train": val_is_train,
    }


def decode_bio_tags(tags: List[str]) -> List[Tuple[int, int, str]]:
    """把 BIO 标签序列解码为 [(start, end, type)]（end 为开区间）。"""
    spans: List[Tuple[int, int, str]] = []
    i = 0
    n = len(tags)
    while i < n:
        tag = tags[i]
        if tag and tag.startswith("B-"):
            etype = tag[2:]
            start = i
            i += 1
            while i < n and tags[i] == f"I-{etype}":
                i += 1
            spans.append((start, i, etype))
        else:
            i += 1
    return spans
