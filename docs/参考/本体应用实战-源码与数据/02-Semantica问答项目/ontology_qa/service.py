"""主讲文件：用真实 Semantica 接口连接检索、图路径和在线回答。"""
import importlib.metadata
import json
import os
import time

# 关闭不相关的本地模型下载和进度动画；OpenRouter HTTP 请求不受影响。
os.environ.setdefault('HF_HUB_OFFLINE', '1')
os.environ.setdefault('TRANSFORMERS_OFFLINE', '1')
os.environ.setdefault('SEMANTICA_DISABLE_PROGRESS', '1')

from semantica.context import ContextRetriever

from .adapters import OnlineOrderIndex, OrderGraphAdapter
from .ontology import OrderOntology
from .openrouter import OpenRouter


class OntologyQA:
    def __init__(self, owl_file, cache_dir='.cache/index', provider=None):
        # 1. 读取 OWL，并准备在线向量与图数据的接口适配。
        self.data = OrderOntology(owl_file)
        self.model = provider or OpenRouter()
        self.index = OnlineOrderIndex(self.data, self.model, cache_dir)
        self.graph = OrderGraphAdapter(self.data, self.index)
        # 2. 真实 Semantica SDK 负责候选整理、图路径和问答流程。
        self.retriever = ContextRetriever(knowledge_graph=self.graph,
                                          hybrid_alpha=1.0, use_graph_expansion=True)

    def prepare(self):
        return self.index.prepare()

    def retrieve(self, question):
        contexts = self.retriever.retrieve(question, max_results=3, max_hops=2)
        return [{'order_number': c.metadata.get('order_number'), 'content': c.content, 'source': c.source, 'score': c.score,
                 'related_entities': c.related_entities} for c in contexts]

    def ask(self, question):
        started = time.monotonic()
        if not question.strip():
            raise ValueError('问题不能为空。')
        # 未知精确编号直接报告缺失，不让语义检索选一笔相似订单冒充。
        import re
        ids = re.findall(r'(?<!\d)\d{14}(?!\d)', question)
        unknown = [n for n in ids if n not in self.data.packets]
        if unknown:
            return {'answer': '本体中未找到订单：'+ '、'.join(unknown), 'evidence_ids': [], 'evidence': [],
                    'limitations': ['未用相似订单替代指定编号。'], 'trace': {'model_called': False, 'source_sha256': self.data.sha256}}
        usage_start = len(self.model.usage)
        # 3. SDK 执行检索、路径构造，并调用在线模型的 generate(prompt)。
        result = self.retriever.query_with_reasoning(question, llm_provider=self.model,
                                                    max_results=3, max_hops=2)
        # 4. 返回可核对的回答及完整业务依据，不只依赖框架的短摘要。
        try:
            answer = json.loads(result['response'])
        except (ValueError, TypeError, KeyError):
            raise RuntimeError('问答未完成：SDK 没有返回有效模型回答，请检查网络、Key 和运行日志。') from None
        packets = [self.data.packets[n] for n in self.graph.selected_orders]
        allowed = {p['evidence_id'] for p in packets}
        cited = answer.get('evidence_ids')
        if not isinstance(answer.get('answer'), str) or not isinstance(cited, list) or not isinstance(answer.get('limitations'), list):
            raise RuntimeError('模型回答结构不符合约定。')
        if not cited or not set(cited).issubset(allowed):
            raise RuntimeError('回答引用了未知证据或没有引用依据，未作为成功结果返回。')
        answer['answer'] = '以下根据本体快照中的记录回答，之后的状态未知。\n\n'+answer['answer']
        if self.index.last_mode == 'online_semantic':
            answer['limitations'].append('语义检索返回的是有限候选，不代表全部相关订单。')
        return dict(answer, evidence=[p for p in packets if p['evidence_id'] in cited],
                    trace={'semantica_version': importlib.metadata.version('semantica'),
                           'model_called': True,
                           'sdk_entry': 'ContextRetriever.query_with_reasoning',
                           'source_sha256': self.data.sha256, 'graph_query_calls': self.graph.query_calls,
                           'neighbor_calls': self.graph.neighbor_calls, 'vector_search_calls': self.index.searches,
                           'sdk_path_count': result.get('num_reasoning_paths'), 'sdk_example_path': result.get('reasoning_path'),
                           'candidate_orders': self.graph.selected_orders, 'index_cache_hit': self.index.cache_hit,
                           'retrieval_mode': self.index.last_mode,
                           'seconds': round(time.monotonic()-started, 2), 'online_usage': self.model.usage[usage_start:]})
