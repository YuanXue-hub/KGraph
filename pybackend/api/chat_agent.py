"""智能问答 Agent 接口 —— 流式 SSE 输出思考 / 工具调用 / 正式回答。

LangGraph v1 事件体系：
- on_chain_stream + name="model"  → LLM 流式 token（Command 对象携带 AIMessage）
- on_tool_start / on_tool_end       → 工具调用生命周期
- on_chain_end + name="LangGraph"   → Agent 最终完成
"""

import asyncio
import json
import logging
import time
import random
import traceback
import uuid
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from langchain_deepseek import ChatDeepSeek
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables.config import RunnableConfig, var_child_runnable_config
from langgraph.graph import StateGraph, MessagesState, START, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import interrupt, Command

from core.agent_tools import ALL_TOOLS, create_derived_relation
from core.llm_client import LLMClient
from core.memory_manager import MemoryManager
from core.rule_tools import run_reason
from models.schemas import ChatAgentRequest
from utils.read.read_config import ReadConfig
from utils.db.mysql_client import MysqlClient

logger = logging.getLogger(__name__)

# 自定义 State：在 MessagesState 基础上增加推导关系候选 + 模型 ID（供确认节点写边时使用）
class AgentState(MessagesState):
    model_id: int
    pending_derivations: list

# 模块级单例 checkpointer：同一会话（thread_id=sessionId）跨请求共享 checkpoint，
# 使 interrupt / Command(resume=...) 在「首次流 + resume 流」两次请求间恢复执行。
_checkpointer = MemorySaver()
_TOOLS_BY_NAME = {t.name: t for t in ALL_TOOLS}
TITLE_MAX_CHARS = 20   # AI 生成标题严格上限（中文字符数）
TITLE_RETRY_MAX = 2    # 超长时最多重试次数（不含首次）
TITLE_WAIT_MAX_MS = 10000  # done 之后最多等多少毫秒补发 title 事件（不阻塞用户，标题晚到晚推）

router = APIRouter()
memory_manager = MemoryManager()


async def _invoke_agent_tool(name: str, args: Dict[str, Any], config: Any) -> str:
    """执行单个普通工具，并把异常转成文本回灌给模型。

    工具节点内不能直接抛出工具异常：否则一次参数不合法就会让整轮问答失败，
    模型也失去了根据错误信息自我纠正的机会。
    """
    tool = _TOOLS_BY_NAME.get(name)
    if tool is None:
        return f"未知工具：{name}"
    try:
        content = await tool.ainvoke(args, config=config)
        if hasattr(content, "content"):
            content = content.content
        return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    except Exception as e:
        logger.warning("工具 %s 执行失败: %s", name, e)
        return f"工具调用失败：{type(e).__name__}: {e}"

SYSTEM_PROMPT = """你是一个知识图谱智能问答助手，可以查询知识图谱中的实体、关系和属性信息。

回答规则：
1. 优先使用工具查询图谱数据，基于真实数据回答问题
2. 如果工具返回空结果，如实告知用户未找到相关信息
3. 回答时列出具体的实体名称、类型和关系
4. 回答简洁清晰，使用中文，避免冗余

工具使用策略（重要，必须严格遵守）：
- 一次问答最多调用 3 次工具，达到 3 次后必须给出最终回答
- 工具调用完成后，基于已有结果直接回答，不要继续调用工具"补充"或"验证"信息
- 严禁用"让我继续搜索/查找/发现更多"等理由反复调用工具
- 一次工具调用返回的结果足够回答问题时，立即给出最终回答

工具选择指南：
- 用户问"某类型有哪些实体"（如"人物有哪些""地点有什么"）→ 使用 get_entities_by_type
- 用户搜索特定名称的实体 → 使用 search_entities
- 用户问图谱整体情况 → 使用 get_graph_stats 或 list_entity_types
- 用户问某个实体的详细信息 → 使用 get_entity_detail
- 用户问某个名称的多条记录（同名实体有哪些类型/版本）→ 使用 get_entities_by_name，limit 按问题需要的条数自行决定
- 用户问某个实体的关系 → 使用 get_entity_relations
- 用户问"某实体的 2 跳/多跳相关实体""和 X 有关联的实体还有哪些""X 的关联圈子"（普通关系多跳扩展）
  → 使用 get_entity_neighborhood，只填 start_entity，不填 end_entity（辐射模式），max_hops 按用户说的跳数填、未说则默认 2
- 用户问"A 和 B 之间有什么关联""A 和 B 是怎么联系起来的""A 到 B 的关联路径"（非因果语义的连通性/中间桥接实体）
  → 使用 get_entity_neighborhood，同时填 start_entity 和 end_entity（两点路径模式）
  → 若工具提示未找到路径，可告知用户两者在当前跳数内无关联，不要改用其他工具反复尝试
- 用户问"某事件导致了什么""引发了什么连锁反应""有哪些后续因果影响"（单个事件向外辐射）
  → 【前置步骤】先调用 search_entities 搜索该事件名称，从返回结果中筛选 type 以"事件"开头的事件实体的 canonicalName 作为 start_entity
  → 再调用 get_causal_chain，只填 start_entity，不填 end_entity（辐射模式）
  → 若未找到 type 以"事件"开头的事件实体，直接告知用户"未找到对应的事件实体，请确认事件名称是否正确或检查图谱中是否已抽取该事件"
- 用户问"A 和 B 之间有什么因果关系""A 是怎么传导/影响到 B 的""从 A 到 B 的因果路径"
  → 【前置步骤】先分别调用 search_entities 搜索 A 和 B 的名称，从返回结果中筛选 type 以"事件"开头的事件实体的 canonicalName 分别作为 start_entity 和 end_entity
  → 再调用 get_causal_chain，同时填 start_entity 和 end_entity（两点路径模式）
  → 若 A 或 B 中任意一个未找到 type 以"事件"开头的事件实体，告知用户"未找到[A/B]对应的事件实体，请确认事件名称是否正确或检查图谱中是否已抽取该事件"，并列出当前搜索到的相关静态实体供参考
- 用户明确提到"因果链""因果路径""多跳因果""连锁反应""传导链路"
  → 【前置步骤】先调用 search_entities 确认事件实体存在（type 以"事件"开头），再调用 get_causal_chain
  → 优先使用 get_causal_chain
- 用户问"某年/某时间段内的关系""某实体在某时期发生了什么""X 在 Y 年的状态"等涉及时间维度的问题
  → 使用 query_temporal
  → 时间点查询（"2023 年时""截至 2023"）→ 填 as_of 参数（如 "2023"）
  → 时间范围查询（"2020 到 2025 年间""从 2020 年起"）→ 填 from_time / to_time
  → 限定某实体 → 额外填 entity 参数
- 用户问"该怎么做 / 下一步 / 如何应对 / 依据什么规则 / 有哪些战法"等决策推演类问题
  → 先调用 list_rules 了解可用规则，再调用 reason_with_rules 执行演绎推理
  → reason_with_rules 的 goal 参数填用户的实际意图（如"如何应对敌方威胁"）
  → 基于返回的「命中规则 + 建议 + 依据事实」组织回答，明确指出命中了哪条规则、依据哪些事实

如果用户的问题与图谱无关，可以直接用自己的知识回答。"""


