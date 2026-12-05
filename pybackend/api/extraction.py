"""基于 LLM 的知识抽取端点（Semantica 式两阶段流水线）。

抽取逻辑已下沉到 core/extraction_service.py（可复用的 extract_entities /
extract_relations 两个方法），本模块只负责：
  · HTTP 协议层：参数校验、llm_model 动态选模型、异常 → HTTPException
  · 两阶段编排：extract_entities → extract_relations
  · 质量管道兜底（W1/W2/W3/W5）与 Neo4j 写入
  · Pydantic payload → API dict 转换

因果边（causalEdges）不做 LLM 抽取：等图谱构建完成后走图上离线推理。
LLM / KOS / DL / 结构化是四种完全独立的抽取方法，本模块只负责 LLM 抽取。
"""
from __future__ import annotations

import json
import time
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request

from core.extraction_schema import (
    ExtractedEntity,
    ExtractedRelation,
    LlmExtractionPayload,
    TimeAnchor,
)
from core.extraction_service import (
    EntityStageResult,
    extract_entities,
    extract_relations,
    _llm_call_with_retry,
)
from core.extraction_validator import (
    QualityReport,
    run_quality_pipeline,
)
from core.graph_writer import GraphWriter
from core.llm_client import LLMClient
from models.schemas import (
    EntityExtractRequest,
    RelationExtractRequest,
    ExtractionRequest,
    ExtractionResult,
)

router = APIRouter()


# ============================================================================
# 公共：动态选模型 + 调用埋点（主链路与纯计算接口共用，逻辑与主链路原实现一致）
# ============================================================================
def _pick_llm_client(request: Request, llm_model_id: Optional[int]) -> LLMClient:
    """llm_model 表 id 动态构造客户端，无效/未指定则返回服务默认。"""
    if not llm_model_id:
        return request.app.state.llm_client
    try:
        from utils.db.mysql_client import MysqlClient
        row = MysqlClient().get_llm_model_by_id(int(llm_model_id))
        if row and row.get("enabled"):
            return LLMClient({
                "model": {
                    "model_name": row["model_name"],
                    "provider": row.get("provider"),
                    "context_window": row.get("context_window"),
                    "api_key": row["api_key"],
                    "base_url": row["base_url"],
                    "timeout_sec": 300.0,
                    "max_retries": 1,
                }
            })
    except Exception:
        import traceback
        traceback.print_exc()
    return request.app.state.llm_client


def _log_call(user_id: Optional[int], llm_client: LLMClient,
              tokens: int, dur_ms: int) -> None:
    """按实际 LLM 调用逐条埋点（阶段1/阶段2 各 1 条，与评估按指标埋点口径一致）。"""
    try:
        from utils.db.mysql_client import MysqlClient
        model_name = llm_client.model_name if hasattr(llm_client, "model_name") else "unknown"
        MysqlClient().log_request(
            user_id=user_id,
            model_name=model_name,
            total_tokens=tokens,
            duration=dur_ms,
            status="success",
        )
    except Exception:
        pass


