"""三种检索共享同一本体，但执行不同算法，并输出真实中间结果。"""
import re
import threading
from collections import defaultdict

import numpy as np
from rdflib import Literal, URIRef

from .ontology import CC, OrderOntology

TYPE_NAMES = {'Customer': '客户', 'Order': '订单', 'OrderLine': '订单明细', 'Product': '商品',
              'Parcel': '包裹', 'PackingAllocation': '装箱明细', 'Waybill': '运单',
              'LogisticsEvent': '物流事件', 'DeliveryReceipt': '签收回执', 'Receipt': '签收回执',
              'Warehouse': '仓库', 'ServiceTicket': '客服工单', 'Ticket': '客服工单'}


class Retrieval:
    def __init__(self, owl, provider):
        self.data = owl if isinstance(owl, OrderOntology) else OrderOntology(owl)
        self.provider = provider
        # RDFLib 的 SPARQL 解析器有共享初始化状态；多个浏览器预览串行求值。
        self.query_lock = threading.Lock()
        self.adjacency = defaultdict(list)
        for i, edge in enumerate(self.data.relationships):
            edge['id'] = 'edge-' + str(i)
            self.adjacency[edge['source']].append(edge)
            self.adjacency[edge['target']].append(edge)

    def packet(self, number):
        if number not in self.data.packets:
            raise ValueError('本体中没有该订单：' + number)
        return self.data.packets[number]

    def node(self, identifier):
        e = self.data.entities[identifier]
        kind = e['type'].rsplit('#', 1)[-1]
        subject = URIRef(identifier)
        display = e['name']
        if kind == 'Order': display = '订单 · '+self.data.value(subject, CC.orderNumber)[-6:]
        elif kind == 'Parcel': display = '包裹 · '+self.data.value(subject, CC.parcelNumber)[-4:]
        elif kind == 'Waybill': display = '运单 · '+self.data.value(subject, CC.waybillNumber)[-4:]
        elif kind == 'LogisticsEvent':
            display = self.data.value(subject, CC.logisticsStatus)+'\n'+self.data.value(subject, CC.eventTime)[5:16].replace('T',' ')
        elif kind == 'Product': display = self.data.value(subject, CC.productName)
        elif kind == 'OrderLine': display = '商品明细 · '+self.data.value(subject, CC.orderedQuantity)+'件'
        elif kind in ['PackingAllocation','Receipt','Ticket']: display = TYPE_NAMES[kind]
        number_property = {'Order': CC.orderNumber, 'Parcel': CC.parcelNumber, 'Waybill': CC.waybillNumber, 'Ticket': CC.ticketNumber}.get(kind)
        return {'id': identifier, 'label': e['name'], 'display': display, 'kind': kind, 'type': self.data.label(URIRef(e['type'])),
                'identifier': self.data.value(subject, number_property) if number_property else '',
                'event_time': self.data.value(subject, CC.eventTime) if kind == 'LogisticsEvent' else ''}

    def graph(self, number=None, ids=None):
        keep = set(ids if ids is not None else self.packet(number)['node_ids'] if number else self.data.entities)
        return {'nodes': [self.node(x) for x in sorted(keep) if x in self.data.entities],
                'edges': [e for e in self.data.relationships if e['source'] in keep and e['target'] in keep]}

    def details(self, identifier):
        subject = URIRef(identifier)
        return {'node': self.node(identifier), 'properties': [
            {'name': self.data.label(p), 'value': str(o)} for p, o in self.data.graph.predicate_objects(subject)
            if isinstance(o, Literal) and p not in {CC.sourceEvidence, CC.conversationSource}],
            'sources': self.data._sources([subject])}

    def trace(self, strategy, stage, context=None, **values):
        """显示状态来自实际中间结果，不是查询引擎内部执行计划。"""
        if strategy == 'structured' and context:
            # 只画查询实际绑定过的实体，保留被 FILTER 排除的记录供回看。
            ids = set(values.get('visited_node_ids', []))
            context = {'nodes': [n for n in context['nodes'] if n['id'] in ids],
                       'edges': [e for e in context['edges'] if e['source'] in ids and e['target'] in ids]}
        payload = {'strategy': strategy, 'stage': stage, 'state': 'done',
                   'context_graph': context or {'nodes': [], 'edges': []}}
        payload.update(values)
        if strategy == 'semantic' and values.get('anchor'):
            payload.setdefault('seed_node_ids', [values['anchor']])
        return payload

    def edge_ids(self, graph, nodes):
        keep = set(nodes)
        return [e['id'] for e in graph['edges'] if e['source'] in keep and e['target'] in keep]

    def structured(self, number, emit):
        emit('step_start', '绑定订单编号', {'trace': self.trace('structured', 'bind', state='running'), 'order_number': number})
        packet = self.packet(number)
        context = self.graph(number)
        order = packet['entity_id']
        prefix = 'PREFIX cc: <urn:chengchuan:customer-order#>\n'
        binding = '?order a cc:Order ; cc:orderNumber ?identifier . FILTER(STR(?identifier) = '+Literal(number).n3()+')'
        def evaluate(query):
            with self.query_lock:
                return [{str(k): str(v) for k,v in row.asdict().items()} for row in self.data.graph.query(query)]
        bound = evaluate(prefix+'SELECT ?order WHERE { '+binding+' }')
        emit('step', '确定编号对应的订单', {'rows': bound, 'trace': self.trace('structured', 'bind', context,
             active_node_ids=[order], visited_node_ids=[order], active_edge_ids=[], visited_edge_ids=[], bindings=len(bound))})
        left_query = prefix+'SELECT ?order ?parcel WHERE { '+binding+' OPTIONAL { ?order cc:hasParcel ?parcel . } }'
        left = evaluate(left_query)
        parcel_ids = sorted({row['parcel'] for row in left if row.get('parcel')})
        values = ' '.join(URIRef(x).n3() for x in parcel_ids)
        right_query = prefix+"""SELECT ?parcel ?waybill ?event ?time ?status WHERE {
          VALUES ?parcel { $PARCELS }
          OPTIONAL { ?parcel cc:parcelWaybill ?waybill .
            OPTIONAL { ?waybill cc:hasLogisticsEvent ?event .
              ?event cc:eventTime ?time ; cc:logisticsStatus ?status . }
          }
        }""".replace('$PARCELS', values)
        right = evaluate(right_query) if parcel_ids else []
        matched = {order, *parcel_ids}
        for row in right:
            matched.update(row[k] for k in ('waybill','event') if row.get(k))
        matched_edges = self.edge_ids(context, matched)
        emit('step', '匹配两组图模式', {'patterns': [{'label': '订单 → 包裹', 'query': left_query, 'rows': left},
             {'label': '包裹 → 运单 → 事件', 'query': right_query, 'rows': right}],
             'trace': self.trace('structured', 'match', context, active_node_ids=sorted(matched),
             visited_node_ids=sorted(matched), active_edge_ids=matched_edges, visited_edge_ids=matched_edges,
             left_count=len(left), right_count=len(right))})
        where = binding+"""
          OPTIONAL { ?order cc:hasParcel ?parcel . ?parcel cc:parcelNumber ?parcelNo .
            OPTIONAL { ?parcel cc:parcelWaybill ?waybill . ?waybill cc:waybillNumber ?waybillNo .
              OPTIONAL { ?waybill cc:hasLogisticsEvent ?event .
                ?event cc:eventTime ?time ; cc:logisticsStatus ?status . $FILTER }
            }
          }
        """
        fields = '?parcel ?waybill ?event ?parcelNo ?waybillNo ?status ?time'
        join_query = prefix+'SELECT '+fields+' WHERE { '+where.replace('$FILTER','')+' } ORDER BY ?parcelNo ?time'
        joined = evaluate(join_query)
        emit('step', '按共享变量连接记录 · JOIN', {'query': join_query, 'rows': joined,
             'trace': self.trace('structured','join',context,active_node_ids=sorted(matched),visited_node_ids=sorted(matched),
             active_edge_ids=matched_edges,visited_edge_ids=matched_edges,join_count=len(joined),variable='?parcel / ?waybill')})
        condition = 'FILTER NOT EXISTS { ?waybill cc:hasLogisticsEvent ?later . ?later cc:eventTime ?laterTime . FILTER(?laterTime > ?time) }'
        filtered_query = prefix+'SELECT '+fields+' WHERE { '+where.replace('$FILTER',condition)+' } ORDER BY ?parcelNo'
        filtered = evaluate(filtered_query)
        kept = {order}
        for row in filtered:
            kept.update(row[k] for k in ('parcel','waybill','event') if row.get(k))
        excluded = matched-kept
        kept_edges = self.edge_ids(context,kept)
        excluded_edges = [e for e in matched_edges if e not in kept_edges]
        state = dict(visited_node_ids=sorted(matched),visited_edge_ids=matched_edges,
                     active_node_ids=sorted(kept),active_edge_ids=kept_edges,
                     excluded_node_ids=sorted(excluded),excluded_edge_ids=excluded_edges,
                     before_count=len(joined),after_count=len(filtered))
        emit('step','保留最新事件 · FILTER',{'query':filtered_query,'rows':filtered,
             'trace':self.trace('structured','filter',context,**state)})
        projected_fields = ['parcelNo','waybillNo','status','time']
        rows = [{k:row[k] for k in projected_fields if k in row} for row in filtered]
        query = prefix+'SELECT ?parcelNo ?waybillNo ?status ?time WHERE { '+where.replace('$FILTER',condition)+' } ORDER BY ?parcelNo'
        final_state = dict(state, active_node_ids=[], active_edge_ids=[])
        final_trace = self.trace('structured','project',context,**final_state,result_node_ids=sorted(kept),result_edge_ids=kept_edges,
                                 row_count=len(rows),columns=projected_fields)
        emit('step','投影返回指定字段 · SELECT',{'query':query,'rows':rows,'sources':packet['sources'],'trace':final_trace})
        return {'title':'最新物流记录','summary':f'订单 {number}，返回 {len(rows)} 条包裹记录。',
                'query':query,'rows':rows,'graph':final_trace['context_graph'],'packet':packet,'sources':packet['sources'],'trace':final_trace}

    def traverse(self, number, hops, emit, strategy='graph', scope='all'):
        emit('step_start','定位遍历起点',{'order_number':number,
             'trace':self.trace(strategy,'anchor' if strategy=='graph' else 'expand',state='running')})
        packet = self.packet(number)
        allowed = set(packet['node_ids'])
        predicates = {str(CC.hasParcel), str(CC.parcelWaybill), str(CC.hasLogisticsEvent), str(CC.receiptWaybill)} if scope == 'delivery' else None
        root = packet['entity_id']
        visited, frontier = {root}, {root}
        parents = {root: None}
        discovery_edges = set()
        examined_edges = set()
        def context():
            graph = self.graph(ids=visited)
            graph['edges'] = [e for e in graph['edges'] if e['id'] in examined_edges]
            return graph
        def trace(stage, **values):
            return self.trace(strategy, stage, context(), anchor=root, scope=scope,
                              allowed_predicates=sorted(predicates) if predicates else [],
                              direction='both', max_hops=hops, **values)
        def paths():
            found=[]
            for node in sorted(visited):
                chain,edges,moves=[node],[],[]
                current=node
                while parents[current] is not None:
                    parent,edge,direction=parents[current]
                    chain.append(parent);edges.append(edge);moves.append(direction);current=parent
                found.append({'target':node,'node_ids':chain[::-1],'edge_ids':edges[::-1],'directions':moves[::-1]})
            return found
        stage = 'anchor' if strategy=='graph' else 'expand'
        emit('step','起点入队，记录已访问集合',{'graph':self.graph(ids=visited),'order_number':number,'frontier':[root],
             'trace':trace(stage,active_node_ids=[root],visited_node_ids=[root],
             active_edge_ids=[],visited_edge_ids=[],queue=[root],depth=0,paths=paths())})
        layers=[]
        for depth in range(1,hops+1):
            found=set();fresh_edges=set();skipped=0;queue_before=sorted(frontier)
            for node in sorted(frontier):
                for edge in self.adjacency[node]:
                    if predicates is not None and edge['predicate'] not in predicates:continue
                    nxt=edge['target'] if edge['source']==node else edge['source']
                    if nxt not in allowed:continue
                    examined_edges.add(edge['id'])
                    if nxt in visited or nxt in found:
                        skipped+=1;continue
                    found.add(nxt);fresh_edges.add(edge['id'])
                    parents[nxt]=(node,edge['id'],'out' if edge['source']==node else 'in')
            if not found:break
            visited.update(found);discovery_edges.update(fresh_edges);frontier=found
            layers.append({'depth':depth,'added':len(found),'visited':len(visited)})
            emit('step',f'扩展第 {depth} 层，去重后加入队列',{'graph':context(),'frontier':sorted(found),
                 'depth':depth,'added':len(found),'visited':len(visited),
                 'trace':trace('expand',active_node_ids=sorted(found),
                 active_edge_ids=sorted(fresh_edges),visited_node_ids=sorted(visited),visited_edge_ids=sorted(examined_edges),
                 discovery_edge_ids=sorted(discovery_edges),
                 queue_before=queue_before,queue=sorted(found),skipped=skipped,depth=depth,paths=paths())})
        boundary_stage='bound' if strategy=='graph' else 'organize'
        emit('step','检查深度与扩展边界',{'visited':len(visited),'graph':context(),
             'trace':trace(boundary_stage,active_node_ids=sorted(frontier),
             active_edge_ids=[],visited_node_ids=sorted(visited),visited_edge_ids=sorted(examined_edges),
             depth=len(layers),queue=[],paths=paths(),
             boundary='已达到所选跳数' if len(layers)==hops else '当前范围没有新的节点')})
        final_stage='paths' if strategy=='graph' else 'organize'
        final_trace=trace(final_stage,active_node_ids=[],active_edge_ids=[],
                         visited_node_ids=sorted(visited),visited_edge_ids=sorted(examined_edges),
                         result_node_ids=sorted(visited),result_edge_ids=sorted(examined_edges),
                         discovery_edge_ids=sorted(discovery_edges),depth=len(layers),paths=paths(),queue=[])
        emit('step','按父节点回溯发现路径' if strategy=='graph' else '去重并组织节点、关系与来源',
             {'graph':context(),'visited':len(visited),'trace':final_trace})
        sources = self.data._sources([URIRef(n) for n in sorted(visited)])
        return {'title':'关系路径检索完成','summary':f'遍历 {len(layers)} 层，访问 {len(visited)} 个实体；仅表示所选范围。',
                'graph':context(),'layers':layers,'packet':packet,'sources':sources,'trace':final_trace}

    def semantic_candidates(self, clue, emit):
        numbers=sorted(self.data.packets)
        texts=[self.data.search_text(self.data.packets[n]) for n in numbers]
        common={'model':self.provider.embedding_model,'units':len(texts),'dimensions':512,'top_k':5}
        emit('step_start','准备订单语义索引',dict(common,trace=self.trace('semantic','index',state='running',**common)))
        matrix,cached=self.provider.vectors(texts)
        emit('step','订单向量索引就绪',dict(common,cache_hit=cached,trace=self.trace('semantic','index',cache_hit=cached,**common)))
        emit('step_start','将检索线索编码为查询向量',{'clue':clue,'trace':self.trace('semantic','encode',state='running',clue=clue,**common)})
        q,query_cached=self.provider.vectors([clue])
        emit('step','查询向量已生成',{'trace':self.trace('semantic','encode',clue=clue,query_cache_hit=query_cached,**common)})
        scores=matrix @ q[0]
        top=np.argsort(-scores)[:5]
        candidates=[{'order_number':numbers[i],'entity_id':self.data.packets[numbers[i]]['entity_id'],'score':round(float(scores[i]),4),
                     'label':self.data.label(self.data.order_by_number[numbers[i]]),
                     'customer':'、'.join(self.data.packets[numbers[i]]['customers']),
                     'products':'、'.join(p['name'] for p in self.data.packets[numbers[i]]['products'])} for i in top]
        seeds=[c['entity_id'] for c in candidates]
        candidate_graph=self.graph(ids=seeds)
        ranked=self.trace('semantic','rank',candidate_graph,candidates=candidates,active_node_ids=seeds,visited_node_ids=[],
                          active_edge_ids=[],visited_edge_ids=[],seed_node_ids=seeds,**common)
        emit('step','计算余弦相似度并排序 Top-5',{'candidates':candidates,'trace':ranked,
             'notice':'分数表示文本相似程度，不是身份确认或答案正确率。'})
        mapped=self.trace('semantic','map',candidate_graph,candidates=candidates,active_node_ids=seeds,visited_node_ids=seeds,
                          active_edge_ids=[],visited_edge_ids=[],seed_node_ids=seeds,**common)
        emit('step','按实体 ID 映射候选',{'candidates':candidates,'graph':candidate_graph,'trace':mapped,
             'notice':'向量召回只提供候选；业务对象需另行确认。'})
        return candidates

    def lexical_candidates(self, clue):
        found = re.findall(r'(?<!\d)\d{14}(?!\d)', clue)
        if found:
            self.packet(found[0])
            ids = found[:1]
        else:
            ids = [n for n, p in self.data.packets.items() if clue.strip() in self.data.search_text(p)][:6]
        return [{'order_number': n, 'label': self.data.label(self.data.order_by_number[n]),
                 'customer': '、'.join(self.data.packets[n]['customers']),
                 'products': '、'.join(p['name'] for p in self.data.packets[n]['products'])} for n in ids]

    def sdk_context(self, number):
        """真实 SDK 调用；课程的字段与业务范围由适配器给出。"""
        from semantica.context import ContextRetriever
        data, packet, service = self.data, self.packet(number), self

        class Adapter:
            calls = 0
            neighbors = 0

            def query(self, text):
                self.calls += 1
                return [{'id': packet['entity_id'], 'type': 'Order', 'content': data.context_text(packet),
                         'score': 1.0, 'metadata': {'order_number': number, 'node_id': packet['entity_id']}}]

            def get_neighbors(self, node_id, hops=2):
                self.neighbors += 1
                g = service.traverse(number, hops, lambda *args: None)['graph']
                return [data.entities[n['id']] for n in g['nodes']]

            def get_entities(self):
                return [data.entities[n] for n in packet['node_ids'] if n in data.entities]

            def get_relationships(self):
                return service.graph(number)['edges']

        adapter = Adapter()
        retriever = ContextRetriever(knowledge_graph=adapter, hybrid_alpha=1.0, use_graph_expansion=True)
        contexts = retriever.retrieve('订单 ' + number, max_results=3, max_hops=2)
        return {'packet': packet, 'sdk': 'semantica.context.ContextRetriever.retrieve', 'contexts': len(contexts),
                'query_calls': adapter.calls, 'neighbor_calls': adapter.neighbors, 'graph': self.graph(number)}