# ========== 会话标题生成（AI 直接产出 ≤20 字，不截断，不合格重试+规则兜底） ==========

_TITLE_LLM_CLIENT: Optional["LLMClient"] = None  # 懒加载单例

def _get_title_llm() -> "LLMClient":
    """懒加载标题生成用的 LLM 客户端（和对话共用同一个模型配置即可）。"""
    global _TITLE_LLM_CLIENT
    if _TITLE_LLM_CLIENT is None:
        model_cfg = ReadConfig().read_config("model")
        # LLMClient 外层需要 {"model": {...}} 结构（与 main.py 中一致），
        # 这里把 read_config("model") 返回的 model 段包进外层 "model" key
        _TITLE_LLM_CLIENT = LLMClient({"model": model_cfg} if model_cfg else {})
    return _TITLE_LLM_CLIENT


def _count_title_chars(text: str) -> int:
    """统计标题的「显示用字数」：中文/全角 1，其他 0.5，向上取整。

    用来校验 AI 输出是否天然在 20 字限制内（不做 substring，仅用于判断是否需要重试/兜底）。
    """
    if not text:
        return 0
    n = 0.0
    for ch in text:
        cp = ord(ch)
        if (
            '\u4e00' <= ch <= '\u9fff'        # CJK 基本汉字
            or '\u3000' <= ch <= '\u303f'      # CJK 标点
            or '\uff00' <= ch <= '\uffef'      # 全角字符
            or '\u3400' <= ch <= '\u4dbf'      # CJK 扩展 A
            or cp >= 0x20000                   # CJK 扩展 B+（非常用字）
        ):
            n += 1.0
        elif ch.isspace():
            continue
        else:
            n += 0.5
    return int(n) if n == int(n) else int(n) + 1


def _normalize_title_output(raw: str) -> str:
    """对 AI 输出做规范化（去前缀/引号/空白/换行），但不截断字数。"""
    if not raw:
        return ""
    t = raw.strip()
    # 去掉前后成对的引号/书名号/括号，不影响语义
    for lq, rq in [('《', '》'), ('「', '」'), ('"', '"'), ('“', '”'), ('(', ')'), ('（', '）'), ('<', '>')]:
        if len(t) >= 2 and t.startswith(lq) and t.endswith(rq):
            t = t[1:-1].strip()
    # 只取第一行
    if '\n' in t:
        t = t.split('\n', 1)[0].strip()
    # 去掉常见前缀 "标题："/ "话题：" 之类
    for prefix in ('标题：', '标题:', '话题：', '话题:', '摘要：', '摘要:', '主题：', '主题:'):
        if t.startswith(prefix):
            t = t[len(prefix):].strip()
            break
    # 去掉末尾无意义的省略/句号重复
    while t and t[-1] in '。.!！？?~…·':
        if len(t) <= 2:
            break
        t = t[:-1]
    return t.strip()


def _rule_based_title_fallback(user_question: str, ai_answer: str) -> str:
    """当 AI 连续重试仍无法输出合规标题时的规则兜底（不用 AI 任何内容，避免 substring 截断 AI 输出）。

    策略：直接取用户提问原文前 15 个 CJK 字符 + 超过则加"…"。
    兜底标题也保证 ≤ 20 字（15 + 省略号 1 = 16）。
    """
    src = (user_question or "").strip()
    if not src:
        src = (ai_answer or "").strip()
    if not src:
        return "新的对话"
    collected = []
    width = 0
    for ch in src:
        cp = ord(ch)
        is_wide = (
            '\u4e00' <= ch <= '\u9fff'
            or '\u3000' <= ch <= '\u303f'
            or '\uff00' <= ch <= '\uffef'
            or '\u3400' <= ch <= '\u4dbf'
            or cp >= 0x20000
        )
        w = 1 if is_wide else 0.5
        if width + w > 15:
            collected.append('…')
            break
        collected.append(ch)
        width += w
    title = ''.join(collected).strip()
    return title or "新的对话"


# ========== 短路优化：短且信息量充足的问题直接作标题（省一次 LLM 调用，秒出） ==========

# 纯寒暄/无信息量词（命中则必须走 AI 生成，不能直接当标题）
_TITLE_GREETING_SET = {
    "你好", "您好", "在吗", "在么", "谢谢", "多谢", "辛苦了", "再见", "拜拜",
    "好的", "好滴", "嗯嗯", "测试", "test", "hi", "hello", "thanks", "thankyou", "ok",
}

def _is_pure_greeting(q: str) -> bool:
    """判断是否纯寒暄：去掉标点和语气助词后，剩余内容仍在寒暄黑名单中（或为空）。"""
    core = q.lower()
    for ch in " \t,，。.!！?？~～:：;；、\"'“”‘’()（）[]【】":
        core = core.replace(ch, "")
    if not core:
        return True
    if core in _TITLE_GREETING_SET:
        return True
    # 再剥一层语气助词（如「你好呀」「谢谢啦」→「你好」「谢谢」）
    stripped = core
    for ch in "呀啊呢吧哟哇啦嘛哦噢嘿哈":
        stripped = stripped.replace(ch, "")
    return stripped in _TITLE_GREETING_SET


def _short_circuit_title(user_question: str) -> Optional[str]:
    """短路判定：问题本身短且有信息量 → 规范化后直接作为标题，不调 LLM。

    任一条件不满足返回 None，继续走 AI 生成：
      ① 宽度字数 4 ~ 18（太短无信息量；上限留 2 字余量，保证规范化后仍 ≤20）
      ② 非纯寒暄/语气词（你好/在吗/谢谢/测试 等）
      ③ 至少含 2 个汉字（纯英文/数字/符号不走短路，交给 AI 提炼）
    """
    q = (user_question or "").strip()
    if not q:
        return None
    n = _count_title_chars(q)
    if n < 4 or n > TITLE_MAX_CHARS - 2:
        return None
    if _is_pure_greeting(q):
        return None
    if sum(1 for ch in q if '\u4e00' <= ch <= '\u9fff') < 2:
        return None
    title = _normalize_title_output(q)
    if 0 < _count_title_chars(title) <= TITLE_MAX_CHARS:
        return title
    return None


