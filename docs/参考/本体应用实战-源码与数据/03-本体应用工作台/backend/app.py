"""单用户教学 MVP：内存任务、SSE 事件、真实查询工具。"""
import asyncio
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Literal
from urllib.parse import unquote

os.environ.setdefault('HF_HUB_OFFLINE', '1')
os.environ.setdefault('TRANSFORMERS_OFFLINE', '1')
os.environ.setdefault('SEMANTICA_DISABLE_PROGRESS', '1')
os.environ.setdefault('LANGSMITH_TRACING', 'false')

from fastapi import FastAPI, HTTPException, Request as HttpRequest
from fastapi.responses import FileResponse, StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, Field, SecretStr

from tools.provider import Provider
from tools.ontology import OrderOntology
from tools.retrieval import Retrieval
from tools.documents import Documents
from .agent import Agent

ROOT = Path(__file__).resolve().parents[1]
provider = Provider(ROOT / '.cache/vectors')
ACTIVE_DIR = ROOT / '.cache/ontology'
DEFAULT_OWL = ROOT / 'data/业务本体.owl'


def load_ontology():
    active = ACTIVE_DIR / 'active.owl'
    path = active if active.exists() else DEFAULT_OWL
    data = OrderOntology(path)
    metadata = {'filename': DEFAULT_OWL.name, 'origin': '第一晚业务建模文件'}
    if active.exists():
        info = ACTIVE_DIR / 'active.json'
        metadata = json.loads(info.read_text()) if info.exists() else {'filename': active.name, 'origin': '导入的 OWL 文件'}
    return Retrieval(data, provider), metadata


retrieval, dataset_info = load_ontology()
documents = Documents(ROOT / 'data/documents', provider)
app = FastAPI(title='FF - 本体应用工作台')
runs = {}
dataset_lock = threading.Lock()


class Request(BaseModel):
    mode: Literal['retrieval', 'agent', 'knowledge'] = 'retrieval'
    strategy: Literal['structured', 'graph', 'semantic'] = 'structured'
    order_number: str = '20260919001042'
    clue: str = '咖啡机主机已收到，奶泡壶还没到'
    hops: int = Field(4, ge=1, le=5)
    scope: Literal['all', 'delivery'] | None = None
    task: str = '核查配送情况，并列出信息缺口'
    customer: bool = False
    previous_run_id: str | None = None


