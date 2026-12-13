#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""西太平洋军事态势图谱 —— 端到端辅助决策问答验证。

对构建好的「西太平洋态势图谱模型」运行多轮辅助决策问答，验证目标识别、
威胁评估、决策支持、关联分析四类核心能力，输出完整回答用于验收报告。
"""
import json
import sys

import requests

BASE = "http://localhost:8888/api"
MODEL_ID = 2131716886746906626

QUESTIONS = [
    ("目标识别", "美军在西太平洋地区部署了哪些作战平台？"),
    ("威胁评估", "哪些武器可以打击或威胁美军的乔治华盛顿号航母？"),
    ("决策支持", "针对美军航母进入南海的态势，我方有哪些反制手段？"),
    ("关联分析", "F-35A闪电II部署在哪个基地、属于哪个部队单位？"),
]


def ask(sess, session_id, message):
    body = {"message": message, "modelId": MODEL_ID, "sessionId": session_id}
    r = sess.post(f"{BASE}/v1/chat/agent/stream", json=body, stream=True, timeout=120)
    r.encoding = "utf-8"
    answer_parts = []
    for line in r.iter_lines(decode_unicode=True):
        if not line or not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        try:
            evt = json.loads(payload)
        except Exception:
            continue
        if evt.get("type") == "answer":
            answer_parts.append(evt.get("content", ""))
    return "".join(answer_parts).strip()


def main():
    s = requests.Session()
    r = s.post(f"{BASE}/user/login", json={"userAccount": "admin", "userPassword": "12345678"})
    if r.json().get("code") != 0:
        print("[失败] 登录失败")
        sys.exit(1)

    r = s.post(f"{BASE}/v1/chat/session/create")
    session_id = str(r.json().get("sessionId"))
    print(f"会话 sessionId: {session_id}\n")

    for idx, (label, q) in enumerate(QUESTIONS, 1):
        print(f"==================== Q{idx} · {label} ====================")
        print(f"问题：{q}\n")
        ans = ask(s, session_id, q)
        print(f"回答：\n{ans}\n")
        if not ans:
            print("[警告] 未获取到回答\n")


if __name__ == "__main__":
    main()