async def generate_session_title(user_question: str, ai_answer: str) -> str:
    """为会话第一轮生成 ≤20 字中文标题。

    核心原则（需求强调）：AI 必须直接输出在字数限制内，绝不在本地对 AI 输出做 substring 截断。
    - Prompt 强约束：「只输出一行标题 / ≤20 中文字 / 不加任何前缀解释」
    - 生成后 _count_title_chars 校验：超过 → 用"明确指出上一次字数"的强约束 Prompt 再请求（最多 TITLE_RETRY_MAX 次）
    - 连续重试仍不合规 → 走 _rule_based_title_fallback（完全不用 AI 输出）
    """
    u = (user_question or "").strip()[:400]
    a = (ai_answer or "").strip()[:500]
    if not u and not a:
        return "新的对话"

    # ── 短路优化：问题本身短且有信息量 → 不调 LLM 直接用问题作标题 ──
    short = _short_circuit_title(u)
    if short:
        return short

    user_prompt_block = (
        f"请把以下「用户提问 + AI 回答」压缩为一句不超过 {TITLE_MAX_CHARS} 个中文字的会话标题。\n"
        "严格遵守（否则判定失败）：\n"
        f"1. 只输出标题这一行文字，不要任何解释、引号、前缀（如 标题：/ 话题：）、后缀、换行、省略号\n"
        f"2. 标题长度必须 ≤ {TITLE_MAX_CHARS} 个中文字（含标点），超过则自动压缩再输出\n"
        "3. 保留核心关键词（图谱名称、提问意图、领域），不要空泛如「对话记录」「智能问答」\n"
        "4. 纯中文标题，不要英文或代码\n\n"
        f"【用户提问】\n{u}\n\n"
        f"【AI 回答摘要（前 500 字）】\n{a}\n\n"
        "【标题】\n"
    )

    llm = _get_title_llm()
    messages = [
        {"role": "system", "content": "你是会话标题助手。只为用户输出一句不超过20字的中文会话标题，其他什么都不写。"},
        {"role": "user", "content": user_prompt_block},
    ]

    attempt = 0
    total_attempts = TITLE_RETRY_MAX + 1  # 首次 + N 次重试
    last_generated_text = ""

    while attempt < total_attempts:
        attempt += 1
        t_title = time.time()
        try:
            loop = asyncio.get_event_loop()
            text, _toks = await loop.run_in_executor(None, llm.chat, messages)
        except Exception as e:
            logger.warning("标题生成 attempt=%d LLM 调用失败: %s", attempt, e)
            _log_title_call(user_id, 0, t_title, "error")
            # LLM 报错（网络/额度）→ 直接走规则兜底
            return _rule_based_title_fallback(u, a)
        # 每次真实 LLM 调用记 1 条（含重试），与问答/抽取/评估埋点口径一致
        _log_title_call(user_id, _toks, t_title, "success")

        last_generated_text = text
        title = _normalize_title_output(text)
        n = _count_title_chars(title)
        if 0 < n <= TITLE_MAX_CHARS:
            # ✅ 成功：AI 天然产出在限制内，直接返回
            return title[:TITLE_MAX_CHARS * 2]  # 只防极端超长，不是业务截断

        # ❌ 超长/空：下一轮重试用更严格的 Prompt，明确告诉模型"上次多少字、必须 ≤20"
        logger.info("标题生成 attempt=%d 不符合长度 n=%s title=%r", attempt, n, title[:40])
        hint = f"上一次生成的标题为 {n} 字（超过上限 {TITLE_MAX_CHARS} 字），已判定失败。" if n > TITLE_MAX_CHARS else "上一次输出为空或无法识别。"
        messages = [
            {"role": "system", "content": "你是会话标题助手。只输出一行标题文本，且严格≤20中文字。绝不写多余内容。"},
            {"role": "user", "content": (
                f"{hint}请重新生成。严格遵守：\n"
                f"1. 只输出标题，不加引号不加前缀不解释不换行\n"
                f"2. 长度 ≤ {TITLE_MAX_CHARS} 字（{TITLE_MAX_CHARS} 个汉字或标点），如果内容长请主动压缩合并关键词\n"
                f"3. 如果超出，视为失败。\n\n"
                f"【用户提问】\n{u}\n"
                f"\n【之前的错误标题（参考）】{last_generated_text}\n\n【标题】\n"
            )},
        ]

    # 全部重试失败 → 规则兜底（完全不使用 AI 产出内容，避免 substring 截断）
    logger.warning(
        "标题生成重试 %d 次仍未合规，走规则兜底。last_text=%r",
        total_attempts, last_generated_text[:100],
    )
    return _rule_based_title_fallback(u, a)


def _sse_event(event_type: str, data: Dict[str, Any]) -> str:
    payload = json.dumps({"type": event_type, **data}, ensure_ascii=False)
    return f"data: {payload}\n\n"


async def _sse_stream_chunks(event_type: str, text: str, chunk_size: int = 4, sleep_ms: int = 6):
    """将一段文本按 chunk_size 拆成小片段，逐段 yield SSE 事件，以模拟真正的流式输出。"""
    if not text:
        return
    total = len(text)
    i = 0
    while i < total:
        piece = text[i:i + chunk_size]
        yield _sse_event(event_type, {"content": piece})
        i += chunk_size
        if i < total and sleep_ms > 0:
            await asyncio.sleep(sleep_ms / 1000.0)


def _extract_content(chunk: Any) -> str:
    """从 LangGraph astream_events 的各种 chunk 中提取 LLM 文本增量内容。

    兼容多种事件格式：
    - on_chain_stream: chunk 是 Command([...])
    - on_chat_model_stream: chunk 是 AIMessageChunk 或 dict
    """
    # 1. AIMessageChunk / AIMessage / BaseMessage 对象
    if hasattr(chunk, "content"):
        c = chunk.content
        if isinstance(c, str):
            return c
        if isinstance(c, list):
            # multimodal content, 提取 text 段
            parts = []
            for item in c:
                if isinstance(item, dict) and item.get("type") == "text":
                    parts.append(item.get("text", ""))
                elif isinstance(item, str):
                    parts.append(item)
            return "".join(parts)

    # 2. dict 结构 { "messages": [...] } 或 { "content": "..." }
    if isinstance(chunk, dict):
        # 优先提取 messages（手写 StateGraph 节点返回 {"messages": [...]}）
        msgs = chunk.get("messages", [])
        if msgs:
            return _extract_content(msgs[-1])
        c = chunk.get("content", "")
        if isinstance(c, str) and c:
            return c
        # 如果 chunk 字段
        if "chunk" in chunk:
            return _extract_content(chunk["chunk"])
        return ""

    # 3. list： Command(update={"messages": [...]})
    if isinstance(chunk, list):
        for item in chunk:
            if hasattr(item, "update"):
                msgs = item.update.get("messages", []) if isinstance(item.update, dict) else []
                for msg in msgs:
                    txt = _extract_content(msg)
                    if txt:
                        return txt
            else:
                txt = _extract_content(item)
                if txt:
                    return txt
    return ""


def _extract_reasoning_content(chunk: Any) -> str:
    """从流式 chunk 中提取推理模型的思考增量（reasoning_content）。

    DeepSeek R1 / V4 等推理模型把思考过程放在 reasoning_content 字段，
    与 content（最终回答）分离。langchain-openai 通常将其放入 additional_kwargs。
    """
    # 1. 顶层 reasoning_content 属性（部分版本直接暴露）
    rc = getattr(chunk, "reasoning_content", None)
    if isinstance(rc, str) and rc:
        return rc

    # 2. additional_kwargs["reasoning_content"]（langchain-openai 惯例）
    ak = getattr(chunk, "additional_kwargs", None)
    if isinstance(ak, dict):
        rc = ak.get("reasoning_content") or ak.get("reasoning")
        if isinstance(rc, str) and rc:
            return rc

    # 3. dict 结构（手写节点返回 {"messages": [...]} / {"chunk": ...} 等）
    if isinstance(chunk, dict):
        rc = chunk.get("reasoning_content") or chunk.get("reasoning")
        if isinstance(rc, str) and rc:
            return rc
        if "chunk" in chunk:
            return _extract_reasoning_content(chunk["chunk"])
        msgs = chunk.get("messages", [])
        if msgs:
            return _extract_reasoning_content(msgs[-1])

    return ""


