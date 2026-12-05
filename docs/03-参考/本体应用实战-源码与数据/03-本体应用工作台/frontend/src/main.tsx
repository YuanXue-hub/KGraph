import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import cytoscape, { type Core } from 'cytoscape';
import { ReactFlow, Background, MarkerType, Position } from '@xyflow/react';
import { Network, GitBranch, Search, FileText, Layers, Play, ArrowUpRight, CheckCircle2,
  AlertCircle, ChevronRight, X, Loader2, Maximize2, MousePointer2, Braces, Workflow, BookOpen, Sparkles, Link2, ExternalLink, ArrowRight, Check, Upload, Settings2 } from 'lucide-react';
import { getDocument, GlobalWorkerOptions } from 'pdfjs-dist';
import pdfWorker from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import '@xyflow/react/dist/style.css';
import './style.css';
import './reference.css';
import './retrieval-path.css';
import './retrieval-layout.css';
import {ThemeSelect} from './ThemeSelect';
import {RetrievalPath,type RetrievalTrace} from './RetrievalPath';
import {BusinessGraph,EntityPanel} from './BusinessGraph';
import {OntologyDataset} from './OntologyDataset';
import {ModelSettings} from './ModelSettings';
import {CustomerService} from './CustomerService';

GlobalWorkerOptions.workerSrc = pdfWorker;
type GraphData = { nodes: {id:string;label:string;display?:string;kind:string;type:string}[]; edges:{id:string;source:string;target:string;type:string}[] };
type Event = {id:number;type:string;title:string;seconds:number;data:any};
type Mode = 'retrieval'|'agent'|'knowledge';
const colors:Record<string,string> = {Order:'#6557ce',Customer:'#d59d47',Product:'#438b75',OrderLine:'#769b92',Parcel:'#4298b5',
  Waybill:'#7c91ba',LogisticsEvent:'#a0aec5',PackingAllocation:'#b89ebd',DeliveryReceipt:'#db9e80',Receipt:'#db9e80',Ticket:'#bf8ba4',ServiceTicket:'#bf8ba4',Warehouse:'#c3af6d'};
const modeInfo = {
  retrieval: {name:'本体检索实验室',label:'01 · RETRIEVAL',subtitle:'从一笔订单，探索数据背后的业务关系。'},
  agent: {name:'企业 AI 服务台',label:'02 · AGENT',subtitle:'交给 Agent 一个核查任务，观察它调用工具、确认对象与取得依据。'},
  knowledge: {name:'本体与规范协同',label:'03 · KNOWLEDGE',subtitle:'将订单事实与履约条款对照，每一个判断都可以回到原始依据。'},
};
const strategies = [{id:'structured',name:'结构化查询',sub:'SPARQL · 精确条件',icon:Braces},
  {id:'graph',name:'关系遍历',sub:'BFS · 关联路径',icon:GitBranch},
  {id:'semantic',name:'语义检索 + 图扩展',sub:'Embedding · 相似候选',icon:Search}];

const formatLocation=(value:any)=>value&&typeof value==='object'?Object.entries(value).map(([k,v])=>k+'：'+(Array.isArray(v)?v.join('–'):String(v))).join(' · '):String(value??'');

async function api(path:string, body?:any){
  const response=await fetch('/api'+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:undefined);
  const data=await response.json();if(!response.ok)throw new Error(data.detail||'操作未完成');return data;
}

