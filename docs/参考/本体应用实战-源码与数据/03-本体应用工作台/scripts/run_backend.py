"""可选的无回显 Key 输入；只传给后端进程，不保存文件。"""
import getpass
import os
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
os.chdir(root)
if '--online' in sys.argv and not os.getenv('OPENROUTER_API_KEY'):
    os.environ['OPENROUTER_API_KEY'] = getpass.getpass('OpenRouter API Key（不回显、不保存）：').strip()
os.execv(sys.executable, [sys.executable, '-m', 'uvicorn', 'backend.app:app', '--host', '127.0.0.1', '--port', '8017'])