def _resolve_llm(config: Dict[str, Any], llm_model_id: Optional[int]) -> Dict[str, Any]:
    """解析本次问答使用的 LLM 配置：优先 llm_model 表（按 id），否则回退 config 默认。"""
    if llm_model_id:
        try:
            row = MysqlClient().get_llm_model_by_id(int(llm_model_id))
            if row and row.get("enabled"):
                return {
                    "model_name": row["model_name"],
                    "api_key": row["api_key"],
                    "base_url": row["base_url"],
                    "temperature": float(row.get("temperature") or 0.3),
                }
        except Exception:
            traceback.print_exc()
    # 回退：config.json 默认配置
    return config.get("model", {})


def _build_agent(model_cfg: Dict[str, Any], model_id: int):
    """构建手写 LangGraph：model → tools → approval → model（含推导关系中断确认）。

    节点名 "model"、图名 "LangGraph" 刻意保持，以兼容 astream_events 的事件分发。
    """
    # 用 ChatDeepSeek（而非 ChatOpenAI）：ChatOpenAI 只保留官方 OpenAI 规范字段，
    # 会丢弃 DeepSeek 推理模型的 reasoning_content（思考过程）。ChatDeepSeek 会将其
    # 保留到 additional_kwargs["reasoning_content"]，供流式阶段推送思考卡片。
    llm = ChatDeepSeek(
        model_name=model_cfg.get("model_name", "deepseek-chat"),
        api_key=model_cfg.get("api_key"),
        base_url=model_cfg.get("base_url"),
        temperature=float(model_cfg.get("temperature", 0.3)),
        streaming=True,
        stream_usage=True,
    )
    chat_model_name = model_cfg.get("model_name", "deepseek-chat")
    llm_with_tools = llm.bind_tools(ALL_TOOLS)

    async def call_model(state: AgentState):
        """模型节点：流式调用 LLM（async generator），逐 token yield 以支持打字机式输出。

        逐个 yield 原始 chunk 触发 on_chat_model_stream（逐 token）；最后 yield 手动 merge
        的完整 AIMessage，确保 tool_calls 被正确累积（add_messages 按 id 替换，不会丢 tool_calls）。
        """
        full = None
        async for chunk in llm_with_tools.astream(state["messages"]):
            full = chunk if full is None else full + chunk
            yield {"messages": [chunk]}
        if full is not None:
            yield {"messages": [full]}

    def should_continue(state: AgentState):
        """条件边：模型产出 tool_calls → 进工具节点；否则结束。"""
        last = state["messages"][-1]
        if getattr(last, "tool_calls", None):
            return "tools"
        return END

    async def tools_node(state: AgentState, config: RunnableConfig):
        """自定义工具节点：执行工具，并提取 reason_with_rules 的推导关系候选。"""
        last = state["messages"][-1]
        tool_calls = getattr(last, "tool_calls", None) or []
        tool_messages = []
        derivations = []
        for tc in tool_calls:
            name = tc.get("name", "")
            args = dict(tc.get("args") or {})
            if "model_id" not in args:
                args["model_id"] = model_id
            if name == "reason_with_rules":
                try:
                    # run_reason 含 Neo4j 同步查询，放到线程执行，避免阻塞事件循环
                    result = await asyncio.to_thread(
                        run_reason, args.get("model_id"), args.get("goal", ""), args.get("max_rules", 5)
                    )
                    content = result.to_text()
                    derivations.extend(result.derivations)
                except Exception as e:
                    # 兜底所有异常（含 Neo4j 运行时异常），转成工具消息回灌模型，避免整轮问答失败
                    logger.exception("规则推理执行失败: %s", e)
                    content = f"规则推理失败：{e}"
            else:
                content = await _invoke_agent_tool(name, args, config)
            tool_messages.append(
                ToolMessage(content=str(content), tool_call_id=tc.get("id"), name=name,
                            additional_kwargs={"input": args})
            )
        return {"messages": tool_messages, "pending_derivations": derivations}

    def approval_node(state: AgentState, config):
        """确认节点：存在推导候选时 interrupt 暂停，用户决策后写 :DERIVED 边。"""
        candidates = list(state.get("pending_derivations") or [])
        if not candidates:
            return {"pending_derivations": []}
        # interrupt() 依赖 langchain 的 Runnable 配置上下文；节点 trace=False 时不会自动注入，
        # 这里手动设置 var_child_runnable_config，使 get_config() 能取到 checkpoint 配置。
        token = var_child_runnable_config.set(config)
        try:
            decisions = interrupt({"candidates": candidates})
        finally:
            var_child_runnable_config.reset(token)
        if isinstance(decisions, dict):
            decisions = decisions.get("approved") or decisions.get("decisions") or []
        decisions = list(decisions or [])
        confirmed = []
        rejected = []
        failed = []
        unhandled = []
        for idx, cand in enumerate(candidates):
            head, predicate, tail = cand.get("head"), cand.get("predicate"), cand.get("tail")
            label = f"{head} --[{predicate}]--> {tail}"
            # 决策缺失（数组偏短）→ 明确标记为未处理，不能与拒绝混为一谈
            ok = bool(decisions[idx]) if idx < len(decisions) else None
            if ok is None:
                unhandled.append(label)
                continue
            if not ok:
                rejected.append(label)
                continue
            try:
                written = create_derived_relation(
                    state.get("model_id"), head, predicate, tail, cand.get("rule_id")
                )
            except Exception as e:
                logger.warning("写 :DERIVED 边失败（%s --[%s]--> %s）: %s", head, predicate, tail, e)
                written = False
            if written:
                confirmed.append(label)
            else:
                failed.append(label)
        parts = []
        if confirmed:
            parts.append("已确认写入图谱：" + "；".join(confirmed))
        if failed:
            parts.append("未写入（图谱中未找到对应实体）：" + "；".join(failed))
        if rejected:
            parts.append("已拒绝：" + "；".join(rejected))
        if unhandled:
            parts.append("未处理（未收到决策）：" + "；".join(unhandled))
        summary = "【推导关系确认结果】" + ("；".join(parts) if parts else "无变更")
        # 以 HumanMessage 注入确认结果，供模型生成最终回答时说明
        return {"messages": [HumanMessage(content=summary)], "pending_derivations": []}

    graph = StateGraph(AgentState)
    graph.add_node("model", call_model)
    graph.add_node("tools", tools_node)
    graph.add_node("approval", approval_node)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", should_continue, {"tools": "tools", END: END})
    graph.add_edge("tools", "approval")
    graph.add_edge("approval", "model")
    agent = graph.compile(checkpointer=_checkpointer)
    return agent, chat_model_name