function GraphCanvas({graph,frontier,onSelect}:{graph:GraphData|null;frontier:string[];onSelect:(id:string)=>void}){
  const el=useRef<HTMLDivElement>(null),cy=useRef<Core|null>(null),callback=useRef(onSelect);callback.current=onSelect;
  useEffect(()=>{
    if(!graph||!el.current)return;
    const large=graph.nodes.length>180;
    const kinds=[...new Set(graph.nodes.map(n=>n.kind))];
    const grouped:Record<string,number>={};
    const elements=[...graph.nodes.map(n=>{
      const index=grouped[n.kind]||0;grouped[n.kind]=index+1;
      const group=kinds.indexOf(n.kind),a=index*2.39996,r=24*Math.sqrt(index+1);
      return {data:{...n,label:n.display||(n.label.length>19?n.label.slice(0,18)+'…':n.label)},position:large?{x:group%4*650+Math.cos(a)*r,y:Math.floor(group/4)*600+Math.sin(a)*r}:undefined};
    }),...graph.edges.map(e=>({data:{...e,label:e.type}}))];
    const instance=cytoscape({container:el.current,elements,style:[
      {selector:'node',style:{'background-color':(e:any)=>colors[e.data('kind')]||'#8e9ba8',label:large?'':'data(label)',
        width:large?11:27,height:large?11:27,'font-size':13,'font-family':'-apple-system, BlinkMacSystemFont, PingFang SC, sans-serif',
        'text-valign':'bottom','text-margin-y':7,'text-wrap':'wrap',color:'#526078','border-width':2,'border-color':'#fff','text-background-color':'#fbfcfe',
        'text-background-opacity':.9,'text-background-padding':'2px'}},
      {selector:'edge',style:{width:large?1:1.25,'line-color':large?'#bec9d8':'#d2dae5','target-arrow-color':'#bdc8d8','target-arrow-shape':'triangle',
        'arrow-scale':.6,'curve-style':'bezier',label:large?'':'data(label)','font-size':8,color:'#8794a7','text-rotation':'autorotate',
        'text-background-color':'#f8fafc','text-background-opacity':.85,'text-background-padding':'2px'}},
      {selector:'node[kind="Order"]',style:{width:large?11:40,height:large?11:40,'border-width':3,'border-color':'#e6dffd','font-weight':700}},
      {selector:'.frontier',style:{'border-color':'#ecaf4e','border-width':4}},
      {selector:':selected',style:{'border-color':'#4633bb','border-width':5,'overlay-opacity':0}},
    ],layout:large?{name:'preset',fit:true,padding:45}:{name:'cose',animate:false,randomize:false,fit:true,padding:54,nodeRepulsion:()=>10000,idealEdgeLength:()=>85,numIter:300},
      minZoom:.08,maxZoom:4,wheelSensitivity:.2});
    const box=instance.nodes().boundingBox({includeLabels:false});
    if(!large&&box.h>box.w){
      const cx=(box.x1+box.x2)/2,cy=(box.y1+box.y2)/2;
      instance.nodes().positions(n=>{const p=n.position();return{x:cx-(p.y-cy),y:cy+(p.x-cx)};});
      instance.fit(undefined,44);
    }
    instance.on('tap','node',e=>callback.current(e.target.id()));cy.current=instance;
    const observer=new ResizeObserver(()=>{instance.resize();instance.fit(undefined,44);});observer.observe(el.current);
    const reposition=()=>instance.resize();window.addEventListener('scroll',reposition,true);
    return()=>{window.removeEventListener('scroll',reposition,true);observer.disconnect();instance.destroy();cy.current=null;};
  },[graph]);
  useEffect(()=>{if(!cy.current)return;cy.current.nodes().removeClass('frontier');frontier.forEach(id=>cy.current?.getElementById(id).addClass('frontier'));},[frontier]);
  return <div className="graph-area"><div ref={el} className="cy-canvas" aria-label="本体关系图" onPointerDownCapture={()=>cy.current?.resize()}/>
    <button className="graph-fit icon-button" title="适应画布" aria-label="适应画布" onClick={()=>cy.current?.fit(undefined,45)}><Maximize2 size={16}/></button>
    <div className="graph-hint"><MousePointer2 size={13}/>点击实体查看属性与来源 · 滚轮缩放</div></div>;
}

function ExecutionFlow({events,selected,onSelect}:{events:Event[];selected:number|null;onSelect:(id:number)=>void}){
  const visible=events.filter(e=>e.type!=='result').slice(-7);
  const nodes=visible.map((e,i)=>({id:String(e.id),position:{x:i*187,y:8},sourcePosition:Position.Right,targetPosition:Position.Left,data:{label:<div><span className="flow-index">{String(e.id).padStart(2,'0')} · {e.seconds.toFixed(2)}s</span><strong>{e.title}</strong></div>},
    className:(selected===e.id?'flow-selected ':'')+(e.type==='error'?'flow-error':''),style:{width:168}}));
  const edges=visible.slice(1).map((e,i)=>({id:`${i}`,source:String(visible[i].id),target:String(e.id),markerEnd:{type:MarkerType.ArrowClosed,color:'#bac2d3'},style:{stroke:'#bac2d3'}}));
  return <div className="flow-canvas">{events.length?<ReactFlow key={visible.map(e=>e.id).join('-')} nodes={nodes} edges={edges} fitView minZoom={.35} maxZoom={1}
    nodesDraggable={false} nodesConnectable={false} panOnDrag={false} zoomOnScroll={false} proOptions={{hideAttribution:true}}
    onNodeClick={(_,n)=>onSelect(Number(n.id))}><Background gap={17} size={.7} color="#dfe4ed"/></ReactFlow>:
    <div className="flow-empty"><span><span className="small-circle">1</span>选择策略与对象</span><ChevronRight size={16}/><span><span className="small-circle">2</span>查看实际处理步骤</span><ChevronRight size={16}/><span><span className="small-circle">3</span>核对结果与依据</span></div>}</div>;
}

