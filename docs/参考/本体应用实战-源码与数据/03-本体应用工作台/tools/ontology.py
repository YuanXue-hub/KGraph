"""读取本体，并按客户订单模型组织可核对的事实；不修改输入文件。"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from rdflib import Graph, Literal, Namespace, OWL, RDF, RDFS, URIRef

CC = Namespace('urn:chengchuan:customer-order#')
META = {CC.sourceEvidence, CC.conversationSource}


class OrderOntology:
    """业务字段映射集中在这里；切换领域时需要调整映射。"""

    def __init__(self, path: str | Path, raw: bytes | None = None):
        self.path = Path(path).resolve()
        raw = self.path.read_bytes() if raw is None else raw
        if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
            raise ValueError('请使用不含外部实体的自包含 RDF/XML 文件。')
        self.sha256 = hashlib.sha256(raw).hexdigest()
        self.graph = Graph().parse(data=raw, format='xml')
        ontology = next(self.graph.subjects(RDF.type, OWL.Ontology), None)
        self.title = self.label(ontology) if ontology else self.path.stem
        self.snapshot = self.value(ontology, CC.snapshotAt) if ontology else ''
        self.classes = sorted({s for s in self.graph.subjects(RDF.type, OWL.Class) if isinstance(s, URIRef)}, key=str)
        self.orders = sorted(self.graph.subjects(RDF.type, CC.Order), key=str)
        if not self.orders:
            raise ValueError('文件中没有客户订单业务模型的 Order 实例。当前检索使用 urn:chengchuan:customer-order# 模型；不同模型需先适配字段与关系，不能直接套用当前查询。')
        numbers = [self.value(s, CC.orderNumber) for s in self.orders]
        if any(not n.strip() for n in numbers) or len(numbers) != len(set(numbers)):
            raise ValueError('订单编号缺失或重复，无法确定查询对象；请核对 orderNumber 后重新导入。')
        self.order_by_number = {self.value(s, CC.orderNumber): s for s in self.orders}
        self.entities = {}
        individuals = set(self.graph.subjects(RDF.type, OWL.NamedIndividual))
        for cls in self.classes:
            individuals.update(self.graph.subjects(RDF.type, cls))
        for subject in sorted(individuals, key=str):
            types = sorted(str(t) for t in self.graph.objects(subject, RDF.type) if t != OWL.NamedIndividual)
            self.entities[str(subject)] = {'id': str(subject), 'name': self.label(subject),
                                           'type': types[0] if types else 'Entity'}
        self.relationships = [{'source': str(s), 'target': str(o), 'type': self.label(p), 'predicate': str(p)}
                              for s, p, o in self.graph
                              if str(s) in self.entities and str(o) in self.entities and p != RDF.type]
        self.relationships.sort(key=lambda x: (x['source'], x['predicate'], x['target']))
        self.packets = {number: self._packet(subject) for number, subject in self.order_by_number.items()}

    def label(self, iri):
        return str(self.graph.value(iri, RDFS.label) or str(iri).rsplit('#', 1)[-1])

    def value(self, subject, predicate):
        value = self.graph.value(subject, predicate)
        return '' if value is None else str(value)

    def values(self, subject, predicate):
        return sorted(self.graph.objects(subject, predicate), key=str)

    def _sources(self, subjects):
        found = {}
        for subject in subjects:
            for p in META:
                for value in self.graph.objects(subject, p):
                    try:
                        row = json.loads(str(value))
                    except (ValueError, TypeError):
                        continue
                    if not isinstance(row, dict):
                        continue
                    entry = {'file': row.get('文件'), 'location': row.get('定位')}
                    if entry['file']:
                        found[json.dumps(entry, ensure_ascii=False, sort_keys=True)] = entry
        return sorted(found.values(), key=lambda x: json.dumps(x, sort_keys=True, ensure_ascii=False))

    def _packet(self, order):
        g = self.graph
        related = {order}
        customers = list(g.subjects(CC.placedOrder, order))
        related.update(customers)
        products = []
        for line in self.values(order, CC.hasLine):
            related.add(line)
            product = g.value(line, CC.lineProduct)
            if product:
                related.add(product)
            products.append({'line': self.value(line, CC.lineNumber),
                             'name': self.value(product, CC.productName) if product else '',
                             'sku': self.value(product, CC.sku) if product else '',
                             'quantity': self.value(line, CC.orderedQuantity)})
        parcels = []
        for parcel in self.values(order, CC.hasParcel):
            related.add(parcel)
            allocations = list(g.subjects(CC.allocationParcel, parcel))
            related.update(allocations)
            items = []
            for allocation in allocations:
                line = g.value(allocation, CC.allocationLine)
                product = g.value(line, CC.lineProduct) if line else None
                items.append({'name': self.value(product, CC.productName) if product else '',
                              'quantity': self.value(allocation, CC.packedQuantity)})
            waybill = g.value(parcel, CC.parcelWaybill)
            events, receipts = [], []
            if waybill:
                related.add(waybill)
                for event in self.values(waybill, CC.hasLogisticsEvent):
                    related.add(event)
                    events.append({'id': self.value(event, CC.eventNumber), 'time': self.value(event, CC.eventTime),
                                   'status': self.value(event, CC.logisticsStatus),
                                   'location': self.value(event, CC.eventLocation),
                                   'description': self.value(event, CC.eventDescription)})
                for receipt in g.subjects(CC.receiptWaybill, waybill):
                    related.add(receipt)
                    receipts.append({self.label(p): str(o) for p, o in g.predicate_objects(receipt)
                                     if isinstance(o, Literal) and p not in META})
            # 保留并列最新事件；无事件也保留包裹，避免连接查询把缺失记录藏起来。
            dated = [(datetime.fromisoformat(e['time'].replace('Z', '+00:00')), e) for e in events if e['time']]
            latest = [e for t, e in dated if t == max(d[0] for d in dated)] if dated else []
            parcels.append({'number': self.value(parcel, CC.parcelNumber), 'items': items,
                            'waybill': self.value(waybill, CC.waybillNumber) if waybill else '',
                            'latest_events': latest, 'events': events, 'receipts': receipts})
        conversations = []
        for ticket in g.subjects(CC.ticketOrder, order):
            related.add(ticket)
            for value in g.objects(ticket, CC.conversationSource):
                try:
                    record = json.loads(str(value))
                    conversations.append({'ticket': self.value(ticket, CC.ticketNumber),
                                          'kind': '客户陈述，待物流事实核对', 'text': record.get('原文', ''),
                                          'file': record.get('文件'), 'location': record.get('定位')})
                except (ValueError, AttributeError):
                    continue
        number = self.value(order, CC.orderNumber)
        return {'evidence_id': 'E-'+number, 'order_number': number, 'entity_id': str(order),
                'sales_channel': self.value(order, CC.salesChannel),
                'snapshot': self.snapshot or None,
                'customers': [self.label(c) for c in customers], 'products': products,
                'manifest_complete': self.value(order, CC.manifestComplete), 'parcel_count': len(parcels),
                'parcels': parcels, 'conversations': conversations,
                'sources': self._sources(related), 'node_ids': sorted(map(str, related)),
                'scope': '只表示本体中的记录；最新按 eventTime 比较，不代表实时状态。'}

    def search_text(self, packet):
        """检索单元为一笔订单的概述，避免按数字 ID 的相似度串错业务对象。"""
        lines = ['订单 '+packet['order_number'], '客户：'+'、'.join(packet['customers'])]
        for p in packet['products']:
            lines.append(f"商品：{p['name']}，数量 {p['quantity']}")
        for p in packet['parcels']:
            item_names = '、'.join(i['name'] for i in p['items'])
            statuses = '、'.join(e['status'] for e in p['latest_events']) or '无物流事件'
            lines.append(f"{item_names}：最新物流记录 {statuses}")
        for c in packet['conversations']:
            lines.append('客户会话（陈述待核实）：'+c['text'])
        return '\n'.join(lines)

    def context_text(self, packet):
        allowed = {k: v for k, v in packet.items() if k not in ('node_ids', 'entity_id')}
        return f"证据编号 [{packet['evidence_id']}]\n"+json.dumps(allowed, ensure_ascii=False)

    def summary(self):
        return {'file': str(self.path), 'sha256': self.sha256, 'triples': len(self.graph),
                'individuals': len(self.entities), 'relations': len(self.relationships), 'orders': len(self.orders),
                'classes': len(self.classes)}

    def model(self):
        def properties(kind):
            return [{'id': str(s), 'label': self.label(s),
                     'domain': [self.label(v) for v in self.graph.objects(s, RDFS.domain) if isinstance(v, URIRef)],
                     'range': [self.label(v) for v in self.graph.objects(s, RDFS.range) if isinstance(v, URIRef)]}
                    for s in sorted(set(self.graph.subjects(RDF.type, kind)), key=str) if isinstance(s, URIRef)]
        return {'classes': [{'id': str(c), 'label': self.label(c), 'instances': len(set(self.graph.subjects(RDF.type, c)))} for c in self.classes],
                'object_properties': properties(OWL.ObjectProperty), 'data_properties': properties(OWL.DatatypeProperty)}
