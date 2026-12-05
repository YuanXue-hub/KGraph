"""六个真实问答示例：demo.py [1-6|all]，默认运行原来的示例 1。"""
from pathlib import Path
import argparse
import sys

from dotenv import load_dotenv
from ontology_qa.service import OntologyQA

ROOT = Path(__file__).resolve().parent

# 这里只保存问题，不保存答案；每次运行都从本体检索实际依据。
EXAMPLES = {
    "1": ("整单是否签收", "订单 20260919001042 的主机和奶泡壶都签收了吗？"),
    "2": ("追踪具体商品", "订单 20260919001042 的奶泡壶装在哪个包裹里，对应哪张运单？请列出已有物流轨迹，并指出最后一条记录及时间。"),
    "3": ("没有编号的语义查单", "我记得有客户说咖啡机主机已经收到了，但是配套的奶泡壶还没到。请找到相关订单，分别列出客户原话和两个包裹的最新物流记录，并说明记录还不能确认什么。"),
    "4": ("证据不足时说明未知", "订单 20260919001042 的奶泡壶为什么迟迟没有送到？请区分已经确认的物流事实和仍然无法确认的原因。"),
    "5": ("换一笔订单", "订单 20260912030090 买了什么商品，拆成几个包裹，最新物流记录是什么？请根据这笔订单的实际证据回答。"),
    "6": ("查询不存在的编号", "订单 99999999999999 是否签收？"),
}


def run_example(number):
    title, question = EXAMPLES[number]
    print(f"\n示例 {number}：{title}", flush=True)
    print("问题：" + question, flush=True)

    # 每个示例单独初始化，运行计数只属于本次查询；向量索引仍可复用。
    qa = OntologyQA(ROOT / "data/业务本体.owl", ROOT / ".cache/index")
    sdk_type = type(qa.retriever)
    print(f"SDK：{sdk_type.__module__}.{sdk_type.__name__}", flush=True)
    print("正在读取本体并执行查询……", flush=True)
    result = qa.ask(question)

    print("\n" + result["answer"])
    print("引用依据：" + ("、".join(result["evidence_ids"]) or "无"))
    for note in result["limitations"]:
        print("说明：" + str(note))

    print("\n本次查询取到的事实：")
    for packet in result["evidence"]:
        print(f"  订单 {packet['order_number']}，共 {packet['parcel_count']} 个包裹")
        for parcel in packet["parcels"]:
            products = "、".join(item["name"] for item in parcel["items"])
            latest = "；".join(event["status"] + "（" + event["time"] + "）" for event in parcel["latest_events"])
            print(f"  {products}：包裹 {parcel['number']}，运单 {parcel['waybill'] or '缺失'}，最新记录 {latest or '缺失'}")
        source_files = sorted({source["file"] for source in packet["sources"] if source.get("file")})
        print("  来源文件（部分）：" + "、".join(source_files[:3]))
    if not result["evidence"]:
        print("  未找到指定对象，没有以其他订单替代。")

    trace = result["trace"]
    print("\n实际执行信息：")
    print("  本体 SHA256：" + trace["source_sha256"])
    if not trace["model_called"]:
        print("  指定编号不存在，在本体核对后直接返回；未调用在线模型。")
        return result

    modes = {"exact_identifier": "精确编号定位", "online_semantic": "在线向量召回"}
    print("  检索方式：" + modes.get(trace["retrieval_mode"], str(trace["retrieval_mode"])))
    print(f"  SDK：{trace['sdk_entry']}，图查询 {trace['graph_query_calls']} 次，邻居查询 {trace['neighbor_calls']} 次，路径 {trace['sdk_path_count']} 条")
    for call in trace["online_usage"]:
        tokens = call["usage"].get("total_tokens", "接口未提供")
        request_id = call.get("request_id") or "接口未提供"
        print(f"  OpenRouter {call['endpoint']}：HTTP {call['http_status']}，模型 {call['model']}，tokens {tokens}，请求 ID {request_id}")
    print(f"  耗时：{trace['seconds']} 秒", flush=True)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("example", nargs="?", default="1", choices=[*EXAMPLES, "all"])
    parser.add_argument("--list", action="store_true", help="仅列出示例，不调用模型")
    args = parser.parse_args(argv)
    if args.list:
        for number, (title, question) in EXAMPLES.items():
            print(f"{number}. {title}：{question}")
        return 0

    load_dotenv(ROOT / ".env", override=False)
    selected = list(EXAMPLES) if args.example == "all" else [args.example]
    failed = []
    for number in selected:
        try:
            run_example(number)
        except Exception as exc:
            failed.append(number)
            print(f"示例 {number} 运行失败：{exc}", file=sys.stderr, flush=True)
    if len(selected) > 1:
        print(f"\n运行结束：成功 {len(selected) - len(failed)}/{len(selected)}，失败 {len(failed)}。")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