async def _stream_agent_response(config: Dict[str, Any], model_id: int, message: str, session_id: Optional[str] = None, user_id: Optional[int] = None, llm_model_id: Optional[int] = None):
    model_cfg = _resolve_llm(config, llm_model_id)
    agent, chat_model_name = _build_agent(model_cfg, model_id)

    user_message = f"[modelId={model_id}] {message}"

    # ── 加载历史记忆并保存用户消息 ──
    history_messages = []
    turn_id: Optional[int] = None
    if session_id:
        try:
            history_messages = memory_manager.get_langchain_memory(session_id)
            turn_id = memory_manager.add_memory(session_id, "user", message, user_id or 0)
        except Exception as e:
            traceback.print_exc()
            # 记忆加载失败不阻断对话，降级为无记忆模式

    # 拼接：历史记忆 + 当前用户消息
    agent_messages = [SystemMessage(content=SYSTEM_PROMPT)] + history_messages + [HumanMessage(content=user_message)]

    graph_config = {"recursion_limit": 50, "configurable": {"thread_id": str(session_id or "")}}
    input_payload = {"messages": agent_messages, "model_id": model_id, "pending_derivations": []}
    async for ev in _run_agent_stream(
        agent, input_payload, graph_config,
        model_id=model_id, session_id=session_id, user_id=user_id, turn_id=turn_id,
        message=message, chat_model_name=chat_model_name, is_resume=False,
    ):
        yield ev


