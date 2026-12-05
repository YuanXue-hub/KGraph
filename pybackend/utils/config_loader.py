"""统一配置加载器。

职责：
1. 读取 config.json；
2. 自动加载同目录下的 .env（若安装了 python-dotenv）；
3. 把字符串中的 ${ENV_VAR} 占位符替换为环境变量值（递归处理 dict / list）。

敏感信息（LLM api_key、MySQL / Neo4j 密码）不再写入 config.json，
而是放在 .env 或系统环境变量中，config.json 只保留占位符。
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

# pybackend 根目录（本文件位于 pybackend/utils/config_loader.py）
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
DEFAULT_ENV_PATH = os.path.join(BASE_DIR, ".env")

_PLACEHOLDER = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _load_dotenv(path: str = DEFAULT_ENV_PATH) -> None:
    """加载 .env；不覆盖已存在的环境变量。缺少 python-dotenv 时静默跳过。"""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    if os.path.exists(path):
        load_dotenv(path, override=False)


def _resolve(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: _resolve(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve(v) for v in node]
    if isinstance(node, str):
        return _PLACEHOLDER.sub(lambda m: os.environ.get(m.group(1), ""), node)
    return node


def load_config(config_path: str | None = None) -> dict:
    """读取并解析配置，${ENV_VAR} 会被替换为环境变量值。"""
    _load_dotenv()
    path = config_path or DEFAULT_CONFIG_PATH
    with open(path, "r", encoding="utf-8") as f:
        return _resolve(json.load(f))