class Run:
    def __init__(self, request):
        self.id = uuid.uuid4().hex[:12]
        self.request = request
        self.events = []
        self.status = 'running'
        self.started = time.monotonic()
        self.result = None
        self.agent = None
        self.candidates = []
        self.last_trace = None
        self.retrieval = retrieval
        self.resolution = 'vector'
        self.agent_state = None
        self.previous_state = None
        self.waiting_for = None
        self.pending_review = None

    def emit(self, kind, title, data=None):
        if data and data.get('trace'):
            if self.request.mode == 'retrieval' and self.request.strategy == 'semantic':
                data['trace']['resolution'] = self.resolution
            self.last_trace = data['trace']
        self.events.append({'id': len(self.events)+1, 'type': kind, 'title': title,
                            'seconds': round(time.monotonic()-self.started, 3), 'data': data or {}})

    def complete(self, result):
        self.result = result
        self.emit('result', '本次操作完成', result)
        self.status = 'completed'

    def run_agent(self, resume=None):
        if self.agent is None:
            self.agent = Agent(self.retrieval, documents, provider, self.emit, customer=self.request.customer)
        initial = Command(resume=resume) if resume else self.agent.initial(self.request.task, self.request.clue, self.previous_state)
        state = self.agent.graph.invoke(initial, {'configurable': {'thread_id': self.id}, 'recursion_limit': 32})
        if state.get('__interrupt__'):
            pause = state['__interrupt__'][0].value
            self.waiting_for = pause.get('kind', 'order')
            if self.waiting_for == 'review':
                self.pending_review = pause
                self.emit('needs_review', '等待人工审核', pause)
            else:
                self.candidates = state['candidates']
                self.emit('needs_input', '请选择要核查的订单', {'candidates': self.candidates})
            self.status = 'waiting'
        else:
            self.agent_state = state
            packet = state.get('packet') or {}
            result = dict(state['result'], packet=packet, sources=packet.get('sources', []), tool_calls=state['calls'])
            if self.request.customer:
                result.update(logistics=state.get('logistics'), policy=state.get('policy'),
                              hits=(state.get('policy') or {}).get('hits', []), model=provider.chat_model)
            else:
                result['graph'] = self.retrieval.graph(packet['order_number'])
            self.complete(result)

    def execute(self, resume=None):
        self.status = 'running'
        try:
            req = self.request
            retrieval = self.retrieval
            if req.mode == 'agent':
                self.run_agent(resume)
            elif req.mode == 'knowledge':
                self.emit('step_start', '查询订单事实', {'order_number': req.order_number})
                packet = retrieval.packet(req.order_number)
                self.emit('step', '取得当前订单关联记录', {'packet': packet, 'graph': retrieval.graph(req.order_number)})
                query = '整单送齐的条件 包裹清单完整 可靠签收记录 物流记录缺失'
                hits = documents.search(query, self.emit)
                result = documents.check(packet, hits)
                self.emit('step', '逐项核对事实与适用条款', {'checks': result['checks'], 'applied_rule': result.get('applied_rule')})
                result['graph'] = retrieval.graph(req.order_number)
                self.complete(result)
            elif req.strategy == 'structured':
                self.complete(retrieval.structured(req.order_number, self.emit))
            elif req.strategy == 'graph':
                self.complete(retrieval.traverse(req.order_number, req.hops, self.emit, scope=req.scope or 'all'))
            else:
                self.run_semantic(resume)
        except Exception as error:
            data = {'message': str(error)}
            if self.last_trace:
                data['trace'] = dict(self.last_trace, state='error')
            self.emit('error', '本次操作未完成', data)
            self.status = 'failed'

    def run_semantic(self, resume=None):
        req, retrieval = self.request, self.retrieval
        if resume is None:
            identifiers = list(dict.fromkeys(re.findall(r'(?<!\d)\d{14}(?!\d)', req.clue)))
            self.resolution = 'exact' if identifiers else 'vector'
            self.emit('step_start', '解析输入中的完整订单编号', {'trace': retrieval.trace('semantic', 'resolve', state='running')})
            if identifiers:
                if len(identifiers) != 1:
                    raise ValueError('本次输入含多个完整订单号，请每次查询一笔订单。')
                number = identifiers[0]
                self.candidates = retrieval.lexical_candidates(number)  # 不存在则报错，不退回相似订单。
                self.candidates[0]['entity_id'] = retrieval.packet(number)['entity_id']
                graph = retrieval.graph(ids=[self.candidates[0]['entity_id']])
                self.emit('step', '完整编号精确匹配，跳过向量召回', {'graph': graph,
                    'trace': retrieval.trace('semantic', 'resolve', graph, order_number=number,
                    active_node_ids=[self.candidates[0]['entity_id']], visited_node_ids=[self.candidates[0]['entity_id']])})
            else:
                if not req.clue.strip():
                    raise ValueError('请填写订单号或描述线索。')
                self.emit('step', '输入没有完整编号，进入向量召回', {'trace': retrieval.trace('semantic', 'resolve')})
                self.candidates = retrieval.semantic_candidates(req.clue, self.emit)
                graph = retrieval.graph(ids=[c['entity_id'] for c in self.candidates])
                self.emit('needs_input', '请选择候选订单后扩展', {'candidates': self.candidates, 'graph': graph,
                    'trace': retrieval.trace('semantic', 'map', graph, state='waiting', candidates=self.candidates,
                    visited_node_ids=[c['entity_id'] for c in self.candidates], active_node_ids=[], visited_edge_ids=[])})
                self.status = 'waiting'
                self.waiting_for = 'order'
                return
        else:
            if resume not in [c['order_number'] for c in self.candidates]:
                raise ValueError('请选择当前候选中的订单。')
            number = resume
            seed = retrieval.packet(number)['entity_id']
            graph = retrieval.graph(ids=[seed])
            self.emit('step', '用户选择候选作为图扩展起点', {'graph': graph, 'order_number': number,
                'trace': retrieval.trace('semantic', 'map', graph, selected_seed=seed, candidates=self.candidates,
                active_node_ids=[seed], visited_node_ids=[seed], visited_edge_ids=[])})
        result = retrieval.traverse(number, req.hops, self.emit, strategy='semantic', scope=req.scope or 'delivery')
        label = '完整订单号精确定位' if self.resolution == 'exact' else '向量召回后由用户选择'
        result.update(title=label+'与图扩展', summary=f'{label}订单 {number}。'+result['summary'],
                      candidates=self.candidates, resolution=self.resolution)
        self.complete(result)