# ============================================================================
# 把 Pydantic payload + QualityReport 转成普通 dict（供 API 返回）
# ============================================================================
def _to_api_payload(
    payload: LlmExtractionPayload, rep: QualityReport
) -> Dict[str, Any]:
    def _span_dict(s):
        return {"start": s.start, "end": s.end} if s else None

    def _derived_span(kind: str, idx: int):
        sp = (rep.derived.get(kind) or {}).get(str(idx))
        return {"start": sp[0], "end": sp[1]} if sp else None

    def _ent(e: ExtractedEntity, idx: int) -> Dict[str, Any]:
        return {"name": e.canonicalName, "evidenceText": e.evidenceText,
                "type": e.type, "span": _derived_span("entitySpans", idx),
                "evidenceSpans": [_derived_span("entitySpans", idx)] if _derived_span("entitySpans", idx) else []}

    def _anc(a: TimeAnchor, idx: int) -> Dict[str, Any]:
        return {"evidenceText": a.evidenceText, "type": a.type, "normISO": a.normISO,
                "precision": a.precision, "relativeAnchor": a.relativeAnchor,
                "span": _derived_span("anchorSpans", idx),
                "evidenceSpans": [_derived_span("anchorSpans", idx)] if _derived_span("anchorSpans", idx) else []}

    def _rel(r: ExtractedRelation, idx: int) -> Dict[str, Any]:
        rel = {"head": r.subject, "relation": r.predicate, "tail": r.object,
               "subjectType": r.subjectType, "objectType": r.objectType,
               "vt_from": r.vt_from, "vt_to": r.vt_to,
               "vt_precision_from": r.vt_precision_from,
               "vt_precision_to": r.vt_precision_to,
               "confidence": r.confidence,
               "evidenceText": r.evidenceText,
               "evidenceSpans": ([_derived_span("relationSpans", idx)]
                                 if _derived_span("relationSpans", idx) else [])}
        if getattr(r, "subjectResolution", None):
            rel["subjectResolution"] = r.subjectResolution
        if getattr(r, "objectResolution", None):
            rel["objectResolution"] = r.objectResolution
        return rel

    def _iss(i) -> Dict[str, Any]:
        d: Dict[str, Any] = {"level": i.level, "code": i.code, "message": i.message}
        for k in ("target", "actual", "expected", "evidence", "detail", "suggestion"):
            v = getattr(i, k, None)
            if v is not None:
                d[k] = v
        if getattr(i, "auto_applicable", False):
            d["autoApplicable"] = True
        for k in ("entity_idx", "relation_idx", "causal_idx", "anchor_idx"):
            v = getattr(i, k, None)
            if v is not None:
                d[k] = v
        return d

    # 从 alias_map 还原 coreferenceChains（别名 → 规范名 分组）
    from collections import defaultdict
    grouped: Dict[str, List[str]] = defaultdict(list)
    for alias, canonical in (payload.aliasMap or {}).items():
        grouped[canonical].append(alias)
    coreference_chains = [
        {"canonicalName": c, "aliases": aliases}
        for c, aliases in grouped.items()
    ]

    return {
        "entities": [_ent(e, i) for i, e in enumerate(payload.entities)],
        "timeAnchors": [_anc(a, i) for i, a in enumerate(payload.timeAnchors)],
        "coreferenceChains": coreference_chains,
        "relations": [_rel(r, i) for i, r in enumerate(payload.relations)],
        "causalEdges": [],
        "qualityReport": [_iss(i) for i in rep.issues],
        "qualityStats": rep.stats,
        "derived": rep.derived,
    }


