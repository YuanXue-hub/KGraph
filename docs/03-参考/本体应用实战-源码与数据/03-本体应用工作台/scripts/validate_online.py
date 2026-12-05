"""真实在线验收；只读取已注入环境变量，主动运行才会产生 API 费用。"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if not os.getenv('OPENROUTER_API_KEY'):
    raise SystemExit('请先在获授权的进程中注入 OPENROUTER_API_KEY。未执行任何在线调用。')

from backend.app import Run, Request

records = []
cases = [Request(strategy='semantic', clue='张三反馈咖啡机主机收到了，但奶泡壶一直没到'),
         Request(mode='agent', clue='20260919001042'),
         Request(mode='agent', clue='咖啡机'), Request(mode='knowledge')]
for request in cases:
    run = Run(request)
    run.execute()
    if run.status == 'waiting':
        chosen = run.candidates[0]['order_number']
        run.execute(chosen)
    records.append({'request': request.model_dump(), 'status': run.status, 'events': run.events, 'result': run.result})
    if run.status != 'completed':
        break
    if request.mode == 'knowledge':
        assert run.result.get('applied_rule', {}).get('document_number') == 'CC-OPS-202609-03'
    if request.mode == 'agent':
        assert run.result['tool_calls'] > 0
    if request.strategy == 'semantic' and request.mode == 'retrieval':
        assert '20260919001042' in [c['order_number'] for c in run.result['candidates']]

output = ROOT / 'artifacts/online-validation.json'
output.parent.mkdir(exist_ok=True)
output.write_text(json.dumps(records, ensure_ascii=False, indent=2)+'\n')
print(json.dumps([{'mode': r['request']['mode'], 'strategy': r['request']['strategy'], 'status': r['status']} for r in records], ensure_ascii=False))
if len(records) != len(cases) or any(r['status'] != 'completed' for r in records):
    raise SystemExit(1)
