import json

import pymysql
from typing import List, Dict, Optional
from utils.read.read_config import ReadConfig


class MysqlClient:
    """MySQL 客户端（单例）—— 永久存储对话历史。"""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._init_client()
        return cls._instance

    def _init_client(self):
        config = ReadConfig()
        mysql_config = config.read_config("memory")["mysql"]
        self._db_config = mysql_config
        self.connection = pymysql.connect(
            host=mysql_config["host"],
            port=mysql_config["port"],
            user=mysql_config["user"],
            password=mysql_config["password"],
            database=mysql_config["database"],
            charset='utf8mb4',
            cursorclass=pymysql.cursors.DictCursor,
            autocommit=True,
        )
        self._ensure_tables()

    def _ensure_connection(self):
        """确保连接存活，断开时自动重连。"""
        try:
            self.connection.ping(reconnect=True)
        except Exception:
            self._init_client()

    def _ensure_tables(self):
        """确保 chat_session 会话元数据表存在（存放 AI 生成标题等）。

        注意：所有 VARCHAR 列显式使用 utf8mb4_unicode_ci，
        与 chat_history.sessionId/messageType 的排序规则保持一致，
        避免 LEFT JOIN 时出现 "Illegal mix of collations"。
        """
        self._ensure_connection()
        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS chat_session (
                    sessionId VARCHAR(64)  CHARACTER SET utf8mb4
                                           COLLATE utf8mb4_unicode_ci NOT NULL
                                           PRIMARY KEY COMMENT '会话ID',
                    userId    BIGINT       NOT NULL COMMENT '用户ID（隔离用）',
                    title     VARCHAR(64)  CHARACTER SET utf8mb4
                                           COLLATE utf8mb4_unicode_ci NOT NULL
                                           DEFAULT '' COMMENT 'AI 生成或用户指定的会话标题',
                    createdAt DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updatedAt DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                                           ON UPDATE CURRENT_TIMESTAMP,
                    INDEX idx_userId (userId)
                ) ENGINE=InnoDB
                  DEFAULT CHARSET=utf8mb4
                  COLLATE=utf8mb4_unicode_ci
                  COMMENT='会话元数据（AI生成标题等）';
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS chat_tool_call (
                    id           BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
                    sessionId    VARCHAR(64)   CHARACTER SET utf8mb4
                                                COLLATE utf8mb4_unicode_ci NOT NULL,
                    turnId       BIGINT        NULL COMMENT '所属轮次（= chat_history 中该轮 user 消息的 id）',
                    toolName     VARCHAR(128)  NOT NULL COMMENT '工具名',
                    args         JSON          NULL COMMENT '入参',
                    result       MEDIUMTEXT    NULL COMMENT '出参/返回文本',
                    status       VARCHAR(16)   NOT NULL DEFAULT 'running' COMMENT 'running/done/error',
                    errorMessage VARCHAR(512)  NULL COMMENT '失败信息',
                    durationMs   INT           NULL COMMENT '耗时毫秒',
                    userId       BIGINT        NOT NULL,
                    createTime   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    isDelete     TINYINT       NOT NULL DEFAULT 0,
                    INDEX idx_session_turn (sessionId, turnId)
                ) ENGINE=InnoDB
                  DEFAULT CHARSET=utf8mb4
                  COLLATE=utf8mb4_unicode_ci
                  COMMENT='智能问答工具调用记录';
                """
            )
        self.connection.commit()

    def add_message(self, role: str, session_id: str, content: str, user_id: int) -> int:
        """写入一条对话消息到 chat_history 表，返回自增 id（作为该轮的 turnId 来源）。"""
        self._ensure_connection()
        with self.connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO chat_history (message, messageType, sessionId, userId) "
                "VALUES (%s, %s, %s, %s)",
                (content, role, session_id, user_id),
            )
            self.connection.commit()
            return int(cursor.lastrowid)

    def get_latest_turn_id(self, session_id: str) -> Optional[int]:
        """获取会话最近一条 user 消息的 id，作为恢复（resume）阶段的轮次归属。"""
        self._ensure_connection()
        with self.connection.cursor() as cursor:
            cursor.execute(
                "SELECT MAX(id) AS tid FROM chat_history "
                "WHERE sessionId = %s AND messageType = 'user' AND isDelete = 0",
                (session_id,),
            )
            row = cursor.fetchone()
            return int(row["tid"]) if row and row.get("tid") is not None else None

    def add_tool_call(self, session_id: str, turn_id: int, tool_name: str, args: str,
                      user_id: int, status: str = "running", result: Optional[str] = None,
                      duration_ms: Optional[int] = None) -> int:
        """插入一条工具调用记录，返回自增 id。"""
        self._ensure_connection()
        with self.connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO chat_tool_call "
                "(sessionId, turnId, toolName, args, result, status, durationMs, userId) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (session_id, turn_id, tool_name, args, result, status, duration_ms, user_id),
            )
            return int(cursor.lastrowid)

    def update_tool_call(self, tool_call_id: int, status: str, result: Optional[str] = None,
                         error_message: Optional[str] = None, duration_ms: Optional[int] = None) -> None:
        """更新工具调用记录的状态/结果/耗时/错误。"""
        self._ensure_connection()
        with self.connection.cursor() as cursor:
            cursor.execute(
                "UPDATE chat_tool_call SET status = %s, result = %s, errorMessage = %s, "
                "durationMs = %s WHERE id = %s",
                (status, result, error_message, duration_ms, tool_call_id),
            )

    def get_history(self, session_id: str, limit: int = 50) -> List[Dict[str, str]]:
        """获取历史消息（按时间正序，用于降级恢复到 Redis）。"""
        self._ensure_connection()
        with self.connection.cursor() as cursor:
            cursor.execute(
                "SELECT message, messageType FROM chat_history "
                "WHERE sessionId = %s AND isDelete = 0 "
                "ORDER BY createTime ASC LIMIT %s",
                (session_id, limit),
            )
            rows = cursor.fetchall()
            # 统一输出格式：{role, content}
            return [
                {"role": row["messageType"], "content": row["message"]}
                for row in rows
            ]

    def get_llm_models(self, enabled_only: bool = True) -> List[Dict]:
        """查询 LLM 模型配置清单（供问答模型选择，逻辑删除过滤）。"""
        self._ensure_connection()
        sql = (
            "SELECT id, provider, model_name, display_name, base_url, api_key, "
            "is_reasoner, temperature, enabled, sort_order, userId, context_window FROM llm_model "
            "WHERE isDeleted = 0"
        )
        if enabled_only:
            sql += " AND enabled = 1"
        sql += " ORDER BY sort_order ASC, id ASC"
        with self.connection.cursor() as cursor:
            cursor.execute(sql)
            return cursor.fetchall() or []

    def get_llm_model_by_id(self, model_id: int) -> Optional[Dict]:
        """按 id 查询单个 LLM 模型配置（供问答时动态构造 LLM，逻辑删除过滤）。"""
        self._ensure_connection()
        with self.connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, provider, model_name, display_name, base_url, api_key, "
                "is_reasoner, temperature, enabled, userId, context_window FROM llm_model "
                "WHERE id = %s AND isDeleted = 0",
                (model_id,),
            )
            return cursor.fetchone()

    def get_llm_models_for_user(self, user_id: int, enabled_only: bool = False) -> List[Dict]:
        """查询用户自己的 LLM 模型（userId 匹配），用户间严格隔离，无共享模型。"""
        self._ensure_connection()
        sql = (
            "SELECT id, provider, model_name, display_name, base_url, api_key, "
            "is_reasoner, temperature, enabled, sort_order, userId, context_window FROM llm_model "
            "WHERE isDeleted = 0 AND userId = %s"
        )
        if enabled_only:
            sql += " AND enabled = 1"
        sql += " ORDER BY sort_order ASC, id ASC"
        with self.connection.cursor() as cursor:
            cursor.execute(sql, (user_id,))
            return cursor.fetchall() or []

    def create_llm_model(self, data: Dict) -> int:
        """新增 LLM 模型配置（归属指定用户）。"""
        self._ensure_connection()
        with self.connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO llm_model (provider, model_name, display_name, base_url, api_key, "
                "is_reasoner, temperature, enabled, sort_order, userId, context_window) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    data["provider"], data["model_name"], data["display_name"],
                    data["base_url"], data["api_key"],
                    1 if data.get("is_reasoner") else 0,
                    float(data.get("temperature") or 0.3),
                    1 if data.get("enabled", 1) else 0,
                    int(data.get("sort_order") or 0),
                    data.get("user_id"),
                    data.get("context_window"),
                ),
            )
            return int(cursor.lastrowid)

    def update_llm_model(self, model_id: int, user_id: int, data: Dict) -> int:
        """更新模型配置（仅属主可改；api_key 为空/缺省表示不修改）。"""
        self._ensure_connection()
        sets, params = [], []
        for col, key in (("provider", "provider"), ("model_name", "model_name"),
                         ("display_name", "display_name"), ("base_url", "base_url")):
            if data.get(key) is not None:
                sets.append(f"{col} = %s")
                params.append(data[key])
        if data.get("api_key"):  # 留空 = 保持原 key
            sets.append("api_key = %s")
            params.append(data["api_key"])
        if data.get("is_reasoner") is not None:
            sets.append("is_reasoner = %s")
            params.append(1 if data["is_reasoner"] else 0)
        if data.get("enabled") is not None:
            sets.append("enabled = %s")
            params.append(1 if data["enabled"] else 0)
        if data.get("context_window") is not None:
            sets.append("context_window = %s")
            params.append(data["context_window"])
        if not sets:
            return 0
        params.extend([model_id, user_id])
        with self.connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE llm_model SET {', '.join(sets)} "
                "WHERE id = %s AND userId = %s AND isDeleted = 0",
                tuple(params),
            )
            return cursor.rowcount

    def delete_llm_model(self, model_id: int, user_id: int) -> int:
        """逻辑删除模型配置（仅属主可删）。

        isDeleted 设为记录 id（而非 1），使唯一键 (provider, model_name, isDeleted)
        允许多条同 provider+model_name 的已删除记录共存（活跃记录 isDeleted=0 唯一）。
        """
        self._ensure_connection()
        with self.connection.cursor() as cursor:
            cursor.execute(
                "UPDATE llm_model SET isDeleted = id WHERE id = %s AND userId = %s AND isDeleted = 0",
                (model_id, user_id),
            )
            return cursor.rowcount

    def log_request(self, user_id, model_name: str, prompt_tokens: int = 0,
                    completion_tokens: int = 0, total_tokens: int = 0,
                    duration: int = 0, status: str = "success",
                    error_message: str = "") -> int:
        """记录一次 LLM 调用到 request_log 表（供用量统计）。"""
        self._ensure_connection()
        with self.connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO request_log (userId, modelName, promptTokens, "
                "completionTokens, totalTokens, duration, status, errorMessage) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (user_id, model_name, prompt_tokens, completion_tokens,
                 total_tokens, duration, status, error_message),
            )
            return int(cursor.lastrowid)


    def get_session_messages(self, session_id: str) -> List[Dict[str, str]]:
        """获取会话的完整消息列表（供前端展示历史对话），并合并工具调用信息。

        工具调用按 turnId 归属到该轮 user 消息之后的第一条 ai 消息下；
        不返回空 running 记录之外的内容，历史加载时统一以 done/error 状态展示。
        """
        self._ensure_connection()
        with self.connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, message, messageType FROM chat_history "
                "WHERE sessionId = %s AND isDelete = 0 "
                "ORDER BY id ASC",
                (session_id,),
            )
            history = cursor.fetchall()
            cursor.execute(
                "SELECT id, turnId, toolName, args, result, status, errorMessage, durationMs "
                "FROM chat_tool_call "
                "WHERE sessionId = %s AND isDelete = 0 "
                "ORDER BY id ASC",
                (session_id,),
            )
            calls = cursor.fetchall()

        calls_by_turn: Dict[int, List[Dict]] = {}
        for c in calls:
            calls_by_turn.setdefault(c["turnId"], []).append(c)

        messages: List[Dict[str, str]] = []
        current_turn: Optional[int] = None
        for row in history:
            role = row["messageType"]
            msg: Dict[str, str] = {"role": role, "content": row["message"]}
            if role == "user":
                current_turn = int(row["id"])
            elif role == "ai" and current_turn is not None and current_turn in calls_by_turn:
                msg["toolCalls"] = [
                    {
                        "tool": c["toolName"],
                        "input": c["args"] or "",
                        "output": c["result"] or "",
                        "status": c["status"],
                        "durationMs": c["durationMs"] or 0,
                    }
                    for c in calls_by_turn[current_turn]
                ]
            messages.append(msg)
        return messages

    def get_sessions(self, user_id: int, limit: int = 50) -> List[Dict]:
        """获取指定用户的历史会话列表（按最近活跃时间倒序）。

        优先返回 chat_session.title（AI 生成或用户指定的会话标题），
        未设置时降级为 chat_history 中该会话的第一条消息作为标题。
        """
        self._ensure_connection()
        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT h.sessionId                AS sessionId,
                       COALESCE(NULLIF(cs.title, ''), MIN(h.message))
                                                        AS title,
                       MIN(h.message)              AS firstMessage,
                       MAX(h.message)              AS lastMessage,
                       LEAST(IFNULL(cs.createdAt, MIN(h.createTime)),
                             MIN(h.createTime))      AS createdAt,
                       GREATEST(IFNULL(cs.updatedAt, MAX(h.createTime)),
                                MAX(h.createTime))    AS updatedAt,
                       COUNT(*)                    AS messageCount
                FROM chat_history h
                LEFT JOIN chat_session cs
                       ON cs.sessionId = h.sessionId AND cs.userId = h.userId
                WHERE h.userId = %s AND h.isDelete = 0
                GROUP BY h.sessionId
                ORDER BY updatedAt DESC
                LIMIT %s
                """,
                (user_id, limit),
            )
            return cursor.fetchall()

    def upsert_session_title(self, session_id: str, user_id: int, title: str) -> None:
        """写入或更新会话标题。

        调用方需在写入前保证 title 长度合理（建议 ≤ 20 中文字）。
        """
        self._ensure_connection()
        safe_title = (title or "").strip()[:64]
        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO chat_session (sessionId, userId, title)
                VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    title = VALUES(title),
                    updatedAt = CURRENT_TIMESTAMP
                """,
                (session_id, user_id, safe_title),
            )
            self.connection.commit()

    def delete_session(self, session_id: str, user_id: int) -> int:
        """逻辑删除会话（isDelete=1）+ 同步清除 chat_session 元数据。

        仅允许删除自己的会话。返回 chat_history 受影响行数。
        """
        self._ensure_connection()
        with self.connection.cursor() as cursor:
            affected = cursor.execute(
                "UPDATE chat_history SET isDelete = 1 "
                "WHERE sessionId = %s AND userId = %s AND isDelete = 0",
                (session_id, user_id),
            )
            cursor.execute(
                "DELETE FROM chat_session WHERE sessionId = %s AND userId = %s",
                (session_id, user_id),
            )
            self.connection.commit()
            return affected

    def get_rules(self, model_id: int) -> List[Dict]:
        """查询指定模型下启用的推理规则（含条件与动作），供规则引擎加载。

        返回结构与 rule_engine.Rule.from_dict 的输入一致：
        [{id, name, description, priority, conditions:[...], actions:[...]}]
        """
        self._ensure_connection()
        with self.connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, name, description, priority FROM rule "
                "WHERE modelId = %s AND enabled = 1 AND isDeleted = 0 "
                "ORDER BY priority DESC, id ASC",
                (model_id,),
            )
            rules = cursor.fetchall() or []
        if not rules:
            return []

        # 批量查条件与动作，避免逐条 rule 复用同一游标
        ids = [r["id"] for r in rules]
        placeholders = ",".join(["%s"] * len(ids))
        with self.connection.cursor() as cursor:
            cursor.execute(
                f"SELECT ruleId, kind, varName, params FROM rule_condition "
                f"WHERE ruleId IN ({placeholders}) AND isDeleted = 0 "
                f"ORDER BY ruleId ASC, sortOrder ASC, id ASC",
                tuple(ids),
            )
            cond_rows = cursor.fetchall() or []
        with self.connection.cursor() as cursor:
            cursor.execute(
                f"SELECT ruleId, kind, content, confidence, head, predicate, tail FROM rule_action "
                f"WHERE ruleId IN ({placeholders}) AND isDeleted = 0 "
                f"ORDER BY ruleId ASC, id ASC",
                tuple(ids),
            )
            act_rows = cursor.fetchall() or []

        cond_map: Dict[int, list] = {}
        for c in cond_rows:
            params = c["params"]
            if isinstance(params, str):
                try:
                    params = json.loads(params)
                except Exception:
                    params = {}
            cond = {"kind": c["kind"], "var": c["varName"] or ""}
            if isinstance(params, dict):
                cond.update(params)
            cond_map.setdefault(c["ruleId"], []).append(cond)

        act_map: Dict[int, list] = {}
        for a in act_rows:
            act_map.setdefault(a["ruleId"], []).append({
                "kind": a["kind"],
                "content": a["content"] or "",
                "confidence": float(a["confidence"] or 1.0),
                "head": a["head"] or "",
                "predicate": a["predicate"] or "",
                "tail": a["tail"] or "",
            })

        result = []
        for r in rules:
            rid = r["id"]
            result.append({
                "id": str(rid),
                "name": r["name"],
                "priority": int(r["priority"] or 0),
                "description": r["description"] or "",
                "conditions": cond_map.get(rid, []),
                "actions": act_map.get(rid, []),
            })
        return result