# ============================================================================
# 主 API /api/extract（两阶段：节点 → 关系）
# ============================================================================
@router.post("/api/extract", response_model=ExtractionResult)
def extract(req: ExtractionRequest, request: Request) -> ExtractionResult:
    llm_client = _pick_llm_client(request, req.llmModelId)
    graph_writer: GraphWriter = request.app.state.graph_writer
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="待抽取文本为空")

    t_total = time.time()
    total_tokens = 0
    rep = QualityReport()

    # ---- 阶段1：节点抽取（可复用方法）----
    t_stage = time.time()
    try:
        stage1: EntityStageResult = extract_entities(
            llm_client, text, ontology=req.ontology or None, rep=rep,
        )
    except ValueError as e:
        raise HTTPException(status_code=502, detail=str(e))
    total_tokens += stage1.tokens
    _log_call(req.userId, llm_client, stage1.tokens, int((time.time() - t_stage) * 1000))

    # ---- 阶段2：关系抽取（实体表硬约束，可复用方法）----
    t_stage = time.time()
    try:
        relations, tok2 = extract_relations(
            llm_client, text, stage1, ontology=req.ontology or None, rep=rep,
        )
    except ValueError as e:
        raise HTTPException(status_code=502, detail=str(e))
    total_tokens += tok2
    _log_call(req.userId, llm_client, tok2, int((time.time() - t_stage) * 1000))

    # ---- 组装 payload（原样保留抽取结果，不做任何改写）----
    payload = LlmExtractionPayload(
        docTime=stage1.doc_time,
        entities=stage1.entities,
        timeAnchors=stage1.time_anchors,
        relations=relations,
        causalEdges=[],
        aliasMap=stage1.alias_map,
    )

    # ---- 只读审计（W1 证据 / W2 时态 / W3 同指 / W4 值一致 / W5 引用 / W6 低置信 / W7 类型 / W8 自环 / W9 事件 / W10 改写金丝雀 / W11 重复）
    #      不补边、不改因果、不改写任何答案；全部问题只进 qualityReport
    otypes = [x.get("name") for x in (req.ontology or {}).get("entities", [])
              if isinstance(x, dict) and x.get("name")]
    payload, rep2 = run_quality_pipeline(
        payload, text, anchors=stage1.time_anchors, ontology_types=otypes or None,
    )
    rep.issues.extend(rep2.issues)
    rep.derived.update(rep2.derived)
    for k, v in rep2.stats.items():
        rep.stats[k] = rep.stats.get(k, 0) + v

    # ---- 写入 Neo4j ----
    try:
        write_count = graph_writer.write_llm_extracted(
            payload, model_id=int(req.modelId), doc_id=req.docId,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Neo4j 写入失败: {e}")

    api_dict = _to_api_payload(payload, rep)
    duration_ms = int((time.time() - t_total) * 1000)
    # LLM 调用监控埋点：阶段1/阶段2 已在上方 _log_call 逐条记录，此处不再重复汇总
    return ExtractionResult(
        entities=api_dict["entities"],
        relations=api_dict["relations"],
        timeAnchors=api_dict["timeAnchors"],
        coreferenceChains=api_dict["coreferenceChains"],
        causalEdges=api_dict["causalEdges"],
        qualityReport=api_dict["qualityReport"],
        qualityStats=api_dict["qualityStats"],
        derived=api_dict.get("derived", {}),
        tokenConsumed=total_tokens,
        duration=duration_ms,
        writeCount=write_count,
    )


# ============================================================================
# 纯计算接口（不写库）：分层抽取，供对比实验/分层消融复用
# ============================================================================
def _rebuild_stage1(entity_stage: Dict[str, Any]) -> EntityStageResult:
    """把阶段1 API 输出（dict）重建为 EntityStageResult（Pydantic 校验兜底）。

    注意：schema 已统一为 evidenceText（旧字段 mention / expr / span 已废弃）。
    本函数同时兼容新旧两种输出，避免分层接口因字段改名而 500。
    """
    entities = [
        ExtractedEntity(
            evidenceText=e.get("evidenceText") or e.get("mention")
            or e.get("name") or e.get("canonicalName") or "",
            canonicalName=e.get("name") or e.get("canonicalName") or "",
            type=e.get("type") or "未分类",
        )
        for e in entity_stage.get("entities", [])
        if (e.get("name") or e.get("canonicalName"))
        and (e.get("evidenceText") or e.get("mention") or e.get("name") or e.get("canonicalName"))
    ]
    anchors = [
        TimeAnchor(
            evidenceText=a.get("evidenceText") or a.get("expr") or "",
            type=a.get("type", "UNKNOWN"),
            normISO=a.get("normISO"), precision=a.get("precision", "unknown"),
            relativeAnchor=a.get("relativeAnchor"),
        )
        for a in entity_stage.get("timeAnchors", [])
        if (a.get("evidenceText") or a.get("expr"))
    ]
    return EntityStageResult(
        entities=entities,
        time_anchors=anchors,
        alias_map=entity_stage.get("aliasMap", {}) or {},
        doc_time=entity_stage.get("docTime"),
        tokens=0,  # 阶段1 token 已在其端点记录，此处不重复计
    )


@router.post("/api/extract/entities")
def extract_entities_api(req: EntityExtractRequest, request: Request) -> Dict[str, Any]:
    """阶段1：只抽实体（含时间锚点/指代链归并），纯计算不写库。"""
    llm_client = _pick_llm_client(request, req.llmModelId)
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="待抽取文本为空")

    t0 = time.time()
    rep = QualityReport()
    try:
        stage1 = extract_entities(
            llm_client, text, ontology=req.ontology or None, rep=rep,
        )
    except ValueError as e:
        raise HTTPException(status_code=502, detail=str(e))
    _log_call(req.userId, llm_client, stage1.tokens, int((time.time() - t0) * 1000))

    def _ent(e: ExtractedEntity):
        return {"name": e.canonicalName, "evidenceText": e.evidenceText, "type": e.type,
                "span": None, "evidenceSpans": []}

    def _anc(a: TimeAnchor):
        return {"evidenceText": a.evidenceText, "type": a.type, "normISO": a.normISO,
                "precision": a.precision, "relativeAnchor": a.relativeAnchor,
                "span": None, "evidenceSpans": []}

    return {
        "entities": [_ent(e) for e in stage1.entities],
        "timeAnchors": [_anc(a) for a in stage1.time_anchors],
        "aliasMap": stage1.alias_map,
        "docTime": stage1.doc_time,
        "qualityReport": [{"level": i.level, "code": i.code, "message": i.message}
                          for i in rep.issues],
        "tokenConsumed": stage1.tokens,
        "duration": int((time.time() - t0) * 1000),
    }