function PdfModal({hit,onClose}:{hit:any;onClose:()=>void}){
  const canvas=useRef<HTMLCanvasElement>(null);const [size,setSize]=useState({width:600,height:800});const [error,setError]=useState('');const [loaded,setLoaded]=useState(false);
  useEffect(()=>{
    let canceled=false;let job:any;
    const loading=getDocument({url:'/api/documents/'+hit.doc_id,cMapUrl:'/pdf-assets/cmaps/',cMapPacked:true,standardFontDataUrl:'/pdf-assets/standard_fonts/',wasmUrl:'/pdf-assets/wasm/'});
    loading.promise.then(async pdf=>{
      const page=await pdf.getPage(hit.page||1);if(canceled)return;
      const width=Math.min(660,window.innerWidth-100);const scale=width/page.getViewport({scale:1}).width;
      const viewport=page.getViewport({scale});const c=canvas.current!;c.width=viewport.width;c.height=viewport.height;
      setSize({width:viewport.width,height:viewport.height});
      job=page.render({canvasContext:c.getContext('2d')!,viewport,canvas:c});await job.promise;if(!canceled)setLoaded(true);
    }).catch(e=>{if(!canceled)setError('文档预览未完成：'+e.message);});
    const escape=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose();};document.addEventListener('keydown',escape);
    return()=>{canceled=true;job?.cancel();void loading.destroy();document.removeEventListener('keydown',escape);};
  },[hit]);
  return <div className="modal-backdrop" onClick={onClose}><section role="dialog" aria-modal="true" aria-label="规范原文" className="pdf-modal" onClick={e=>e.stopPropagation()}>
    <header><div><span className="eyebrow">原文依据</span><h3>{hit.document||hit.name}</h3><p>{hit.document_number||hit.number} · 第 {hit.page||1} 页</p></div><button className="icon-button" onClick={onClose} aria-label="关闭原文"><X size={21}/></button></header>
    <div className="pdf-scroll">{error&&<p>{error}</p>}<div className="pdf-paper" style={size} data-ready={loaded}><canvas ref={canvas}/>{!loaded&&!error&&<span className="pdf-loading"><Loader2 size={18} className="spin"/>正在载入原文</span>}{loaded&&hit.bbox&&<div className="pdf-highlight" style={{left:hit.bbox[0]*100+'%',top:hit.bbox[1]*100+'%',width:(hit.bbox[2]-hit.bbox[0])*100+'%',height:(hit.bbox[3]-hit.bbox[1])*100+'%'}}/>}</div></div>
  </section></div>;
}

