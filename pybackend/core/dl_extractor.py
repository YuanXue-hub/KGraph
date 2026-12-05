"""基于深度学习的知识抽取：加载已训练 BiLSTM-CRF + 神经关系分类模型做真实推理。

流程：加载模型 → 分句 → NER 推理解码 → 类型/置信度/topN/去重过滤 →
（可选）关系分类 → 本体对齐 → 输出 {entities, relations, metrics}。

未找到训练模型时返回空结果并提示，绝不回退随机权重或词典。
"""
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from core.dl_dataset import split_sentences
from core.dl_engine import load_model, predict_entities, predict_relations

# 细分类 → 大类映射（用于 entityTypes 输出过滤，不做实体类型细分）
_BROAD_TO_BASE: Dict[str, str] = {
    "人物": "人物", "官职": "人物",
    "地点": "地点", "国家": "地点", "城市": "地点",
    "组织": "组织", "机构": "组织", "朝代": "组织",
    "时间": "时间", "日期": "时间",
    "概念": "概念", "作品": "概念", "文献": "概念", "法律": "概念", "政策": "概念",
    "技术": "技术", "产品": "技术", "艺术品": "技术",
    "事件": "事件", "战争": "事件", "奖项": "事件",
    "金额": "概念",  # 金额同时按「概念/时间」宽放
}


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _is_relation_enabled(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, bool):
        return value
    return str(value).strip() not in ("否", "false", "False", "0", "off", "OFF")


def _type_allowed(pred_type: str, enabled_types: List[str]) -> bool:
    """按用户勾选的类型（经大类映射）判断是否保留该预测类型。"""
    if not enabled_types:
        return True
    if pred_type in enabled_types:
        return True

    allowed_broad = set()
    for entity_type in enabled_types:
        allowed_broad.add(_BROAD_TO_BASE.get(entity_type, entity_type))
        if entity_type == "金额":
            allowed_broad.update({"概念", "时间"})
    return _BROAD_TO_BASE.get(pred_type, pred_type) in allowed_broad


def align_to_ontology(entities: List[Dict[str, Any]],
                      relations: List[Dict[str, Any]],
                      ontology: Optional[Dict[str, Any]]) -> None:
    """将抽取的实体类型对齐到当前图谱模型的本体 schema。"""
    if not ontology:
        return
    ontology_entities = ontology.get("entities", [])
    if not ontology_entities:
        return

    onto_types = {e.get("name", "") for e in ontology_entities if e.get("name")}
    type_aliases = {
        "人物": ["人物", "人", "人员", "Person", "PER"],
        "地点": ["地点", "位置", "地方", "Location", "LOC"],
        "组织": ["组织", "机构", "单位", "Organization", "ORG"],
        "时间": ["时间", "日期", "Time", "DATE"],
        "概念": ["概念", "术语", "Concept"],
        "技术": ["技术", "方法", "Technology", "Method"],
        "事件": ["事件", "Event"],
    }

    for entity in entities:
        dl_type = entity.get("type", "")
        aliases = type_aliases.get(dl_type, [dl_type])
        matched = None
        for alias in aliases:
            if alias in onto_types:
                matched = alias
                break
        if matched:
            entity["ontologyType"] = matched
        else:
            for onto_type in onto_types:
                if dl_type in onto_type or onto_type in dl_type:
                    matched = onto_type
                    break
            entity["ontologyType"] = matched or dl_type


def _empty_result(model_version: str) -> Dict[str, Any]:
    return {
        "entities": [],
        "relations": [],
        "metrics": {
            "totalEntities": 0,
            "totalRelations": 0,
            "typeDistribution": {},
            "avgConfidence": 0.0,
            "modelArchitecture": "BiLSTM-CRF",
            "embeddingDim": 0,
            "hiddenDim": 0,
            "modelVersion": model_version,
            "trainedModel": False,
            "relationModel": False,
            "message": "未找到可用训练模型，请先在「模型训练」中完成训练并选择对应模型版本",
        },
    }


