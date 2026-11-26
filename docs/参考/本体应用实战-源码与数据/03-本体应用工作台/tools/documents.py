"""PDF 条款、混合检索与显式业务条件核对。"""
import re

import jieba
import numpy as np
import pdfplumber
from rank_bm25 import BM25Okapi

jieba.setLogLevel(40)


class Documents:
    def __init__(self, folder, provider):
        self.provider = provider
        self.files = sorted(folder.glob('*.pdf'))
        self.chunks = []
        self.documents = []
        for file_index, file in enumerate(self.files):
            document = {'id': str(file_index), 'name': file.name, 'pages': 0}
            with pdfplumber.open(file) as pdf:
                document['pages'] = len(pdf.pages)
                full = '\n'.join(page.extract_text() or '' for page in pdf.pages)
                id_match = re.search(r'CC-[A-Z]+-\d+-\d+', full)
                document['number'] = id_match.group() if id_match else file.stem
                for page_number, page in enumerate(pdf.pages, 1):
                    words = page.extract_words()
                    lines = []
                    for word in words:
                        if word['top'] < 75 or word['bottom'] > page.height - 55:
                            continue
                        if lines and abs(lines[-1]['top'] - word['top']) < 4:
                            lines[-1]['words'].append(word)
                        else:
                            lines.append({'top': word['top'], 'words': [word]})
                    groups = []
                    for line in lines:
                        if groups and line['top'] - groups[-1][-1]['top'] < 22:
                            groups[-1].append(line)
                        else:
                            groups.append([line])
                    for group in groups:
                        ws = [w for line in group for w in line['words']]
                        text = '\n'.join(''.join(w['text'] for w in line['words']) for line in group)
                        if len(text) < 10:
                            continue
                        self.chunks.append({'id': f'{file_index}-{page_number}-{len(self.chunks)}', 'doc_id': str(file_index),
                          'document': file.name, 'document_number': document['number'], 'page': page_number, 'text': text,
                          'effective_date': None, 'bbox': [min(w['x0'] for w in ws)/page.width, min(w['top'] for w in ws)/page.height,
                          max(w['x1'] for w in ws)/page.width, max(w['bottom'] for w in ws)/page.height]})
            self.documents.append(document)
        self.bm25 = BM25Okapi([list(jieba.cut(c['text'])) for c in self.chunks])

    def search(self, query, emit, hybrid=True):
        emit('step', '读取条款与原文定位', {'documents': self.documents, 'chunks': len(self.chunks), 'query': query})
        lexical = np.asarray(self.bm25.get_scores(list(jieba.cut(query))))
        lexical_rank = np.argsort(-lexical)
        emit('step', 'BM25 关键词检索', {'candidates': [dict(self.chunks[i], bm25=round(float(lexical[i]), 3)) for i in lexical_rank[:5]]})
        fused = np.zeros(len(self.chunks))
        for rank, i in enumerate(lexical_rank):
            if lexical[i] > 0:
                fused[i] += 1/(60 + rank + 1)
        semantic = np.zeros(len(self.chunks))
        if hybrid:
            emit('step_start', '在线语义召回条款', {'model': self.provider.embedding_model})
            matrix, cached = self.provider.vectors([c['text'] for c in self.chunks])
            q, _ = self.provider.vectors([query])
            semantic = matrix @ q[0]
            semantic_rank = np.argsort(-semantic)
            for rank, i in enumerate(semantic_rank):
                fused[i] += 1/(60 + rank + 1)
            emit('step', '条款向量召回完成', {'cache_hit': cached,
                 'candidates': [dict(self.chunks[i], similarity=round(float(semantic[i]), 4)) for i in semantic_rank[:5]]})
        chosen = [i for i in np.argsort(-fused)[:5] if fused[i] > 0]
        hits = [dict(self.chunks[i], bm25=round(float(lexical[i]), 3), similarity=round(float(semantic[i]), 4), rrf=round(float(fused[i]), 6)) for i in chosen]
        emit('step', '融合候选并保留出处', {'hits': hits, 'method': 'RRF' if hybrid else 'BM25', 'notice': '召回相关不等于业务适用；未注明的生效日期保留未知。'})
        return hits

    def check(self, packet, hits):
        rule = next((h for h in hits if '包裹清单完整' in h['text'] and '可靠签收记录' in h['text']), None)
        if rule is None:
            return {'title': '缺少适用条款', 'summary': '本次候选没有包含整单送齐的完整判定条款，不能给出确定结论。', 'checks': [], 'hits': hits}
        scope = next((c for c in self.chunks if c['doc_id'] == rule['doc_id'] and c['text'].startswith('适用范围')), None)
        channel = packet.get('sales_channel', '')
        applies = bool(scope and channel and channel in scope['text'])
        if not applies:
            return {'title': '规范适用范围待确认', 'summary': '当前渠道未能与命中文档的适用范围对应，不能直接应用条款。',
                    'checks': [{'label': '渠道适用范围', 'value': None, 'detail': channel or '渠道信息缺失'}], 'hits': hits}
        complete = packet['manifest_complete'].lower() in ('true', '1')
        parcels = packet['parcels']
        checks = [{'label': '渠道在规范适用范围内', 'value': True, 'detail': channel + ' · ' + scope['text']},
                  {'label': '包裹清单完整', 'value': True if complete else None, 'detail': '依据本体 manifestComplete 字段'}]
        for p in parcels:
            events = p['latest_events']
            value = all(e['status'] == '已签收' for e in events) if events else None
            checks.append({'label': '、'.join(i['name'] for i in p['items']) or p['number'], 'value': value,
                           'detail': p['number'] + ' · ' + (' / '.join(e['status']+' '+e['time'] for e in events) or '没有物流事件')})
        values = [c['value'] for c in checks]
        satisfied = bool(parcels) and all(v is True for v in values)
        title = '按快照记录满足整单送齐条件' if satisfied else '尚未满足整单送齐条件' if False in values else '资料不足，暂不能确认整单送齐'
        return {'title': title, 'summary': '逐项对照包裹清单与最新签收记录；签收记录不等于客户本人已收到。',
                'checks': checks, 'hits': hits, 'applied_rule': rule, 'scope_rule': scope, 'sources': packet['sources'], 'packet': packet,
                'next_actions': ['核实尚无可靠签收证据的包裹与回执。'] if not satisfied else ['如客户仍表示未收到，继续核对代收回执与客户陈述。'],
                'limitations': ['依据 2026-09-21 10:00 业务快照；之后状态未知。', '规范未注明生效日期；这里只核对该课程资料包中的口径。', '不自动退款或创建工单。']}
