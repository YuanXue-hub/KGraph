"""运行：uv run main.py ask '订单 20260919001042 的包裹都签收了吗？'"""
from pathlib import Path
import argparse
import json
import sys

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT/'.env', override=False)

from ontology_qa.service import OntologyQA


def main():
    parser = argparse.ArgumentParser(description='使用 Semantica 与 OpenRouter 查询已有客户订单本体')
    parser.add_argument('action', choices=['inspect', 'prepare', 'retrieve', 'ask'])
    parser.add_argument('question', nargs='?', default='')
    parser.add_argument('--owl', default=str(ROOT/'data/业务本体.owl'))
    parser.add_argument('--output', help='可选：将回答与证据保存为 JSON')
    args = parser.parse_args()
    try:
        qa = OntologyQA(args.owl, ROOT/'.cache/index')
        if args.action == 'inspect': result = qa.data.summary()
        elif args.action == 'prepare': result = qa.prepare()
        elif not args.question.strip(): raise ValueError('retrieve 和 ask 需要提供问题。')
        elif args.action == 'retrieve': result = qa.retrieve(args.question)
        else: result = qa.ask(args.question)
        if args.output:
            target = Path(args.output)
            if target.resolve() == Path(args.owl).resolve():
                raise ValueError('输出路径不能覆盖输入本体。')
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
        if args.action == 'ask':
            print(result['answer'])
            print('\n依据：'+('、'.join(result['evidence_ids']) or '无'))
            for note in result['limitations']: print('说明：'+str(note))
            if args.output: print('\n完整证据：'+str(Path(args.output).resolve()))
        elif args.action == 'retrieve':
            print(f'Semantica 返回 {len(result)} 条候选：')
            for i, row in enumerate(result, 1):
                print(f"{i}. 订单 {row['order_number']}；关联节点 {len(row['related_entities'])} 个")
                print('   来源：'+str(row['source']))
            if args.output: print('完整检索材料：'+str(Path(args.output).resolve()))
        else: print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(f'运行失败：{exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