def extract(text: str, dl_config: Dict[str, Any],
            ontology: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """深度学习知识抽取主入口。"""
    config = dl_config or {}
    model_version = str(config.get("modelVersion") or "").strip()

    if not text or not text.strip():
        return _empty_result(model_version)

    model = load_model(model_version)
    if model is None:
        return _empty_result(model_version)

    architecture = str(model.meta.get("architecture") or "BiLSTM-CRF")

    # ---- 配置 ----
    raw_types = config.get("entityTypes") or []
    enabled_types = [str(t) for t in raw_types] if isinstance(raw_types, (list, tuple)) else []
    confidence_threshold = _as_float(config.get("confidenceThreshold"), 0.5)
    max_entities = max(1, _as_int(config.get("maxEntities"), 50))
    enable_relation = _is_relation_enabled(config.get("enableRelation"))
    relation_threshold = _as_float(config.get("relationThreshold"), 0.3)
    window_size = max(1, _as_int(config.get("windowSize"), 5))

    # ---- 分句 + NER 推理 ----
    sentences = split_sentences(text)
    candidates: List[Dict[str, Any]] = []
    search_from = 0
    for sentence_idx, sentence in enumerate(sentences):
        position = text.find(sentence, search_from)
        if position < 0:
            position = search_from
        search_from = position + len(sentence)

        for entity in predict_entities(model, sentence):
            name = entity.get("name", "")
            if not name:
                continue
            candidates.append({
                "name": name,
                "type": entity["type"],
                "start": position + entity["start"],
                "end": position + entity["end"],
                "confidence": entity["confidence"],
                "properties": {
                    "confidence": entity["confidence"],
                    "source": architecture,
                },
                "_local_start": entity["start"],
                "_local_end": entity["end"],
                "_sentence_idx": sentence_idx,
                "_sentence": sentence,
            })

    # ---- 类型 / 置信度过滤 ----
    filtered = [
        entity for entity in candidates
        if _type_allowed(entity["type"], enabled_types)
        and entity["confidence"] >= confidence_threshold
    ]

    # ---- topN（按置信度） ----
    if len(filtered) > max_entities:
        filtered.sort(key=lambda item: item["confidence"], reverse=True)
        filtered = filtered[:max_entities]

    # ---- 去重（name + type，保留最高置信度） ----
    deduped: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for entity in sorted(filtered, key=lambda item: item["confidence"], reverse=True):
        key = (entity["name"], entity["type"])
        if key not in deduped:
            deduped[key] = entity
    entities: List[Dict[str, Any]] = list(deduped.values())

    # ---- 关系抽取 ----
    relations: List[Dict[str, Any]] = []
    if enable_relation and model.relation is not None and len(sentences) > 0:
        by_sentence: Dict[int, List[Dict[str, Any]]] = {}
        for entity in entities:
            by_sentence.setdefault(entity["_sentence_idx"], []).append(entity)

        for sentence_idx in sorted(by_sentence):
            sentence = sentences[sentence_idx]
            local_entities = [
                {
                    "name": entity["name"],
                    "type": entity["type"],
                    "start": entity["_local_start"],
                    "end": entity["_local_end"],
                }
                for entity in by_sentence[sentence_idx]
            ]
            for relation in predict_relations(
                model, sentence, local_entities, window_size, relation_threshold
            ):
                relations.append({
                    "head": relation["head"],
                    "relation": relation["relation"],
                    "tail": relation["tail"],
                    "confidence": relation["confidence"],
                    "properties": {
                        "confidence": relation["confidence"],
                        "headType": relation.get("headType", ""),
                        "tailType": relation.get("tailType", ""),
                        "source": "NeuralRelClassifier",
                    },
                })

    # ---- 本体对齐 ----
    align_to_ontology(entities, relations, ontology)

    # ---- 清理内部字段 ----
    for entity in entities:
        entity.pop("start", None)
        entity.pop("end", None)
        entity.pop("_local_start", None)
        entity.pop("_local_end", None)
        entity.pop("_sentence_idx", None)
        entity.pop("_sentence", None)
        if "ontologyType" in entity:
            entity["type"] = entity.pop("ontologyType")

    # ---- 指标 ----
    type_counter = Counter(entity["type"] for entity in entities)
    avg_confidence = (
        sum(entity.get("confidence", 0.0) for entity in entities) / len(entities)
        if entities else 0.0
    )
    if model.kind == "bert":
        embed_dim = int(model.model_config.get("embed_dim", 768) or 768)
        hidden_dim = int(model.model_config.get("hidden_dim", 768) or 768)
    else:
        embed_dim = int(model.model_config.get("embed_dim", 0))
        hidden_dim = int(model.model_config.get("hidden_dim", 0))
    metrics = {
        "totalEntities": len(entities),
        "totalRelations": len(relations),
        "typeDistribution": dict(type_counter),
        "avgConfidence": round(avg_confidence, 4),
        "modelArchitecture": architecture,
        "embeddingDim": embed_dim,
        "hiddenDim": hidden_dim,
        "modelVersion": model_version,
        "trainedModel": True,
        "relationModel": model.relation is not None,
    }

    return {
        "entities": entities,
        "relations": relations,
        "metrics": metrics,
    }