@router.post("/api/extract/relations")
def extract_relations_api(req: RelationExtractRequest, request: Request) -> Dict[str, Any]:
    """阶段2：注入阶段1产物抽关系（实体表硬约束），纯计算不写库、不带质量管道。"""
    llm_client = _pick_llm_client(request, req.llmModelId)
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="待抽取文本为空")
    if not req.entityStage or not req.entityStage.get("entities"):
        raise HTTPException(status_code=400, detail="entityStage 为空，请先调用 /api/extract/entities")

    t0 = time.time()
    stage1 = _rebuild_stage1(req.entityStage)
    if not stage1.entities:
        raise HTTPException(status_code=400, detail="entityStage.entities 解析失败")

    try:
        relations, tok2 = extract_relations(
            llm_client, text, stage1, ontology=req.ontology or None,
        )
    except ValueError as e:
        raise HTTPException(status_code=502, detail=str(e))
    _log_call(req.userId, llm_client, tok2, int((time.time() - t0) * 1000))

    # 纯抽取结果：不跑只读审计（W1–W11 只在主链路 /api/extract 执行，这里保留方法原生输出）
    payload = LlmExtractionPayload(
        docTime=stage1.doc_time,
        entities=stage1.entities,
        timeAnchors=stage1.time_anchors,
        relations=relations,
        causalEdges=[],
        aliasMap=stage1.alias_map,
    )
    api_dict = _to_api_payload(payload, QualityReport())
    return {
        "entities": api_dict["entities"],
        "relations": api_dict["relations"],
        "timeAnchors": api_dict["timeAnchors"],
        "causalEdges": [],
        "qualityReport": [],
        "qualityStats": {},
        "tokenConsumed": tok2,
        "duration": int((time.time() - t0) * 1000),
        "writeCount": {},
    }