@app.get('/api/health')
def health():
    return {'status': 'ok', 'model_connected': provider.enabled}


@app.get('/api/bootstrap')
def bootstrap():
    current = retrieval
    orders = [{'number': n, 'label': current.data.label(s)} for n,s in sorted(current.data.order_by_number.items())]
    preferred = [n for n in ('20260919001042', '20260912030090') if n in current.data.packets]
    examples = (preferred + [o['number'] for o in orders if o['number'] not in preferred])[:2]
    packet = current.packet(examples[0])
    clues = ['查询 '+current.data.label(current.data.order_by_number[examples[0]])+' 的配送记录']
    if packet['customers']:
        clues.append('客户 '+'、'.join(packet['customers'])+' 的订单')
    return {'stats': current.data.summary(), 'model_connected': provider.enabled, 'chat_model': provider.chat_model,
            'embedding_model': provider.embedding_model, 'snapshot': current.data.snapshot, 'documents': documents.documents,
            'dataset': dict(dataset_info, title='客户订单业务本体' if current.data.title=='澄川生活客户订单业务本体' else current.data.title,
                            sha256=current.data.sha256, model=current.data.model()),
            'default_order': examples[0], 'example_orders': examples, 'example_clues': clues,
            'chunks': len(documents.chunks), 'orders': orders}


class ModelSettings(BaseModel):
    base_url: str
    chat_model: str
    embedding_model: str
    api_key: SecretStr | None = None
    clear_api_key: bool = False


@app.get('/api/settings/models')
def model_settings():
    return provider.settings()


@app.post('/api/settings/models')
def save_model_settings(request: ModelSettings):
    with dataset_lock:
        if any(run.status in ('running', 'waiting') for run in runs.values()):
            raise HTTPException(409, '请完成当前任务后再修改模型设置。')
        try:
            return provider.configure(request.base_url, request.chat_model, request.embedding_model,
                                      request.api_key.get_secret_value() if request.api_key else None, request.clear_api_key)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error


@app.post('/api/settings/models/test')
def test_model_settings():
    if not provider.enabled:
        raise HTTPException(422, '请先保存模型 API Key。')
    with dataset_lock:
        if any(run.status in ('running', 'waiting') for run in runs.values()):
            raise HTTPException(409, '请完成当前任务后再验证模型接口。')
        return provider.check_connection()


def replace_ontology(raw, filename):
    global retrieval, dataset_info
    with dataset_lock:
        if any(run.status in ('running', 'waiting') for run in runs.values()):
            raise HTTPException(409, '当前仍有执行或待确认的任务，请完成后再导入本体。')
        try:
            parsed = OrderOntology(filename, raw=raw)
            replacement = Retrieval(parsed, provider)
        except Exception as error:
            message = str(error) if isinstance(error, ValueError) else '无法解析为 RDF/XML 本体，请检查文件内容与保存格式。'
            raise HTTPException(422, message) from error
        metadata = {'filename': filename, 'origin': '导入的 OWL 文件'}
        ACTIVE_DIR.mkdir(parents=True, exist_ok=True)
        staging = ACTIVE_DIR / 'incoming.owl'
        staging.write_bytes(raw)
        staging.replace(ACTIVE_DIR / 'active.owl')
        meta = ACTIVE_DIR / 'incoming.json'
        meta.write_text(json.dumps(metadata, ensure_ascii=False), encoding='utf-8')
        meta.replace(ACTIVE_DIR / 'active.json')
        parsed.path = ACTIVE_DIR / 'active.owl'
        retrieval, dataset_info = replacement, metadata
        runs.clear()
        return bootstrap()


@app.post('/api/ontology/import')
async def import_ontology(request: HttpRequest, filename: str = '业务本体.owl'):
    filename = Path(unquote(filename).replace('\\', '/')).name
    if not filename.lower().endswith('.owl'):
        raise HTTPException(422, '请选择 .owl 文件，内容应为 RDF/XML。')
    raw = await request.body()
    if not raw or len(raw) > 32 * 1024 * 1024:
        raise HTTPException(422, '请选择非空且不超过 32 MB 的 OWL 文件。')
    return await asyncio.to_thread(replace_ontology, raw, filename)


