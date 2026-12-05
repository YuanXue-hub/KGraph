#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["rdflib>=7.1,<8"]
# ///
"""合并 Turtle 本体模式与带证据的事实，生成经过读回检查的 RDF/XML。"""

import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import rdflib
from rdflib import Graph, Literal, OWL, RDF, URIRef
from rdflib.compare import isomorphic

# 格式转换保留词法值；数值规范化只能来自已明确的映射规则。
rdflib.NORMALIZE_LITERALS = False


def nonempty(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label}必须是非空字符串")
    return value


def iri(value, label):
    value = nonempty(value, label)
    if not re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", value):
        raise ValueError(f"{label}必须是绝对 IRI")
    if re.search(r'[\s<>"{}|\\^`\x00-\x1f\x7f]', value):
        raise ValueError(f"{label}包含不允许的空白或字符")
    return URIRef(value)


def object_term(value):
    if not isinstance(value, dict):
        raise ValueError("宾语必须是对象")
    if value.get("类型") == "IRI":
        if set(value) != {"类型", "值"}:
            raise ValueError("IRI 宾语只能包含类型和值")
        return iri(value["值"], "宾语值")
    if value.get("类型") != "字面量":
        raise ValueError("宾语类型必须是 IRI 或字面量")
    if set(value) - {"类型", "值", "数据类型", "语言"}:
        raise ValueError("字面量宾语包含未定义字段")
    if not isinstance(value.get("值"), str):
        raise ValueError("字面量值必须是字符串形式的词法值")
    if "语言" in value and "数据类型" in value:
        raise ValueError("字面量不能同时指定语言和数据类型")
    language = nonempty(value["语言"], "语言") if "语言" in value else None
    datatype = iri(value["数据类型"], "数据类型") if "数据类型" in value else None
    literal = Literal(value["值"], lang=language, datatype=datatype, normalize=False)
    if literal.ill_typed is True:
        raise ValueError("字面量词法值与指定数据类型不匹配")
    return literal


def read_facts(path, source_root):
    graph = Graph()
    identifiers = set()
    source_files = set()
    with path.open(encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("记录必须是 JSON 对象")
                required = {"记录ID", "主语", "谓语", "宾语", "依据", "证据"}
                if required - set(row) or set(row) - required - {"映射规则"}:
                    raise ValueError("记录缺少必要字段或包含未定义字段")
                identifier = nonempty(row["记录ID"], "记录ID")
                if identifier in identifiers:
                    raise ValueError(f"重复的记录ID：{identifier}")
                identifiers.add(identifier)
                if row["依据"] not in ("原文", "映射"):
                    raise ValueError("依据必须是原文或映射，不能混入推理结论或候选")
                if row["依据"] == "映射":
                    nonempty(row.get("映射规则"), "映射规则")
                evidence = row["证据"]
                if not isinstance(evidence, list) or not evidence:
                    raise ValueError("证据必须是非空数组")
                for item in evidence:
                    if not isinstance(item, dict) or set(item) != {"文件", "定位", "原文"}:
                        raise ValueError("每项证据必须包含文件、定位和原文")
                    relative = Path(nonempty(item["文件"], "证据文件"))
                    nonempty(item["定位"], "证据定位")
                    nonempty(item["原文"], "证据原文")
                    actual = (source_root / relative).resolve()
                    if relative.is_absolute() or not actual.is_relative_to(source_root):
                        raise ValueError("证据文件必须位于指定来源根目录内并使用相对路径")
                    if not actual.is_file():
                        raise ValueError(f"证据文件不存在：{relative}")
                    source_files.add(actual)
                graph.add((iri(row["主语"], "主语"), iri(row["谓语"], "谓语"), object_term(row["宾语"])))
            except (ValueError, TypeError, KeyError) as error:
                raise ValueError(f"事实文件第 {line_number} 行：{error}") from error
    return graph, len(identifiers), source_files


def write_outputs(payloads, overwrite):
    """先写临时文件，验证失败不改写已有产物。"""
    pending = []
    try:
        for target, content in payloads:
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".ontology-", delete=False) as stream:
                temporary = Path(stream.name)
                pending.append((temporary, target))
                stream.write(content)
        for temporary, target in pending:
            if overwrite:
                os.replace(temporary, target)
            else:
                os.link(temporary, target)
                temporary.unlink()
    finally:
        for temporary, _ in pending:
            temporary.unlink(missing_ok=True)


