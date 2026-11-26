"""将 RDF 业务事实与在线向量接口适配为 Semantica 的检索接口。"""
from array import array
import hashlib
import json
from pathlib import Path
import re
import sys


class OnlineOrderIndex:
    def __init__(self, ontology, provider, cache_dir):
        self.ontology, self.provider = ontology, provider
        self.cache_dir = Path(cache_dir)
        self.numbers = sorted(ontology.packets)
        self.texts = [ontology.search_text(ontology.packets[n]) for n in self.numbers]
        self.vectors = None
        self.last_query = None
        self.last_candidates = []
        self.searches = 0
        self.cache_hit = False
        self.last_mode = None

    def prepare(self):
        config = {'source': self.ontology.sha256, 'model': self.provider.embedding_model,
                  'dimensions': self.provider.dimensions, 'text_sha': hashlib.sha256('\n'.join(self.texts).encode()).hexdigest(),
                  'format': 'order-summary-v1'}
        key = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
        path = self.cache_dir/(key+'.json')
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_hit = path.exists() and path.with_suffix('.f32').exists()
        if self.cache_hit:
            meta = json.loads(path.read_text());flat = array('f');flat.frombytes(path.with_suffix('.f32').read_bytes())
            if meta['byteorder'] != sys.byteorder:
                flat.byteswap()
            d = self.provider.dimensions
            if len(flat) != d*len(self.numbers) or meta['orders'] != self.numbers:
                raise ValueError('索引缓存不完整，请删除当前 .cache/index 后重建。')
            self.vectors = [flat[i:i+d] for i in range(0, len(flat), d)]
        else:
            self.vectors = self.provider.embed(self.texts)
            path.with_suffix('.f32').write_bytes(array('f', (x for v in self.vectors for x in v)).tobytes())
            path.write_text(json.dumps({'config': config, 'orders': self.numbers, 'byteorder': sys.byteorder}, ensure_ascii=False))
        return {'documents': len(self.numbers), 'dimensions': self.provider.dimensions, 'cache_hit': self.cache_hit}

    def candidates(self, query, limit):
        # 精确编号优先：不存在的编号不能被语义相似的另一笔订单替代。
        identifiers = list(dict.fromkeys(re.findall(r'(?<!\d)\d{14}(?!\d)', query)))
        if identifiers:
            self.last_mode = 'exact_identifier'
            return [(n, 1.0) for n in identifiers if n in self.ontology.packets][:limit]
        self.last_mode = 'online_semantic'
        if self.vectors is None:
            self.prepare()
        if self.last_query != query:
            q = self.provider.embed([query])[0]
            scored = [(n, sum(x*y for x,y in zip(q,v))) for n,v in zip(self.numbers,self.vectors)]
            self.last_candidates = sorted(scored, key=lambda x: -x[1])
            self.last_query = query
        return self.last_candidates[:limit]

    def search(self, query, limit=5):
        """真实在线向量召回的结果交给 ContextRetriever 合并和排序。"""
        self.searches += 1
        return [{'id': n, 'content': self.ontology.context_text(self.ontology.packets[n]), 'score': float(score),
                 'source': 'vector:'+n, 'metadata': {'order_number': n, 'node_id': self.ontology.packets[n]['entity_id']}}
                for n, score in self.candidates(query, limit)]


class OrderGraphAdapter:
    def __init__(self, ontology, index):
        self.ontology, self.index = ontology, index
        self.selected_orders = []
        self.query_calls = 0
        self.neighbor_calls = 0
        self.scope = set()

    def query(self, query):
        self.query_calls += 1
        self.selected_orders = []
        self.scope = set()
        candidates = [(item['id'], item['score']) for item in self.index.search(query, limit=3)]
        self.selected_orders = [n for n, score in candidates]
        self.scope = {node for n in self.selected_orders for node in self.ontology.packets[n]['node_ids']}
        return [{'id': self.ontology.packets[n]['entity_id'], 'type': 'Order',
                 'content': self.ontology.context_text(self.ontology.packets[n]), 'score': float(score),
                 'metadata': {'order_number': n, 'node_id': self.ontology.packets[n]['entity_id']}}
                for n, score in candidates]

    def get_neighbors(self, node_id, hops=2):
        self.neighbor_calls += 1
        visited, frontier = {node_id}, {node_id}
        for _ in range(hops):
            nxt = set()
            for edge in self.ontology.relationships:
                if edge['source'] in frontier and edge['target'] in self.scope:
                    nxt.add(edge['target'])
                if edge['target'] in frontier and edge['source'] in self.scope:
                    nxt.add(edge['source'])
            frontier = nxt-visited;visited.update(frontier)
        # 保存起点，便于后续 Semantica 路径构造从订单出发。
        ordered = [node_id]+sorted(visited-{node_id})
        return [self.ontology.entities[x] for x in ordered if x in self.ontology.entities]

    def get_entities(self):
        return [self.ontology.entities[x] for x in sorted(self.scope) if x in self.ontology.entities]

    def get_relationships(self):
        return [e for e in self.ontology.relationships if e['source'] in self.scope and e['target'] in self.scope]