async def _run_agent_stream(agent, input_payload, graph_config: Dict[str, Any], *, model_id: int, session_id: Optional[str], user_id: Optional[int], turn_id: Optional[int] = None, message: str, chat_model_name: str, is_resume: bool = False):
    """运行 Agent 流式事件循环，产出 SSE 事件。

    首次运行 input_payload 为 {"messages": [...], "model_id":..., "pending_derivations":[]}；
    resume 运行为 Command(resume=decisions)。命中 interrupt 时产出 interrupt 事件并结束本轮
    （不发送 done），等待前端调用 resume 接口继续。
    """
    interrupted = False
    chat_failed = False
    tool_calls_made = is_resume
    tool_executed = is_resume  # 关键：是否已经有至少一个工具执行完成（on_tool_end 已触发）→ 进入正式回答阶段
    saw_chat_model_stream = False  # 是否已触发过 on_chat_model_stream（逐 token），用于去重 on_chain_stream
    running_tools: Dict[str, Dict[str, Any]] = {}  # run_id → {name, db_id, start}（工具调用落库追踪）
    thinking_streamed_len = 0   # 流式阶段实际已推送的思考字数
    answer_streamed_len = 0     # 流式阶段实际已推送的回答字数
    think_state: Optional[str] = None
    is_reasoner_stream = False  # 推理模型（R1/V4）：思考走 reasoning_content，回答走 content
    think_tag_open = "<think>"
    think_tag_close = "</think>"
    LARGE_DELTA_THRESHOLD = 40
    skipped_large_thinking: Optional[str] = None  # 超过阈值被暂存的思考内容（多段累积）
    skipped_large_answer: Optional[str] = None    # 超过阈值被暂存的回答内容（多段累积）
    # 累积完整 AI 回答文本，用于对话结束后保存到记忆
    full_answer_parts: list = []
    # LLM 用量统计
    chat_total_tokens = 0
    chat_start_time = time.time()

    try:
        async for event in agent.astream_events(input_payload, graph_config, version="v2"):
            kind = event.get("event")
            name = event.get("name", "")
            data = event.get("data", {})

            # ── 推导关系确认中断 ──
            if kind == "on_chain_stream" and name == "LangGraph":
                chunk = data.get("chunk")
                if isinstance(chunk, dict) and "__interrupt__" in chunk:
                    interrupts = chunk.get("__interrupt__") or ()
                    inter = interrupts[0] if interrupts else None
                    value = getattr(inter, "value", None) if inter else None
                    candidates = (value or {}).get("candidates", []) if isinstance(value, dict) else []
                    yield _sse_event("interrupt", {"candidates": candidates})
                    interrupted = True
                    break

            # ── 工具调用开始 ──
            if kind == "on_tool_start":
                tool_name = event.get("name", "")
                run_id = event.get("run_id", "")
                tool_input = event.get("data", {}).get("input", {})
                if isinstance(tool_input, dict) and "model_id" not in tool_input:
                    tool_input["model_id"] = model_id
                args_str = json.dumps(tool_input, ensure_ascii=False)
                # 落库：插入 running 状态，记录 db_id 供完成后更新
                db_id: Optional[int] = None
                if session_id and turn_id:
                    try:
                        db_id = MysqlClient().add_tool_call(
                            session_id, turn_id, tool_name, args_str, user_id or 0, status="running"
                        )
                    except Exception:
                        logger.exception("工具调用落库失败（start）")
                running_tools[run_id] = {"name": tool_name, "db_id": db_id, "start": time.time()}
                tool_calls_made = True
                yield _sse_event("tool_call", {
                    "tool": tool_name,
                    "input": args_str,
                    "status": "running",
                })

            # ── 工具调用完成 ──
            elif kind == "on_tool_end":
                run_id = event.get("run_id", "")
                info = running_tools.pop(run_id, None)
                tool_name = (info or {}).get("name") or event.get("name", "")
                raw_output = event.get("data", {}).get("output", "")
                if hasattr(raw_output, "content"):
                    extracted: Any = raw_output.content
                    cleaned_output = extracted if isinstance(extracted, str) else json.dumps(extracted, ensure_ascii=False)
                elif isinstance(raw_output, str) and raw_output.startswith("content='"):
                    try:
                        first_quote = raw_output.index("content='") + len("content='")
                        end_quote = raw_output.index("'", first_quote)
                        cleaned_output = raw_output[first_quote:end_quote]
                    except ValueError:
                        cleaned_output = str(raw_output)
                else:
                    cleaned_output = str(raw_output) if raw_output else ""
                # 落库：更新 done + 结果 + 耗时
                if info and info.get("db_id"):
                    try:
                        duration_ms = int((time.time() - info["start"]) * 1000) if info.get("start") else None
                        MysqlClient().update_tool_call(
                            info["db_id"], "done", result=cleaned_output, duration_ms=duration_ms
                        )
                    except Exception:
                        logger.exception("工具调用落库失败（done）")
                # 关键：有工具真正完成 → 此后的 LLM 输出是正式回答
                tool_executed = True
                yield _sse_event("tool_call", {
                    "tool": tool_name,
                    "output": cleaned_output,
                    "status": "done",
                })

            # ── 自定义 tools 节点完成：reason_with_rules 不经过 tool.ainvoke（走 run_reason），
            #    不会触发 on_tool_start/on_tool_end，这里从返回的 ToolMessage 补发其调用卡片；
            #    其余工具已由 on_tool_start/on_tool_end 推送，跳过避免重复 ──
            elif kind == "on_chain_end" and name == "tools":
                output = data.get("output") or {}
                if isinstance(output, dict):
                    for tm in output.get("messages", []):
                        tname = getattr(tm, "name", "") or ""
                        if tname != "reason_with_rules":
                            continue
                        tcontent = getattr(tm, "content", "") or ""
                        if not isinstance(tcontent, str):
                            tcontent = json.dumps(tcontent, ensure_ascii=False)
                        tinput = (getattr(tm, "additional_kwargs", None) or {}).get("input", {})
                        if not isinstance(tinput, str):
                            tinput = json.dumps(tinput, ensure_ascii=False)
                        # 落库：reason_with_rules 不经过 on_tool_start/end，此处直接按 done 记录
                        if session_id and turn_id:
                            try:
                                MysqlClient().add_tool_call(
                                    session_id, turn_id, tname, tinput, user_id or 0,
                                    status="done", result=tcontent,
                                )
                            except Exception:
                                logger.exception("规则推理工具调用落库失败")
                        tool_executed = True
                        yield _sse_event("tool_call", {
                            "tool": tname,
                            "input": tinput,
                            "status": "running",
                        })
                        yield _sse_event("tool_call", {
                            "tool": tname,
                            "output": tcontent,
                            "status": "done",
                        })

            # ── LLM 流式输出：ChatModel token 级 与 Chain 级 ──
            # 注意：实测（deepseek-chat / v4-flash）模型节点整段回答作为单个事件到达，
            # 事件 content 是"本次增量"，多事件时各事件内容依次拼接。
            elif (kind == "on_chat_model_stream") or (kind == "on_chain_stream" and name == "model"):
                if kind == "on_chat_model_stream":
                    saw_chat_model_stream = True
                elif saw_chat_model_stream:
                    # async generator 节点下 on_chain_stream（完整 message）与 on_chat_model_stream（逐 token）重复，跳过
                    continue
                raw_chunk = data.get("chunk") if "chunk" in data else data
                # 捕获流式 token 用量（stream_usage=True 时最后一个 chunk 携带 usage_metadata）
                try:
                    chunk_usage = getattr(raw_chunk, "usage_metadata", None) or {}
                    if chunk_usage:
                        chat_total_tokens += int(chunk_usage.get("total_tokens", 0) or 0)
                except Exception:
                    pass
                delta_text = _extract_content(raw_chunk)
                reasoning_delta = _extract_reasoning_content(raw_chunk)

                # 推理模型（DeepSeek R1/V4）：思考过程走 reasoning_content 独立通道，
                # 与 content（最终回答）分离，直接推送到 thinking 事件。
                if reasoning_delta:
                    is_reasoner_stream = True
                    if len(reasoning_delta) > LARGE_DELTA_THRESHOLD:
                        skipped_large_thinking = (skipped_large_thinking or "") + reasoning_delta
                    else:
                        thinking_streamed_len += len(reasoning_delta)
                        yield _sse_event("thinking", {"content": reasoning_delta})

                if not delta_text:
                    continue

                # ── <think> 标签状态机 ──
                if think_state is None and think_tag_open in delta_text:
                    think_state = "inside"
                if think_state == "inside" and think_tag_close in delta_text:
                    think_state = "closed"

                phase_is_answer = tool_executed  # ✅ 以 tool_executed 而非 tool_calls_made 判定阶段

                think_delta = ""
                answer_delta = ""

                if is_reasoner_stream:
                    # 推理模型：思考已由 reasoning_content 通道推送，content 恒为正式回答
                    answer_delta = delta_text
                elif think_state is not None:
                    # 出现过 <think> 标签：本事件内拆分思考部分与回答部分
                    text = delta_text
                    if think_tag_open in text:
                        _, text = text.split(think_tag_open, 1)
                    if think_tag_close in text:
                        think_part, rest = text.split(think_tag_close, 1)
                    elif think_state == "closed":
                        # 闭合标签在更早事件中，本事件全部是回答
                        think_part, rest = "", text
                    else:
                        think_part, rest = text, ""
                    think_delta = think_part
                    # </think> 之后的内容即正式回答（无论是否调用过工具）
                    if think_state == "closed" and rest:
                        answer_delta = rest
                else:
                    # 普通模式：无 think 标签
                    if phase_is_answer:
                        answer_delta = delta_text
                    else:
                        think_delta = delta_text

                if think_delta:
                    if len(think_delta) > LARGE_DELTA_THRESHOLD:
                        skipped_large_thinking = (skipped_large_thinking or "") + think_delta
                    else:
                        thinking_streamed_len += len(think_delta)
                        yield _sse_event("thinking", {"content": think_delta})
                if answer_delta:
                    if len(answer_delta) > LARGE_DELTA_THRESHOLD:
                        skipped_large_answer = (skipped_large_answer or "") + answer_delta
                    else:
                        answer_streamed_len += len(answer_delta)
                        full_answer_parts.append(answer_delta)
                        yield _sse_event("answer", {"content": answer_delta})

            # ── LLM 调用完成：累积 token 用量 ──
            elif kind == "on_chat_model_end":
                try:
                    output = event.get("data", {}).get("output")
                    usage = getattr(output, "usage_metadata", None) or {}
                    if usage:
                        chat_total_tokens += int(usage.get("total_tokens", 0) or 0)
                except Exception:
                    pass

            # ── Agent 最终完成（仅 LangGraph 根链） ──
            elif kind == "on_chain_end" and name == "LangGraph":
                output = event.get("data", {}).get("output", {})
                if isinstance(output, dict):
                    messages = output.get("messages", [])
                    if messages:
                        last_msg = messages[-1]
                        full_text = getattr(last_msg, "content", "") or ""
                        has_tool_calls = bool(getattr(last_msg, "tool_calls", None))
                        # 兜底：从最终 AIMessage 的 usage_metadata 取 token 用量
                        try:
                            final_usage = getattr(last_msg, "usage_metadata", None) or {}
                            if final_usage and chat_total_tokens == 0:
                                chat_total_tokens = int(final_usage.get("total_tokens", 0) or 0)
                        except Exception:
                            pass

                        # 诊断日志：排查"无回答就停止"类问题的关键证据
                        logger.info(
                            "agent完成 sid=%s tool_executed=%s has_tool_calls=%s full_len=%d "
                            "思考已推=%d 思考暂存=%d 回答已推=%d 回答暂存=%d",
                            session_id, tool_executed, has_tool_calls, len(full_text or ""),
                            thinking_streamed_len, len(skipped_large_thinking or ""),
                            answer_streamed_len, len(skipped_large_answer or ""),
                        )

                        # 1) 补发流式阶段被暂存的大段内容（实测模型常整段回答作为单事件到达）
                        had_skipped_think = bool(skipped_large_thinking)
                        had_skipped_answer = bool(skipped_large_answer)
                        if skipped_large_thinking:
                            async for ev in _sse_stream_chunks("thinking", skipped_large_thinking, chunk_size=6, sleep_ms=10):
                                yield ev
                            skipped_large_thinking = None
                        if skipped_large_answer:
                            full_answer_parts.append(skipped_large_answer)
                            async for ev in _sse_stream_chunks("answer", skipped_large_answer, chunk_size=4, sleep_ms=5):
                                yield ev
                            skipped_large_answer = None

                        # 2) 兜底：整个流式阶段一个字都没推出去 → 从最终消息解析补发，
                        #    确保任何情况下用户都能看到回答（不再出现"只收到 done"）
                        if (not thinking_streamed_len and not answer_streamed_len
                                and not had_skipped_think and not had_skipped_answer
                                and full_text):
                            if think_tag_open in full_text and think_tag_close in full_text:
                                _, after = full_text.split(think_tag_open, 1)
                                inside, after_close = after.split(think_tag_close, 1)
                                if inside.strip():
                                    async for ev in _sse_stream_chunks("thinking", inside.strip(), chunk_size=6, sleep_ms=10):
                                        yield ev
                                if after_close.strip():
                                    full_answer_parts.append(after_close.strip())
                                    async for ev in _sse_stream_chunks("answer", after_close.strip(), chunk_size=4, sleep_ms=5):
                                        yield ev
                            else:
                                # 直答无标签：推到 thinking 通道（前端在无工具调用且无 content 时
                                # 会把 thinking 迁移到正式回答区展示）
                                async for ev in _sse_stream_chunks("thinking", full_text, chunk_size=6, sleep_ms=10):
                                    yield ev

                        # 3) 记忆兜底：确保回答文本进入记忆（历史对话恢复时 AI 回复不丢失）
                        if not full_answer_parts and full_text and not has_tool_calls:
                            full_answer_parts.append(full_text)

    except Exception as e:
        chat_failed = True
        yield _sse_event("error", {"message": str(e)})
        traceback.print_exc()
    finally:
        # 命中 interrupt：本轮暂停，等待 resume，不记录日志/不保存记忆/不发 done
        if interrupted:
            return
        # ── 记录 LLM 调用日志（供用量统计）：1 轮问答 1 条（token 跨工具轮次累计） ──
        try:
            chat_duration_ms = int((time.time() - chat_start_time) * 1000)
            MysqlClient().log_request(
                user_id=user_id,
                model_name=chat_model_name,
                total_tokens=chat_total_tokens,
                duration=chat_duration_ms,
                status="error" if chat_failed else "success",
            )
        except Exception:
            pass

        # ── 保存 AI 回答到记忆 ──
        title_task: Optional[asyncio.Task] = None
        if session_id:
            answer_text = "".join(full_answer_parts).strip()
            if answer_text:
                try:
                    memory_manager.add_memory(session_id, "ai", answer_text, user_id or 0)
                except Exception:
                    traceback.print_exc()

            # ── 第一轮 user+ai 完成后：异步生成会话标题（不阻塞主流程） ──
            try:
                done_flag = memory_manager.redis.get_session_meta(session_id, "title_done") or ""
                if done_flag != "1":
                    mem = memory_manager.get_memory(session_id)
                    # 刚好 2 条 = 1 user + 1 ai → 第一轮完成
                    if len(mem) == 2:
                        user_msg = next(
                            (m["content"] for m in mem if m.get("role") in ("user", "human")),
                            message,
                        )
                        ai_msg = next(
                            (m["content"] for m in mem if m.get("role") in ("ai", "assistant")),
                            answer_text,
                        )

                        async def _do_title_and_save(
                            sid=session_id, uid=user_id or 0, u=user_msg, a=ai_msg
                        ):
                            try:
                                t = await generate_session_title(u, a, user_id=uid or None)
                            except Exception as exc:
                                logger.exception("后台生成会话标题异常：%s", exc)
                                t = ""
                            if not t:
                                t = _rule_based_title_fallback(u, a)
                            try:
                                memory_manager.mysql.upsert_session_title(sid, uid, t)
                            except Exception:
                                logger.exception("会话标题写入 MySQL 失败 sid=%s", sid)
                            try:
                                memory_manager.redis.set_session_meta(sid, "title", t)
                                memory_manager.redis.set_session_meta(sid, "title_done", "1")
                            except Exception:
                                logger.exception("会话标题写入 Redis 失败 sid=%s", sid)
                            return t

                        title_task = asyncio.create_task(_do_title_and_save())
            except Exception:
                traceback.print_exc()
                title_task = None

    # ── 先发 done（DeepSeek 式：回答一结束就恢复输入框，绝不让用户等标题生成）──
    yield _sse_event("done", {})

    # ── done 之后继续持有连接等后台标题：生成完就补发 title 事件（最多 TITLE_WAIT_MAX_MS）。
    #    超时或客户端提前断开都没关系——标题任务本身会继续跑完并写入 MySQL+Redis，下次进页面可见。
    #    title 事件带 sessionId，前端按会话精准匹配（用户此时可能已切换/新建了别的会话）。──
    if title_task is not None:
        title_sid = str(session_id or "")
        try:
            await asyncio.wait_for(asyncio.shield(title_task), timeout=TITLE_WAIT_MAX_MS / 1000.0)
        except (asyncio.TimeoutError, Exception):
            pass
        if title_task.done() and not title_task.cancelled():
            try:
                res = title_task.result()
                if isinstance(res, str) and res:
                    yield _sse_event("title", {"title": res, "sessionId": title_sid})
            except Exception:
                logger.exception("获取会话标题结果失败")