def build(args):
    schema_path = args.schema.resolve()
    facts_path = args.facts.resolve() if args.facts else None
    source_root = args.source_root.resolve() if args.source_root else None
    output_path = args.output.resolve()
    report_path = args.report.resolve()
    if facts_path and (source_root is None or not source_root.is_dir()):
        raise ValueError("提供事实文件时必须指定存在的 --source-root 目录")
    inputs = {schema_path}
    if facts_path:
        inputs.add(facts_path)
    if output_path == report_path or {output_path, report_path} & inputs:
        raise ValueError("输出、报告和输入必须使用不同文件")
    for target in (output_path, report_path):
        if target.exists() and not args.overwrite:
            raise ValueError(f"输出已存在；授权更新时请使用 --overwrite：{target}")
    if output_path.suffix.lower() != ".owl":
        raise ValueError("此构建脚本的 RDF/XML 输出请使用 .owl 后缀")

    graph = Graph()
    graph.parse(schema_path, format="turtle")
    schema_count = len(graph)
    if not any(graph.subjects(RDF.type, OWL.Ontology)):
        raise ValueError("本体模式缺少 owl:Ontology 声明，请按方案补充")
    facts = Graph()
    count = 0
    source_files = set()
    if facts_path:
        facts, count, source_files = read_facts(facts_path, source_root)
        if {output_path, report_path} & source_files:
            raise ValueError("输出或报告不能覆盖事实引用的原始资料")
        for triple in facts:
            graph.add(triple)

    payload = graph.serialize(format="xml", encoding="utf-8")
    restored = Graph().parse(data=payload, format="xml")
    if not isomorphic(graph, restored):
        raise ValueError("RDF/XML 序列化读回后的图发生变化，未写出产物")

    imports = sorted(str(value) for value in graph.objects(None, OWL.imports))
    report = {
        "状态": "构建与格式检查通过",
        "格式": "RDF/XML",
        "输出": str(output_path),
        "模式来源": str(schema_path),
        "事实来源": str(facts_path) if facts_path else None,
        "统计": {"模式三元组": schema_count, "事实记录": count,
                 "去重事实三元组": len(facts), "合并三元组": len(graph)},
        "检查": {
            "事实记录结构": "通过" if facts_path else "不适用",
            "证据文件存在性": "通过" if facts_path else "不适用",
            "RDF/XML解析": "通过",
            "序列化读回图同构": "通过",
            "证据内容真实性": "未执行",
            "本体方案语义对账": "未执行",
            "完整OWL合规": "未执行",
            "SHACL数据约束": "未执行",
            "OWL逻辑推理": "未执行",
            "目标应用导入": "未执行",
        },
        "外部导入": {"引用": imports, "自动加载": False},
        "说明": "此脚本不证明业务事实正确或本体逻辑一致；事实中的词法值、来源记录与模式公理按输入保留。",
    }
    report_bytes = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    write_outputs([(output_path, payload), (report_path, report_bytes)], args.overwrite)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", type=Path, required=True, help="包含已明确公理的 Turtle 文件")
    parser.add_argument("--facts", type=Path, help="带证据的事实 JSONL，可省略")
    parser.add_argument("--source-root", type=Path, help="事实证据文件的根目录")
    parser.add_argument("--output", type=Path, required=True, help="输出的 .owl 文件")
    parser.add_argument("--report", type=Path, required=True, help="中文 JSON 构建检查报告")
    parser.add_argument("--overwrite", action="store_true", help="允许更新已有输出和报告，不允许覆盖输入")
    args = parser.parse_args()
    try:
        report = build(args)
    except Exception as error:
        print(json.dumps({"状态": "构建失败", "错误": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