@app.get('/api/graph')
def graph(order_number: str | None = None):
    try:
        return retrieval.graph(order_number)
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.get('/api/entity')
def entity(id: str):
    if id not in retrieval.data.entities:
        raise HTTPException(404, '未找到实体')
    return retrieval.details(id)


@app.get('/api/documents/{document_id}')
def document(document_id: int):
    if document_id < 0 or document_id >= len(documents.files):
        raise HTTPException(404, '未找到文档')
    return FileResponse(documents.files[document_id], media_type='application/pdf')


@app.post('/api/runs')
def start(request: Request):
    with dataset_lock:
        run = Run(request)
        if request.previous_run_id:
            previous = runs.get(request.previous_run_id)
            if (request.mode != 'agent' or not request.customer or not previous or
                previous.status != 'completed' or not previous.request.customer or not previous.agent_state):
                raise HTTPException(409, '上轮处理记录已失效，请再次点击处理以重新查询。')
            if previous.retrieval is not retrieval:
                raise HTTPException(409, '业务本体已改变，请再次点击处理以重新查询。')
            run.previous_state = previous.agent_state
        runs[run.id] = run
    threading.Thread(target=run.execute, daemon=True).start()
    return {'id': run.id}


@app.get('/api/runs/{run_id}')
def result(run_id: str):
    if run_id not in runs:
        raise HTTPException(404, '任务不存在')
    run = runs[run_id]
    return {'id': run.id, 'status': run.status, 'events': run.events, 'result': run.result,
            'waiting_for': run.waiting_for, 'pending_review': run.pending_review}


@app.get('/api/runs/{run_id}/events')
async def events(run_id: str):
    if run_id not in runs:
        raise HTTPException(404, '任务不存在')
    run = runs[run_id]

    async def stream():
        cursor = 0
        while True:
            while cursor < len(run.events):
                event = run.events[cursor]
                yield 'data: ' + json.dumps(event, ensure_ascii=False) + '\n\n'
                cursor += 1
            if run.status in ('completed', 'failed', 'cancelled'):
                break
            await asyncio.sleep(0.08)
    return StreamingResponse(stream(), media_type='text/event-stream', headers={'Cache-Control': 'no-cache'})


class Selection(BaseModel):
    order_number: str


@app.post('/api/runs/{run_id}/confirm')
def confirm(run_id: str, choice: Selection):
    run = runs.get(run_id)
    if not run or run.status != 'waiting' or run.waiting_for == 'review':
        raise HTTPException(400, '当前没有等待确认的任务')
    if choice.order_number not in [c['order_number'] for c in run.candidates]:
        raise HTTPException(400, '请选择当前候选中的订单')
    run.status = 'running'
    run.waiting_for = None
    threading.Thread(target=run.execute, args=(choice.order_number,), daemon=True).start()
    return {'id': run.id}


class ReviewDecision(BaseModel):
    review_id: str = Field(min_length=1, max_length=64)
    action: Literal['continue', 'revise', 'stop']
    note: str = Field(default='', max_length=1000)


@app.post('/api/runs/{run_id}/review')
def review(run_id: str, decision: ReviewDecision):
    with dataset_lock:
        run = runs.get(run_id)
        if not run or run.status != 'waiting' or run.waiting_for != 'review' or not run.pending_review:
            raise HTTPException(409, '当前没有等待审核的任务，或此审核已经处理。')
        if decision.review_id != run.pending_review['review_id']:
            raise HTTPException(409, '审核节点已变化，请刷新任务状态后再操作。')
        note = decision.note.strip()
        if decision.action == 'revise' and not note:
            raise HTTPException(422, '请填写补充处理意见。')
        payload = decision.model_dump() | {'note': note}
        run.waiting_for = None
        run.pending_review = None
        if decision.action == 'stop':
            run.emit('review_resolved', '人工终止本次处理', payload)
            run.emit('cancelled', '本次处理已终止', {'message': '人工已终止本次处理，未生成或发送回复。'})
            run.status = 'cancelled'
        else:
            run.status = 'running'
            threading.Thread(target=run.execute, args=(payload,), daemon=True).start()
        return {'id': run.id, 'status': run.status}


@app.post('/api/runs/{run_id}/cancel')
def cancel(run_id: str):
    run = runs.get(run_id)
    if not run or run.status != 'waiting':
        raise HTTPException(400, '当前没有等待选择的任务')
    run.status = 'cancelled'
    return {'id': run.id, 'status': run.status}