@router.post("/api/chat/session/create")
async def create_chat_session():
    """创建新会话，返回 session_id（字符串）。

    生成规则：时间戳（毫秒）+ 随机数，确保唯一。
    对话发生时消息才会写入 chat_history 表，创建会话本身不写入。
    """
    session_id = str(int(time.time() * 1000) * 1000 + random.randint(0, 999))
    return {"sessionId": session_id}


@router.get("/api/chat/session/list")
async def list_chat_sessions(userId: int):
    """获取指定用户的历史会话列表（从 MySQL 永久存储中查询，用户间隔离）。"""
    sessions = memory_manager.mysql.get_sessions(userId)
    # datetime 序列化为字符串，便于前端展示
    for s in sessions:
        for key in ("createdAt", "updatedAt"):
            if s.get(key) is not None:
                s[key] = s[key].strftime("%Y-%m-%d %H:%M:%S")
    return {"sessions": sessions}


@router.get("/api/chat/session/{session_id}/messages")
async def get_session_messages(session_id: str):
    """获取会话的完整消息列表（供前端切换页面后恢复历史对话）。"""
    messages = memory_manager.mysql.get_session_messages(session_id)
    return {"messages": messages}


@router.delete("/api/chat/session/{session_id}")
async def delete_chat_session(session_id: str, userId: int):
    """删除会话：清除 Redis 记忆 + MySQL 逻辑删除（isDelete=1）。

    仅允许删除自己的会话（按 userId 过滤）。
    """
    affected = memory_manager.delete_memory(session_id, userId)
    # 同步清理 LangGraph 检查点：否则中断态与历史消息会一直驻留进程内存
    try:
        _checkpointer.delete_thread(str(session_id))
    except Exception as e:
        logger.warning("清理会话检查点失败 sid=%s: %s", session_id, e)
    return {"message": f"会话 {session_id} 已删除", "affected": affected}


@router.get("/api/chat/llm-models")
async def list_llm_models(userId: int = 0):
    """可用的 LLM 模型清单（enabled=1，按 sort_order 排序），不返回 api_key。
    userId>0 时按用户隔离（仅自己的模型）；否则返回全部（兼容旧调用）。"""
    try:
        if userId:
            rows = MysqlClient().get_llm_models_for_user(userId, enabled_only=True)
        else:
            rows = MysqlClient().get_llm_models(enabled_only=True)
        return [
            {
                "id": r["id"],
                "provider": r["provider"],
                "modelName": r["model_name"],
                "displayName": r["display_name"],
                "isReasoner": bool(r.get("is_reasoner")),
            }
            for r in rows
        ]
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"加载模型清单失败: {e}")