function App(){
 const [bootstrap,setBootstrap]=useState<any>(null),[mode,setMode]=useState<Mode>('retrieval'),[strategy,setStrategy]=useState('structured');
 const [number,setNumber]=useState(''),[clue,setClue]=useState(''),[agentClue,setAgentClue]=useState('');
 const [scope,setScope]=useState('all');
 const [customerBusy,setCustomerBusy]=useState(false);
 const customerPage=mode==='agent';
 const [hops,setHops]=useState(4),[task,setTask]=useState('核查配送情况，并列出信息缺口');
 const [graph,setGraph]=useState<GraphData|null>(null),[events,setEvents]=useState<Event[]>([]),[result,setResult]=useState<any>(null);
 const [selected,setSelected]=useState<number|null>(null),[entity,setEntity]=useState<any>(null),[running,setRunning]=useState(false),[waiting,setWaiting]=useState<any[]>([]);
 const [error,setError]=useState(''),[pdf,setPdf]=useState<any>(null),[globalView,setGlobalView]=useState(false),[inspector,setInspector]=useState<'steps'|'entity'|'evidence'>('entity');
 const [preview,setPreview]=useState(true),[showRunDetails,setShowRunDetails]=useState(false);
 const [replayIndex,setReplayIndex]=useState<number|null>(null),[playing,setPlaying]=useState(false);
 const eventBuffer=useRef<Event[]>([]);
 const source=useRef<EventSource|null>(null),runId=useRef('');
 const [datasetOpen,setDatasetOpen]=useState(false),[importing,setImporting]=useState(false),[importNotice,setImportNotice]=useState('');
 const [settingsOpen,setSettingsOpen]=useState(false),[settingsBusy,setSettingsBusy]=useState(false);
 const owlInput=useRef<HTMLInputElement|null>(null);
 function setDataset(data:any){setBootstrap(data);setNumber(data.default_order);setAgentClue(data.default_order);setClue(data.example_clues[0]||'');}
 useEffect(()=>{api('/bootstrap').then(data=>{setDataset(data);void start(true,data.default_order);}).catch(e=>setError(e.message));return()=>source.current?.close();},[]);
 useEffect(()=>{const close=(e:KeyboardEvent)=>{if(e.key==='Escape'){setShowRunDetails(false);setDatasetOpen(false);}};window.addEventListener('keydown',close);return()=>window.removeEventListener('keydown',close);},[]);
 const chosen=events.find(e=>e.id===selected);
 const traceEvents=useMemo(()=>events.filter(e=>e.type!=='result'&&e.data?.trace?.strategy===strategy),[events,strategy]);
 const selectedTraceIndex=selected==null?-1:traceEvents.map(e=>e.id<=selected).lastIndexOf(true);
 const traceIndex=selectedTraceIndex>=0?selectedTraceIndex:replayIndex==null?traceEvents.length-1:Math.min(replayIndex,traceEvents.length-1);
 const displayTrace:RetrievalTrace|undefined=mode==='retrieval'?traceEvents[traceIndex]?.data.trace:undefined;
 const traceForGraph:RetrievalTrace|undefined=displayTrace&&(playing||running)?{...displayTrace,paths:undefined}:displayTrace;
 const currentGraph:GraphData|null=globalView?graph:displayTrace?displayTrace.context_graph:chosen?.data?.graph||graph;
 const frontier=displayTrace?.active_node_ids||chosen?.data?.frontier||[];
 useEffect(()=>{
  if(!playing||running||!traceEvents.length)return;
  if((replayIndex??0)>=traceEvents.length-1){setPlaying(false);return;}
  const timer=window.setTimeout(()=>setReplayIndex(i=>(i??0)+1),800);
  return()=>window.clearTimeout(timer);
 },[playing,running,replayIndex,traceEvents.length]);
 function inspectTrace(index:number){setPlaying(false);setReplayIndex(index);setSelected(traceEvents[index]?.id??null);}
 function replay(){setSelected(null);setReplayIndex(0);setPlaying(true);}

 const hits=result?.hits||chosen?.data?.hits||[];
 const candidates=result?.candidates||chosen?.data?.candidates||[];
 const locked=running||waiting.length>0||importing||settingsBusy||customerBusy;
 const info=modeInfo[mode];
 const counts=useMemo(()=>{const m:Record<string,number>={};currentGraph?.nodes.forEach(n=>m[n.type]=(m[n.type]||0)+1);return Object.entries(m);},[currentGraph]);
 function changeMode(next:Mode){if(locked)return;setSettingsOpen(false);setPlaying(false);setReplayIndex(null);eventBuffer.current=[];setMode(next);setEvents([]);setSelected(null);setResult(null);setError('');setEntity(null);setGlobalView(false);setInspector('entity');setShowRunDetails(false);setPreview(false);api('/graph?order_number='+number).then(setGraph).catch(e=>setError(e.message));}
 function openSettings(){if(locked)return;setPlaying(false);setDatasetOpen(false);setShowRunDetails(false);setSettingsOpen(true);}
 async function importOwl(file:File){
  setImporting(true);setError('');setImportNotice('');setPlaying(false);
  try{
   const response=await fetch('/api/ontology/import?filename='+encodeURIComponent(file.name),{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:file});
   const data=await response.json();if(!response.ok)throw new Error(data.detail||'本体导入失败');
   source.current?.close();runId.current='';eventBuffer.current=[];
   setDataset(data);setEvents([]);setResult(null);setEntity(null);setSelected(null);setReplayIndex(null);setWaiting([]);setPreview(false);setRunning(false);
   setMode('retrieval');setSettingsOpen(false);setStrategy('structured');setScope('all');setInspector('entity');setShowRunDetails(false);setPdf(null);setDatasetOpen(false);setGraph(null);setGlobalView(true);
   setGraph(await api('/graph'));
   setImportNotice(`已加载 ${data.dataset.filename} · ${data.stats.classes} 种类型 · ${data.stats.individuals.toLocaleString()} 个实例。选择订单后运行检索。`);
  }catch(e:any){setError(e.message);}finally{setImporting(false);}
 }
 async function start(isPreview=false,previewNumber?:string){
  setPreview(isPreview);setShowRunDetails(false);setPlaying(false);setReplayIndex(null);eventBuffer.current=[];
  setError('');setEvents([]);setResult(null);setSelected(null);setEntity(null);setInspector('steps');setWaiting([]);setGraph(null);setRunning(true);setGlobalView(false);source.current?.close();
  try{
   const payload=isPreview?{mode:'retrieval',strategy:'structured',order_number:previewNumber||number}:{mode,strategy,order_number:number,clue:mode==='agent'?agentClue:clue,hops,scope,task};
   const run=await api('/runs',payload);runId.current=run.id;
   const stream=new EventSource('/api/runs/'+run.id+'/events');source.current=stream;
   stream.onmessage=message=>{if(runId.current!==run.id)return;const event:Event=JSON.parse(message.data);if(eventBuffer.current.some(e=>e.id===event.id))return;eventBuffer.current=[...eventBuffer.current,event];setEvents(eventBuffer.current);
     if(event.data.graph)setGraph(event.data.graph);
     if(event.type==='needs_input'){setWaiting(event.data.candidates);setRunning(false);}
     if(event.type==='result'){setResult(event.data);setRunning(false);setSelected(null);stream.close();if(!isPreview&&mode==='retrieval'&&event.seconds<1&&eventBuffer.current.filter(e=>e.type!=='result'&&e.data?.trace).length>1){setReplayIndex(0);setPlaying(true);}const target=event.data.packet?.entity_id||event.data.graph?.nodes.find((n:any)=>n.kind==='Order')?.id;if(target)void selectEntity(target);}
     if(event.type==='error'){setError(event.data.message);setRunning(false);setPlaying(false);setReplayIndex(null);stream.close();}
   };
   stream.onerror=()=>{stream.close();setRunning(false);setError('事件连接已结束；若未得到结果，请重新执行。');};
  }catch(e:any){setError(e.message);setRunning(false);}
 }
 async function confirm(order:string){setRunning(true);try{await api('/runs/'+runId.current+'/confirm',{order_number:order});setWaiting([]);setNumber(order);}catch(e:any){setError(e.message);setRunning(false);}}
 async function selectEntity(id:string,members?:string[]){try{setEntity({...await api('/entity?id='+encodeURIComponent(id)),groupMembers:members});setInspector('entity');}catch(e:any){setError(e.message);}}
 async function toggleGraph(){try{const global=!globalView;setGraph(global?await api('/graph'):result?.graph||displayTrace?.context_graph||await api('/graph?order_number='+number));setSelected(null);setGlobalView(global);}catch(e:any){setError(e.message);}}
 async function cancelSelection(){try{await api('/runs/'+runId.current+'/cancel',{});source.current?.close();runId.current='';setWaiting([]);setEvents([]);eventBuffer.current=[];setSelected(null);setReplayIndex(null);setGraph(null);setEntity(null);}catch(e:any){setError(e.message);}}
 const evidence=entity?.sources||result?.sources||chosen?.data?.sources||[];
 const phaseNames=mode==='agent'?['识别任务','工具核查','形成结论']:mode==='knowledge'?['读取事实','检索条款','核对结果']:strategy==='graph'?['确定起点','扩展关系','返回结果']:strategy==='semantic'?['语义召回','图关系扩展','返回结果']:['解析查询','检索关系','返回结果'];
 const completedPhases=result?3:events.filter(e=>e.type==='step').length>1?2:events.length?1:0;
 return <div className={'app-shell'+(mode==='retrieval'&&!settingsOpen?' retrieval-shell':customerPage&&!settingsOpen?' customer-shell':'')}>
  <aside className="sidebar"><div className="brand"><img className="ff-company-logo" src="/brand/ff-logo.png" alt="FF Logo"/><div className="brand-name">FF - 本体应用工作台<span>ONTOLOGY WORKSPACE</span></div></div>
   <div className="side-label">应用实验</div><nav>
    {(['retrieval','agent','knowledge'] as Mode[]).map((m,i)=>{const Icon=[Network,Workflow,BookOpen][i];return <button key={m} className={'nav-item '+(!settingsOpen&&mode===m?'active':'')} disabled={locked} onClick={()=>changeMode(m)}><Icon size={19}/><span>{['本体检索','AI 服务台','知识协同'][i]}</span><span className="nav-number">0{i+1}</span></button>;})}
   </nav><div className="side-divider"/><div className="side-label">当前业务本体</div><div className="dataset-badge"><span className="dataset-dot"/><div className="dataset-title">{bootstrap?.dataset.title||'正在读取本体'}<span>{bootstrap?`${bootstrap.dataset.model.classes.length} 种类型 · ${bootstrap.dataset.model.object_properties.length} 种关系`:''}</span><button className="dataset-open" onClick={()=>setDatasetOpen(true)} disabled={!bootstrap}><FileText size={13}/>{bootstrap?.dataset.filename}<ChevronRight size={12}/></button></div></div>
   <div className="side-docs">{bootstrap?.documents.map((d:any)=><button key={d.id} onClick={()=>setPdf({...d,doc_id:d.id})}><FileText size={15}/><span>{d.name.replace('.pdf','')}</span><ArrowUpRight size={13}/></button>)}</div>
   <div className="sidebar-bottom"><button className={'sidebar-settings '+(settingsOpen?'active':'')} disabled={locked} onClick={openSettings}><Settings2 size={19}/><span>模型设置</span></button><div className="brand-credit">@赋范空间 独家研发</div></div>
  </aside>
  <div className="main-shell"><header className="topbar"><div>工作空间<ChevronRight size={14}/><strong>{settingsOpen?'模型接口设置':info.name}</strong></div><div className="topbar-actions"><button className="dataset-info-button" disabled={!bootstrap} onClick={()=>setDatasetOpen(true)}>查看本体模型</button><button className="ontology-import-button" disabled={locked} onClick={()=>owlInput.current?.click()}>{importing?<Loader2 size={14} className="spin"/>:<Upload size={14}/>} {importing?'正在导入 OWL':'导入 OWL'}</button><button className="model-badge model-badge-button" disabled={locked} onClick={openSettings}><i className={bootstrap?.model_connected?'connected':''}/>{bootstrap?.model_connected?'模型接口已配置':'模型接口未配置'}</button></div><input className="ontology-file-input" ref={owlInput} type="file" accept=".owl" aria-label="选择 OWL 文件" onChange={e=>{const file=e.target.files?.[0];e.target.value='';if(file)void importOwl(file);}}/></header>
   <main className={settingsOpen?'mode-settings':"mode-"+mode}>{settingsOpen?<ModelSettings onBusy={setSettingsBusy} onSaved={data=>setBootstrap((b:any)=>({...b,model_connected:data.api_key_configured,chat_model:data.chat_model,embedding_model:data.embedding_model}))}/>:customerPage?null:<><div className="page-heading"><div><span className="eyebrow">{info.label}</span><h1>{info.name}</h1><p>{info.subtitle}</p></div><div className="snapshot"><div><span>本体中的业务快照</span><strong className="snapshot-text">{bootstrap?.snapshot?bootstrap.snapshot.replace('T',' ').replace(/\+.*$/,''):'文件未提供'}</strong></div><span className="readonly-badge">只读数据</span></div></div>
    {importNotice&&<div role="status" className="import-success"><CheckCircle2 size={16}/>{importNotice}<button aria-label="关闭导入提示" onClick={()=>setImportNotice('')}><X size={15}/></button></div>}
    <div className="metrics">{[{value:bootstrap?.stats.orders,label:'业务订单',Icon:FileText},{value:bootstrap?.stats.individuals,label:'本体实例',Icon:Network},{value:bootstrap?.stats.relations,label:'实例关系',Icon:Link2},{value:bootstrap?.documents.length,label:'业务规范',Icon:BookOpen}].map(({value,label,Icon})=><div key={label}><Icon size={23}/><span>{label}</span><strong>{value==null?'—':Number(value).toLocaleString()}</strong></div>)}</div>
    <section className="controls-panel">
     {mode==='retrieval'?<div className="strategy-tabs">{strategies.map(s=><button key={s.id} disabled={locked} className={strategy===s.id?'chosen':''} onClick={()=>{setStrategy(s.id);setScope(s.id==='semantic'?'delivery':'all');setGraph(null);setEntity(null);setGlobalView(false);setEvents([]);eventBuffer.current=[];setResult(null);setSelected(null);setError('');setReplayIndex(null);setPlaying(false);setPreview(false);}}><s.icon size={20}/><span><strong>{s.name}</strong><small>{s.sub}</small></span><span className="radio-dot"/></button>)}</div>:
      <div className="module-note"><span className="module-icon"><BookOpen size={22}/></span><div><strong>业务事实 + 规范条款</strong><p>查询订单记录，检索适用原文，再逐项核对整单履约条件。</p></div></div>}
     <div className="action-bar">
      {mode==='retrieval'&&strategy==='semantic'?<label className="input-group grow">用一段描述寻找相关订单<input aria-label="语义检索线索" value={clue} onChange={e=>setClue(e.target.value)} disabled={locked}/></label>:
       <label className="input-group grow order-input"><span>业务订单编号</span><div className="field-input"><input aria-label="业务订单编号" list="orders" value={number} onChange={e=>setNumber(e.target.value)} disabled={locked}/><button type="button" aria-label="清空订单编号" disabled={locked} onClick={()=>setNumber('')}><X size={15}/></button></div><datalist id="orders">{bootstrap?.orders.map((o:any)=><option key={o.number} value={o.number}>{o.label}</option>)}</datalist></label>}
      {mode==='retrieval'&&strategy!=='structured'&&<label className="input-group scope-input">关系范围<ThemeSelect label="关系范围" value={scope} onChange={setScope} disabled={locked} options={[{value:'delivery',label:'配送关系'},{value:'all',label:'全部业务关系'}]}/></label>}
      {mode==='retrieval'&&strategy!=='structured'&&<label className="input-group depth-input">扩展层数<ThemeSelect label="扩展层数" value={String(hops)} onChange={value=>setHops(Number(value))} disabled={locked} options={[1,2,3,4,5].map(n=>({value:String(n),label:n+' 层'}))}/></label>}
      <button className="primary-button" disabled={locked||!bootstrap} onClick={()=>start()}>{running?<Loader2 size={17} className="spin"/>:<Play size={16} fill="currentColor"/>}{running?'正在执行':mode==='knowledge'?'核对履约':'运行检索'}</button>
     </div>
     <div className="case-shortcuts"><span>当前文件：</span>{(mode==='retrieval'&&strategy==='semantic'?bootstrap?.example_clues||[]:bootstrap?.example_orders||[]).map((t:string)=><button key={t} disabled={locked} onClick={()=>strategy==='semantic'&&mode==='retrieval'?setClue(t):setNumber(t)}>{t}</button>)}</div>
    </section>
    {mode==='retrieval'&&strategy!=='structured'&&<p className="retrieval-scope-note">{scope==='delivery'?'配送关系：订单 → 包裹 → 运单 → 物流事件，以及运单对应的签收回执。':'全部业务关系：限所选订单的客户、商品、明细、包裹、物流和工单。'}按 RDF 关系双向访问，箭头保留原始方向；节点随实际访问逐层出现。</p>}
    {error&&<div role="alert" className="error-banner"><AlertCircle size={17}/>{error}</div>}
    {waiting.length>0&&<section className="confirmation-panel"><div><Sparkles size={20}/><strong>{mode==='retrieval'?'语义候选：请选择图扩展起点':'找到多个候选，请确认业务对象'}</strong><span>相似度仅用于排序，选择后继续</span>{mode==='retrieval'&&<button className="text-button" disabled={running} onClick={cancelSelection}>取消并修改线索</button>}</div><div className="candidate-options">{waiting.map(c=><button key={c.order_number} disabled={running} onClick={()=>confirm(c.order_number)}><b>{c.order_number}</b><span>{c.customer} · {c.products}</span>{c.score!=null&&<small>余弦相似度 {c.score.toFixed(4)}</small>}<ArrowUpRight size={16}/></button>)}</div></section>}
    {mode==='retrieval'?<RetrievalPath strategy={strategy} events={traceEvents} index={traceIndex} playing={playing} running={running} preview={preview} failed={!!error} waiting={waiting.length>0} onIndex={inspectTrace} onPlay={replay} onPause={()=>setPlaying(false)} onDetails={()=>setShowRunDetails(true)} trace={displayTrace}/>:<section className="flow-panel compact-flow"><h2><Workflow size={21}/>执行轨迹</h2><div className="phase-list">{phaseNames.map((title,i)=><React.Fragment key={title}><span className={i<completedPhases?'phase complete':running&&i===completedPhases?'phase current':'phase'}><i>{i<completedPhases?<Check size={13} strokeWidth={2.5}/>:running&&i===completedPhases?<Loader2 size={13} className="spin"/>:i+1}</i>{title}</span>{i<2&&<span className="phase-arrow">⟶</span>}</React.Fragment>)}</div><div className="flow-actions"><span className={'run-status '+(result?'success':'')}>{running?'执行中':waiting.length?'待确认':error?'未完成':result?(preview?'示例结果':'执行完成'):'待执行'}</span><button className="text-button" disabled={!events.length} onClick={()=>setShowRunDetails(true)}>查看详情<ArrowRight size={14}/></button></div></section>}
    <div className="workspace-grid"><section className="graph-panel"><div className="panel-heading"><h2><Network size={18}/>{globalView?'本体关系总览':displayTrace?.stage==='rank'||displayTrace?.stage==='map'?'候选实体映射':'业务关系网络'}<small title={globalView?'展示当前本体中的全部业务实体与关系':displayTrace?'仅展示本阶段实际匹配或访问的实体与关系；过滤排除的记录保留供回看':'统计原始数据；局部图聚合展示订单明细与装箱记录'}>{currentGraph?.nodes.length||0} 个实体 · {currentGraph?.edges.length||0} 条关系</small></h2><button className="text-button" onClick={toggleGraph} disabled={locked}>{globalView?'返回检索子图':'查看全量图谱'}<ExternalLink size={15}/></button></div>
      {!globalView&&currentGraph&&currentGraph.nodes.length<=180?<BusinessGraph graph={currentGraph} selectedId={entity?.node?.id} frontier={frontier} onSelect={selectEntity} trace={traceForGraph}/>:<><GraphCanvas graph={currentGraph} frontier={frontier} onSelect={selectEntity}/><div className="graph-legend">{counts.map(([type,count])=><span key={type}><i style={{background:colors[currentGraph?.nodes.find(n=>n.type===type)?.kind||'']||'#aaa'}}/>{type}<small>{count}</small></span>)}</div></>}
    </section><section className="inspector-panel"><div className="inspector-tabs">{(['entity','evidence','steps'] as const).map((v,i)=><button className={inspector===v?'active':''} key={v} onClick={()=>setInspector(v)}>{['实体详情','来源依据','处理过程'][i]}</button>)}</div>
     <div className="inspector-body">
      {inspector==='steps'&&(events.length?<><div className="event-list">{events.filter(e=>e.type!=='result').map(e=><button className={selected===e.id?'selected':''} key={e.id} onClick={()=>{setSelected(e.id);setPlaying(false);setReplayIndex(null);}}><span className={'event-state '+e.type}>{e.type==='error'?<AlertCircle size={14}/>:e.type==='step_start'?<span>·</span>:<CheckCircle2 size={14}/>}</span><span>{e.title}<small>+{e.seconds.toFixed(2)}s</small></span><ChevronRight size={13}/></button>)}</div>{chosen&&<details open className="raw-detail"><summary>本步骤实际数据</summary><pre>{JSON.stringify(chosen.data,null,2)}</pre></details>}</>:<div className="empty-inspector"><Layers size={29}/><h3>让处理过程可见</h3><p>运行后，查看每一步的输入、实际结果与执行耗时。</p><div><span>01</span>选择检索策略</div><div><span>02</span>查看关系与命中结果</div><div><span>03</span>核对数据来源</div></div>)}
      {inspector==='entity'&&<EntityPanel entity={currentGraph?.nodes.some(n=>n.id===entity?.node?.id)?entity:null} graph={currentGraph} dataset={bootstrap?.dataset} onSelect={selectEntity} onEvidence={()=>setInspector('evidence')}/>}
      {inspector==='evidence'&&<><h4>业务记录</h4>{evidence.length?evidence.map((s:any,i:number)=><div className="source-item" key={i}><FileText size={14}/><span>{s.file}<small>{formatLocation(s.location)}</small></span></div>):<p className="muted">运行检索后，显示本次使用的事实来源。</p>}<h4>业务规范</h4>{(hits.length?hits:bootstrap?.documents||[]).map((h:any,i:number)=><button key={i} className="doc-source" onClick={()=>setPdf({...h,doc_id:h.doc_id??h.id})}><FileText size={17}/><span>{h.document||h.name}<small>{h.document_number||h.number} · 第 {h.page||1} 页</small></span><ArrowUpRight size={14}/></button>)}</>}
     </div></section></div>
    <div className={mode==='retrieval'?'run-details-overlay '+(showRunDetails?'is-open':''):'inline-results'} onClick={()=>{if(mode==='retrieval')setShowRunDetails(false);}}><div className={mode==='retrieval'?'run-details-dialog':''} onClick={e=>e.stopPropagation()}>
    {mode==='retrieval'&&<><header><div><span className="eyebrow">真实执行记录</span><h3>检索结果与处理过程</h3></div><button className="icon-button" aria-label="关闭执行详情" onClick={()=>setShowRunDetails(false)}><X size={21}/></button></header><ExecutionFlow events={events} selected={selected} onSelect={id=>{setSelected(id);setPlaying(false);setReplayIndex(null);setInspector('steps');setShowRunDetails(false);}}/></>}
    {candidates.some((c:any)=>c.score!=null)&&<section className="result-panel"><div className="panel-heading"><h2><Search size={18}/>检索候选</h2><span>相似度不代表业务身份已确认</span></div><div className="candidate-table">{candidates.map((c:any,i:number)=><div key={c.order_number||c.id}><b>{String(i+1).padStart(2,'0')}</b><span><strong>{c.label||c.document}</strong><small>{c.order_number||c.document_number} · {c.customer||''}</small></span><div className="score"><i style={{width:Math.max(0,(c.score??c.similarity??0)*100)+'%'}}/><span>{(c.score??c.similarity??c.bm25??0).toFixed(3)}</span></div></div>)}</div></section>}
    {result&&<section className="result-panel" data-testid="run-result"><div className="result-title"><span className="result-check"><CheckCircle2 size={20}/></span><div><span className="eyebrow">执行结果</span><h2>{result.title}</h2></div><button className="text-button" onClick={()=>{setShowRunDetails(false);setEntity(null);setInspector('evidence');}}>核对来源<ArrowUpRight size={14}/></button></div><p className="result-summary">{result.summary}</p>
     {result.rows&&<div className="table-scroll"><table><thead><tr><th>包裹编号</th><th>运单编号</th><th>最新状态</th><th>事件时间</th></tr></thead><tbody>{result.rows.map((r:any,i:number)=><tr key={i}><td>{r.parcelNo||'—'}</td><td>{r.waybillNo||'—'}</td><td><span className={'status-tag '+(r.status==='已签收'?'good':'pending')}>{r.status||'记录缺失'}</span></td><td>{r.time||'未知'}</td></tr>)}</tbody></table><details className="query-detail"><summary>查看实际执行的 SPARQL</summary><pre>{result.query}</pre></details></div>}
     {result.checks&&<div className="checks">{result.checks.map((c:any,i:number)=><div key={i}><span className={c.value===true?'good-text':c.value===false?'orange-text':'muted'}>{c.value===true?'满足':c.value===false?'未满足':'未知'}</span><strong>{c.label}</strong><p>{c.detail}</p></div>)}</div>}
     {result.next_actions&&<div className="next-actions"><h4>后续核查建议</h4>{result.next_actions.map((s:string,i:number)=><p key={i}><ChevronRight size={14}/>{s}</p>)}</div>}
     {result.limitations&&<div className="limitations">{result.limitations.map((s:string,i:number)=><span key={i}>{s}</span>)}</div>}
    </section>}
    {hits.length>0&&<section className="result-panel"><div className="panel-heading"><h2><BookOpen size={18}/>检索到的规范条款</h2><span>点击打开 PDF 原文</span></div><div className="policy-grid">{hits.map((h:any)=><button key={h.id} className={'policy-card '+(result?.applied_rule?.id===h.id?'applied':'')} onClick={()=>setPdf(h)}><span className="policy-meta">{h.document_number}<span>{result?.applied_rule?.id===h.id?'本次采用':'候选条款'}</span></span><p>{h.text}</p><div><span>第 {h.page} 页 · RRF {h.rrf}</span><ArrowUpRight size={16}/></div></button>)}</div></section>}
    </div></div>
    <footer className="workspace-footer"><span className="brand-footer-label">FF · 本体应用工作台</span><span>本体提供业务含义 · 检索返回证据 · 程序执行核查</span><span>只读快照，不修改原始数据</span></footer></>}
   {bootstrap&&<CustomerService key={bootstrap.dataset.sha256} bootstrap={bootstrap} visible={customerPage&&!settingsOpen} onBusy={setCustomerBusy} onSettings={openSettings} onPdf={setPdf}/>}
   </main>
  </div>{pdf&&<PdfModal hit={pdf} onClose={()=>setPdf(null)}/>}
  {datasetOpen&&bootstrap&&<OntologyDataset data={bootstrap} busy={locked} onClose={()=>setDatasetOpen(false)} onImport={()=>owlInput.current?.click()}/>}
 </div>;
}

createRoot(document.getElementById('root')!).render(<App/>);