# ============================================================================
# 结构化抽取：LLM 智能字段映射（根据列名 + 类型定义生成映射建议）
# ============================================================================
@router.post("/api/structure/auto-map")
def auto_map(payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    """LLM 智能映射：根据文件列名与预定义类型，自动生成实体/关系映射建议。

    入参（JSON body）：
      columns:        文件列名列表
      previewRows:    前若干行示例数据（可选，帮助 LLM 理解语义）
      entityTypes:    实体类型名列表
      relationTypes:  [{relationName, sourceEntityName, targetEntityName}] 列表
      llmModelId:     可选，动态指定 LLM
    返回：
      entityMappings / relationMappings（结构与前端字段映射一致）
    """
    columns = [str(c) for c in (payload.get("columns") or [])]
    preview_rows = payload.get("previewRows") or []
    entity_types = [str(e) for e in (payload.get("entityTypes") or [])]
    relation_types = payload.get("relationTypes") or []
    llm_model_id = payload.get("llmModelId")

    if not columns:
        raise HTTPException(status_code=400, detail="列名为空")
    if not entity_types and not relation_types:
        raise HTTPException(status_code=400, detail="本体/图谱类型为空，请先选择本体模型或图谱模型")

    llm_client = _pick_llm_client(request, llm_model_id)

    system = (
        "你是结构化数据字段映射专家。你的任务是根据文件列名（及其示例数据）与预定义的本体类型，"
        "生成字段映射建议。严格只输出 JSON，不要任何解释。"
    )

    cols_desc = ", ".join(columns)
    preview_desc = ""
    if preview_rows:
        try:
            preview_desc = json.dumps(preview_rows[:3], ensure_ascii=False)
        except Exception:
            preview_desc = ""
    ent_desc = ", ".join(entity_types) if entity_types else "（无实体类型）"
    rel_desc = "（无关系类型）"
    if relation_types:
        rel_desc = "\n".join(
            '- {}（{} → {}）'.format(
                r.get("relationName"),
                r.get("sourceEntityName") or "任意",
                r.get("targetEntityName") or "任意",
            )
            for r in relation_types
            if isinstance(r, dict)
        )

    user = (
        "文件列名：{cols}\n\n"
        "示例数据（前几行）：\n{preview}\n\n"
        "可用实体类型：{entities}\n\n"
        "可用关系类型：\n{relations}\n\n"
        "请据此生成字段映射，严格输出如下 JSON（不要 markdown 代码块）：\n"
        '{{"entityMappings": [{{"entityTypeName": "实体类型名", "nameColumn": "作为实体名称的列名", '
        '"propertyMappings": [{{"sourceColumn": "源列名", "targetProperty": "目标属性名"}}]}}], '
        '"relationMappings": [{{"relationTypeName": "关系类型名", "headNameColumn": "头实体列名", '
        '"tailNameColumn": "尾实体列名"}}]}}\n\n'
        "要求：\n"
        "1. nameColumn / headNameColumn / tailNameColumn / sourceColumn 必须取自文件列名。\n"
        "2. entityTypeName / relationTypeName 必须取自上面给出的类型清单，不要杜撰。\n"
        "3. 只映射列名语义明确匹配的字段；无法判断的列不要强行映射。\n"
        "4. 关系映射的 headNameColumn/tailNameColumn 应分别对应关系类型的头/尾实体。\n"
        "5. propertyMappings 可选；若实体类型没有明确的属性列，可省略。\n"
    ).format(
        cols=cols_desc,
        preview=preview_desc or "（无）",
        entities=ent_desc,
        relations=rel_desc,
    )

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]

    t0 = time.time()
    try:
        data, tokens = _llm_call_with_retry(llm_client, messages)
    except ValueError as e:
        raise HTTPException(status_code=502, detail=str(e))

    entity_mappings = data.get("entityMappings") or []
    relation_mappings = data.get("relationMappings") or []
    rel_name_set = {r.get("relationName") for r in relation_types if isinstance(r, dict)}

    def _clean_em(em: Any) -> Dict[str, Any] | None:
        if not isinstance(em, dict):
            return None
        name_col = em.get("nameColumn")
        type_name = em.get("entityTypeName")
        if not name_col or not type_name:
            return None
        if name_col not in columns:
            return None
        if entity_types and type_name not in entity_types:
            return None
        props = []
        for pm in (em.get("propertyMappings") or []):
            if not isinstance(pm, dict):
                continue
            sc, tp = pm.get("sourceColumn"), pm.get("targetProperty")
            if sc and tp and sc in columns:
                props.append({"sourceColumn": sc, "targetProperty": tp})
        out: Dict[str, Any] = {"entityTypeName": type_name, "nameColumn": name_col}
        if props:
            out["propertyMappings"] = props
        return out

    def _clean_rm(rm: Any) -> Dict[str, Any] | None:
        if not isinstance(rm, dict):
            return None
        rt_name = rm.get("relationTypeName")
        head_col = rm.get("headNameColumn")
        tail_col = rm.get("tailNameColumn")
        if not rt_name or not head_col or not tail_col:
            return None
        if head_col not in columns or tail_col not in columns:
            return None
        if rel_name_set and rt_name not in rel_name_set:
            return None
        return {"relationTypeName": rt_name, "headNameColumn": head_col, "tailNameColumn": tail_col}

    cleaned_em = [m for m in (_clean_em(em) for em in entity_mappings) if m]
    cleaned_rm = [m for m in (_clean_rm(rm) for rm in relation_mappings) if m]

    return {
        "entityMappings": cleaned_em,
        "relationMappings": cleaned_rm,
        "tokenConsumed": tokens,
        "duration": int((time.time() - t0) * 1000),
    }