# 供应商预设（模型管理页下拉用；Ollama 免 key）
_LLM_PROVIDERS = [
    {"key": "ollama", "label": "Ollama", "baseUrl": "http://localhost:11434/v1", "apiKeyRequired": False},
    {"key": "deepseek", "label": "DeepSeek", "baseUrl": "https://api.deepseek.com/v1", "apiKeyRequired": True},
    {"key": "qwen", "label": "Qwen（通义千问）", "baseUrl": "https://dashscope.aliyuncs.com/compatible-mode/v1", "apiKeyRequired": True},
    {"key": "openai", "label": "OpenAI", "baseUrl": "https://api.openai.com/v1", "apiKeyRequired": True},
]


@router.get("/api/chat/llm-providers")
async def list_llm_providers():
    """模型供应商预设清单（唯一权威来源，前端不硬编码）。"""
    return _LLM_PROVIDERS


def _mask_key(key: str) -> str:
    if not key:
        return ""
    return key[:6] + "****" + key[-4:] if len(key) > 12 else "****"


@router.get("/api/chat/llm-models/manage")
async def list_llm_models_manage(userId: int):
    """模型管理列表（用户隔离）：仅自己的模型，key 脱敏。"""
    rows = MysqlClient().get_llm_models_for_user(userId)
    return [
        {
            "id": r["id"],
            "provider": r["provider"],
            "modelName": r["model_name"],
            "displayName": r["display_name"],
            "baseUrl": r["base_url"],
            "apiKeyMasked": _mask_key(r.get("api_key") or ""),
            "hasKey": bool(r.get("api_key")),
            "isReasoner": bool(r.get("is_reasoner")),
            "enabled": bool(r.get("enabled")),
        }
        for r in rows
    ]


def _validate_model_payload(body: Dict, is_create: bool) -> Dict:
    provider = str(body.get("provider") or "").strip()
    valid_providers = {p["key"] for p in _LLM_PROVIDERS}
    if provider not in valid_providers:
        raise HTTPException(status_code=400, detail=f"供应商必须在 {sorted(valid_providers)} 内")
    model_name = str(body.get("modelName") or "").strip()
    display_name = str(body.get("displayName") or "").strip() or model_name
    base_url = str(body.get("baseUrl") or "").strip()
    api_key = str(body.get("apiKey") or "").strip()
    if not model_name:
        raise HTTPException(status_code=400, detail="模型名称不能为空")
    if not base_url:
        raise HTTPException(status_code=400, detail="接口地址不能为空")
    if is_create:
        preset = next(p for p in _LLM_PROVIDERS if p["key"] == provider)
        if preset["apiKeyRequired"] and not api_key:
            raise HTTPException(status_code=400, detail=f"{preset['label']} 需要填写 API Key")
        if not api_key:
            api_key = "ollama-no-key"  # 免 key 占位，避免空 key 报错
    return {
        "provider": provider, "model_name": model_name, "display_name": display_name,
        "base_url": base_url, "api_key": api_key,
        "is_reasoner": bool(body.get("isReasoner")),
        "enabled": 1 if body.get("enabled", True) else 0,
        "sort_order": int(body.get("sortOrder") or 0),
    }


@router.post("/api/chat/llm-models/manage")
async def create_llm_model(body: Dict):
    """新增模型配置（归属当前用户）。"""
    userId = body.get("userId")
    if not userId:
        raise HTTPException(status_code=400, detail="缺少 userId")
    data = _validate_model_payload(body, is_create=True)
    data["user_id"] = int(userId)
    new_id = MysqlClient().create_llm_model(data)
    return {"id": new_id, "message": "模型已添加"}


@router.put("/api/chat/llm-models/manage/{model_id}")
async def update_llm_model(model_id: int, body: Dict):
    """更新模型配置（仅属主可改；apiKey 留空 = 保持不变）。"""
    userId = body.get("userId")
    if not userId:
        raise HTTPException(status_code=400, detail="缺少 userId")
    data = _validate_model_payload(body, is_create=False)
    data["user_id"] = int(userId)
    affected = MysqlClient().update_llm_model(model_id, int(userId), data)
    if not affected:
        raise HTTPException(status_code=403, detail="模型不存在或无权修改")
    return {"message": "模型已更新"}


@router.delete("/api/chat/llm-models/manage/{model_id}")
async def delete_llm_model(model_id: int, userId: int):
    """逻辑删除模型配置（仅属主可删）。"""
    affected = MysqlClient().delete_llm_model(model_id, userId)
    if not affected:
        raise HTTPException(status_code=403, detail="模型不存在或无权删除")
    return {"message": "模型已删除"}



@router.post("/api/chat/agent/stream")
async def chat_agent_stream(req: ChatAgentRequest, request: Request):
    """流式对话 Agent 接口（SSE）。

    事件类型：
    - thinking: LLM 思考过程（工具调用前，token 级流式输出）
    - tool_call: 工具调用（running 开始，done 完成含结果）
    - answer: 正式回答（工具调用后，token 级流式输出）
    - done: 流结束
    - error: 错误信息
    """
    config: Dict[str, Any] = request.app.state.config
    if not config:
        raise HTTPException(status_code=500, detail="配置未加载")

    # 会话标识缺失时为本次请求生成独立标识，避免多个请求共用同一个检查点线程
    session_id = req.sessionId
    if not session_id or not str(session_id).strip():
        session_id = f"anon-{uuid.uuid4().hex}"

    return StreamingResponse(
        _stream_agent_response(config, req.modelId, req.message, session_id, req.userId, req.llmModelId),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/api/chat/agent/resume")
async def chat_agent_resume(body: Dict[str, Any], request: Request):
    """恢复被 interrupt 暂停的对话流（SSE）。

    前端在收到 interrupt 事件、用户对推导关系候选做出确认/拒绝后调用本接口。
    请求体：
      - sessionId:   会话 ID（即首次流的 thread_id）
      - modelId:     图谱模型 ID
      - llmModelId:  可选，LLM 模型 ID（需与首次流一致）
      - userId:      用户 ID
      - decisions:   与 interrupt candidates 同序的布尔数组（true=确认写边，false=拒绝）
    """
    session_id = body.get("sessionId")
    if not session_id:
        raise HTTPException(status_code=400, detail="缺少 sessionId")
    model_id = int(body.get("modelId") or 0)
    llm_model_id = body.get("llmModelId")
    user_id = body.get("userId")
    decisions = body.get("decisions") or []

    config: Dict[str, Any] = request.app.state.config
    if not config:
        raise HTTPException(status_code=500, detail="配置未加载")

    model_cfg = _resolve_llm(config, llm_model_id)
    agent, chat_model_name = _build_agent(model_cfg, model_id)
    graph_config = {"recursion_limit": 50, "configurable": {"thread_id": str(session_id)}}

    # 恢复阶段：工具调用仍归属到该会话最近一条 user 消息对应的轮次
    turn_id: Optional[int] = None
    try:
        turn_id = MysqlClient().get_latest_turn_id(str(session_id))
    except Exception:
        turn_id = None

    async def _resume_stream():
        async for ev in _run_agent_stream(
            agent, Command(resume=decisions), graph_config,
            model_id=model_id, session_id=session_id, user_id=user_id, turn_id=turn_id,
            message="", chat_model_name=chat_model_name, is_resume=True,
        ):
            yield ev

    return StreamingResponse(
        _resume_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )