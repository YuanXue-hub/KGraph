"""可选安全入口：在终端输入 Key，不回显、不保存，适合直播。"""
from pathlib import Path
import getpass
import os
import runpy
import sys

from dotenv import load_dotenv

root = Path(__file__).resolve().parents[1]
load_dotenv(root/'.env', override=False)
if not os.environ.get('OPENROUTER_API_KEY'):
    key = getpass.getpass('OpenRouter API Key（不回显、不保存）：').strip()
    if not key:
        raise SystemExit('没有提供 Key，未运行在线问答。')
    os.environ['OPENROUTER_API_KEY'] = key
sys.path.insert(0, str(root))
runpy.run_path(str(root/'main.py'), run_name='__main__')
