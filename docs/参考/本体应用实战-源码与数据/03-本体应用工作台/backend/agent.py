"""最小 LangGraph 工具循环：定位、查证、需要时中断等待确认。"""
import json
import hashlib
import re
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import StateGraph, END
from langgraph.types import interrupt


class State(TypedDict, total=False):
    messages: list
    rounds: int
    candidates: list
    confirmed_order: str
    packet: dict
    result: dict
    need_confirmation: bool
    calls: int
    logistics: dict
    policy: dict
    retry: bool
    request_text: str
    review_checked: str
    review_decision: dict


def definition(name, description, argument, arg_description):
    return {'type': 'function', 'function': {'name': name, 'description': description,
            'parameters': {'type': 'object', 'properties': {argument: {'type': 'string', 'description': arg_description}},
                           'required': [argument], 'additionalProperties': False}}}


class Agent:
    def __init__(self, retrieval, documents, provider, emit, customer=False):
        self.retrieval, self.documents, self.provider, self.emit = retrieval, documents, provider, emit
        self.customer = customer
        self.tools = [
            definition('find_orders', '根据订单号或商品、客户线索查找订单；多个候选由用户选择。', 'clue', '原始订单号或检索线索'),
            definition('get_business_context', '通过真实 Semantica SDK 取得已确认订单的商品、包裹、物流、客户陈述与来源；核查时必须调用。', 'order_number', '已确认的完整订单号'),
            definition('expand_order_graph', '需要解释关联时，沿当前订单关系扩展，得到对象与路径。', 'order_number', '已确认的完整订单号'),
        ]
        if customer:
            self.tools += [
                definition('get_logistics_records', '查询已确认订单的包裹、运单、物流事件与签收回执。执行 SPARQL；数据是当前本体快照，不是快递公司实时接口。', 'order_number', '已确认的完整订单号'),
                definition('check_delivery_policy', '检索真实 PDF 规范，核对渠道、包裹清单和签收条件，返回条款原文、页码及适用性。', 'query', '业务问题及所需规范关键词'),
            ]
        graph = StateGraph(State)
        graph.add_node('agent', self.decide)
        graph.add_node('tools', self.execute)
        graph.add_node('confirm', self.confirm)
        graph.add_node('review', self.review)
        graph.set_entry_point('review' if customer else 'agent')
        graph.add_conditional_edges('agent', lambda s: 'agent' if s.get('retry') else 'tools' if s['messages'][-1].get('tool_calls') else END)
        graph.add_conditional_edges('tools', lambda s: 'confirm' if s.get('need_confirmation') else 'review' if customer else 'agent')
        graph.add_edge('confirm', 'review' if customer else 'agent')
        graph.add_edge('review', 'agent')
        self.graph = graph.compile(checkpointer=InMemorySaver())

    def initial(self, task, clue, previous=None):
        context = f"当前本体：{self.retrieval.data.title}。业务快照：{self.retrieval.data.snapshot or '文件未提供，不能推定为实时数据'}。\n"
        if self.customer:
            if previous:
                return {**previous, 'messages': previous['messages']+[{'role': 'user', 'content': task}],
                        'rounds': 0, 'calls': 0, 'retry': False, 'need_confirmation': False, 'result': {},
                        'request_text': task, 'review_checked': '', 'review_decision': {}}
            return {'messages': [{'role': 'system', 'content': context+'''你是电商客服的业务助手，为人工客服查证并拟写给顾客的回复，回复尚未发送，由客服审阅后复制或发送。
用自然、简洁的中文写给顾客，工具调用和技术过程只供客服查看，不放进回复。
先根据顾客输入调用 find_orders 定位订单，不得猜测订单号。多个候选会由人工客服确认；确认后必须尊重选择。
处理配送问题时依次取得：get_business_context 本体上下文、get_logistics_records 物流记录、check_delivery_policy 规范核对。工具可同轮调用，但必须先确认订单和取得上下文。
条款查询应包含：整单送齐 包裹清单完整 可靠签收记录 物流记录缺失。根据实际工具结果判断适用范围。
后续追问可以复用本会话已经查证的事实，订单改变必须重新查询。只看当前快照，之后状态未知；不得给出无依据的送达时间。
签收或物业代收不等于顾客本人收到；客户陈述不是物流事实。不得把快照查询说成已联系快递公司。
没有退款、催单、创建工单或联系人工的执行工具，不得声称已经执行、提交或转接；可解释下一步需由人工实际办理。
不要承诺持续跟踪、主动通知或已经安排后续服务。出现人工审核意见时，按其处理方向拟写回复；人工意见不替代原始记录，也不代表外部操作已执行。
只问候或缺少有效订单时可以询问补充信息，不得编造核查结论。最多 8 轮。
最终只输出 JSON：{"title":"简短结论","reply":"给顾客的完整自然语言回复，可换行","summary":"事实摘要","next_actions":["有依据的下一步"],"limitations":["缺口"],"needs_details":false}。
缺少订单信息时 needs_details=true，reply 中请顾客补充；其余情况 false。客服回复必须说明快照日期和之后状态未知。'''},
                {'role': 'user', 'content': task}], 'rounds': 0, 'calls': 0, 'retry': False,
                'request_text': task, 'review_checked': '', 'review_decision': {}}
        return {'messages': [{'role': 'system', 'content': context+'''你是客户订单核查助手，执行任务而不是聊天。
先调用 find_orders 定位订单。必须尊重用户确认的订单，随后调用 get_business_context 查真实资料。
按需要选择工具，不要求机械遍历所有工具。没有查到的内容不得补猜。最多六次模型轮次。
根据当前文件的业务快照判断，保留“之后状态未知”。物业代收不等于客户本人收货，客户陈述不等于物流事实。
工具是只读的，不得声称退款、创建工单或实际更改任何数据。
有业务证据后，最终只输出 JSON：{"title":"核查结论标题","summary":"简要核查结果","next_actions":["后续核查建议"],"limitations":["明确缺口"]}。'''} ,
                {'role': 'user', 'content': f'任务：{task}\n订单线索：{clue}'}], 'rounds': 0, 'calls': 0}

    def decide(self, state):
        limit = 8 if self.customer else 6
        if state.get('rounds', 0) >= limit:
            raise ValueError(f'本次工具循环达到 {limit} 轮，已停止。请缩小任务范围。')
        self.emit('step_start', 'Agent 选择下一步', {'model': self.provider.chat_model, 'round': state.get('rounds', 0)+1})
        raw = self.provider.chat(state['messages'], self.tools)
        message = {'role': 'assistant', 'content': raw.get('content') or ''}
        if raw.get('tool_calls'):
            message['tool_calls'] = raw['tool_calls']
            self.emit('step', '模型选择工具', {'tools': [c['function']['name'] for c in raw['tool_calls']], 'round': state.get('rounds', 0)+1})
            return {'messages': state['messages']+[message], 'rounds': state.get('rounds', 0)+1, 'retry': False}
        if not self.customer and not state.get('packet'):
            raise ValueError('Agent 没有取得业务事实，不能把模型文本作为完成结果。')
        text = message['content'].strip()
        if text.startswith('```'):
            text = text.removeprefix('```json').removeprefix('```').removesuffix('```').strip()
        result = json.loads(text)
        if self.customer:
            if not isinstance(result.get('reply'), str) or not result['reply'].strip():
                raise ValueError('模型未返回有效客服答复。')
            missing = [name for name, key in [('get_business_context', 'packet'), ('get_logistics_records', 'logistics'), ('check_delivery_policy', 'policy')] if not state.get(key)]
            if missing and not (result.get('needs_details') is True and not state.get('packet')):
                return {'messages': state['messages']+[{'role': 'user', 'content': '尚未取得完整证据，请先调用 '+', '.join(missing)+'。如果还没有订单线索，请询问顾客并设置 needs_details=true。'}],
                        'rounds': state.get('rounds', 0)+1, 'retry': True}
        self.emit('step', '根据已取得的事实形成结论', {'summary': result.get('summary'), 'tool_calls': state.get('calls', 0)})
        return {'messages': state['messages']+[message], 'rounds': state.get('rounds', 0)+1, 'result': result, 'retry': False}

    def execute(self, state):
        messages = list(state['messages'])
        update = {'calls': state.get('calls', 0), 'need_confirmation': False}
        for call in messages[-1]['tool_calls']:
            name = call['function']['name']
            arguments = json.loads(call['function']['arguments'])
            self.emit('step_start', '执行工具 · '+name, {'tool': name, 'call_id': call['id'], 'arguments': arguments})
            if name == 'find_orders':
                candidates = self.retrieval.lexical_candidates(arguments['clue'])
                if not candidates:
                    candidates = self.retrieval.semantic_candidates(arguments['clue'], self.emit)
                output = {'candidates': candidates}
                if not candidates and not self.customer:
                    raise ValueError('没有找到订单，请使用完整编号或更明确的商品线索。')
                update.update(candidates=candidates, need_confirmation=len(candidates)>1)
                if self.customer:
                    update.update(confirmed_order='', packet={}, logistics={}, policy={}, review_checked='')
                if len(candidates) == 1:
                    update['confirmed_order'] = candidates[0]['order_number']
                elif len(candidates)>1:
                    output['notice'] = '需要用户确认，系统将暂停。'
            else:
                number = arguments.get('order_number', '')
                confirmed = update.get('confirmed_order', state.get('confirmed_order'))
                if name == 'check_delivery_policy':
                    number = confirmed
                if not confirmed or number != confirmed:
                    output = {'error': '先定位并确认订单，只允许查询当前已确认的对象。'}
                elif name == 'get_business_context':
                    output = self.retrieval.sdk_context(number)
                    update['packet'] = output['packet']
                    self.emit('step', 'Semantica 返回关联上下文', output)
                    output = {k: v for k,v in output.items() if k != 'graph'}
                    output['packet'] = {k: v for k,v in output['packet'].items() if k != 'node_ids'}
                elif name == 'expand_order_graph':
                    result = self.retrieval.traverse(number, 4, self.emit)
                    output = {'nodes': len(result['graph']['nodes']), 'relations': len(result['graph']['edges']), 'layers': result['layers']}
                elif self.customer and name == 'get_logistics_records':
                    records = self.retrieval.structured(number, lambda *args: None)
                    packet = self.retrieval.packet(number)
                    output = {'order_number': number, 'source': '本体业务快照（未接入快递公司实时 API）',
                              'snapshot': packet['snapshot'], 'query': records['query'], 'rows': records['rows'],
                              'parcels': packet['parcels'], 'sources': packet['sources']}
                    update['logistics'] = output
                elif self.customer and name == 'check_delivery_policy':
                    packet = update.get('packet', state.get('packet'))
                    if not packet:
                        output = {'error': '请先调用 get_business_context 获取已确认订单的业务事实。'}
                    else:
                        hits = self.documents.search(arguments['query'], self.emit)
                        output = {k: v for k, v in self.documents.check(packet, hits).items() if k != 'packet'}
                        output['snapshot'] = packet['snapshot']
                        output['limitations'] = ['当前本体快照之后的物流状态未知。', '规范未注明生效日期，适用性以返回的核对结果为准。', '没有执行退款或创建工单。']
                        update['policy'] = output
                else:
                    output = {'error': '未知工具'}
            self.emit('step', '工具返回 · '+name, {'tool': name, 'call_id': call['id'], 'output': output})
            messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps(output, ensure_ascii=False)})
            update['calls'] += 1
        return dict(update, messages=messages)

    def confirm(self, state):
        number = interrupt({'kind': 'order', 'candidates': state['candidates']})
        if number not in [c['order_number'] for c in state['candidates']]:
            raise ValueError('请选择本次候选中的订单。')
        self.emit('step', '客服确认业务对象' if self.customer else '用户确认业务对象', {'order_number': number})
        return {'confirmed_order': number, 'need_confirmation': False,
                'messages': state['messages']+[{'role': 'user', 'content': '已确认订单 '+number+'。请只核查这笔订单。'}]}

    def review(self, state):
        """根据真实配送证据设置审核点；普通在途和未送齐本身不要求人工介入。"""
        if not all(state.get(key) for key in ('packet', 'logistics', 'policy')):
            return {}
        packet, logistics, policy = state['packet'], state['logistics'], state['policy']
        task = state.get('request_text', '')
        identifiers = re.findall(r'(?<!\d)\d{14}(?!\d)', task)
        if identifiers and set(identifiers) != {packet['order_number']}:
            return {}  # 后续请求更换订单时，先由工具定位，不能审核上一笔订单的证据。
        parcels = logistics.get('parcels', [])
        aliases = {p['number']: [alias for item in p.get('items', [])
                   for alias in (item['name'], item['name'].removesuffix('主机')) if alias] for p in parcels}
        clauses = re.split(r'[，,。；;！!？?\n]', task)
        negative = re.compile(r'没(?:有)?收到|未收到|没(?:有)?拿到|未拿到|还没到|未到货|未送达')
        disputed = []
        for parcel in parcels:
            if not any(e.get('status') == '已签收' for e in parcel.get('latest_events', [])):
                continue
            for clause in clauses:
                if not negative.search(clause):
                    continue
                mentioned = {number for number, names in aliases.items() if any(name in clause for name in names)}
                if parcel['number'] in mentioned or not mentioned:
                    disputed.append(parcel)
                    break
        missing = [p for p in parcels if not p.get('latest_events')]
        reasons = []
        if disputed:
            reasons.append({'code': 'receipt_disputed', 'title': '签收记录与用户收货陈述需要核对',
                            'detail': '用户表示未收到的商品存在签收记录；代收记录不能证明用户本人已经收到。'})
        if missing:
            reasons.append({'code': 'logistics_missing', 'title': '部分包裹缺少物流记录',
                            'detail': '不能根据缺失记录直接判断在途、丢失或已签收，需要人工确定补充核查方向。'})
        identity = json.dumps([task, packet['order_number'], logistics, policy.get('checks')], ensure_ascii=False, sort_keys=True)
        review_id = hashlib.sha256(identity.encode()).hexdigest()[:16]
        if state.get('review_checked') == review_id:
            return {}
        if not reasons:
            self.emit('review_check', '本轮无需人工介入', {'review_id': review_id, 'status': 'not_required',
                      'summary': '未发现用户否认收货但有签收记录，或包裹物流记录缺失的情况。'})
            return {'review_checked': review_id}
        previous = state.get('review_decision') or {}
        if previous.get('review_id') == review_id:
            return {'review_checked': review_id}
        evidence = []
        for parcel in {p['number']: p for p in disputed+missing}.values():
            receipt = (parcel.get('receipts') or [{}])[0]
            evidence.append({'product': '、'.join(i['name'] for i in parcel.get('items', [])),
                             'parcel': parcel['number'], 'waybill': parcel.get('waybill'),
                             'status': ' / '.join(e['status'] for e in parcel.get('latest_events', [])) or '未记录',
                             'time': ' / '.join(e['time'] for e in parcel.get('latest_events', [])),
                             'receipt': ' · '.join(str(receipt[k]) for k in ('签收方式', '签收人原文') if receipt.get(k))})
        recommendation = ('保留用户未收到的陈述，说明签收记录与本人收货的区别，建议核对代收人及签收回执。'
                          if disputed else '明确告知当前证据缺口，建议由服务人员补充物流记录后再判断配送状态。')
        payload = {'kind': 'review', 'review_id': review_id, 'order_number': packet['order_number'],
                   'title': '这一步需要你的判断', 'request': task, 'snapshot': logistics.get('snapshot'),
                   'reasons': reasons, 'evidence': evidence, 'rule': policy.get('applied_rule'),
                   'recommendation': recommendation, 'sources': packet.get('sources', [])}
        decision = interrupt(payload)
        if not isinstance(decision, dict) or decision.get('review_id') != review_id or decision.get('action') not in ('continue', 'revise'):
            raise ValueError('审核决定与当前等待节点不匹配。')
        note = str(decision.get('note', '')).strip()
        if decision['action'] == 'revise' and not note:
            raise ValueError('请填写补充处理意见。')
        resolved = {'review_id': review_id, 'action': decision['action'], 'note': note,
                    'recommendation': recommendation, 'order_number': packet['order_number']}
        self.emit('review_resolved', '人工已审核，继续处理', resolved)
        instruction = recommendation if decision['action'] == 'continue' else note
        return {'review_checked': review_id, 'review_decision': resolved,
                'messages': state['messages']+[{'role': 'user', 'content':
                    '人工审核已完成。处理意见：'+instruction+(' 补充说明：'+note if note and decision['action']=='continue' else '')+
                    '。请根据已有证据和审核意见继续生成回复。保留快照边界；不要把审核意见当作新的物流事实，不要声称外部核查或其他操作已经执行。'}]}
