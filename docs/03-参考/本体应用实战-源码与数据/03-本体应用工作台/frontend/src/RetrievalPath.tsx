import {ArrowRight,ChevronLeft,ChevronRight,Play,Pause,RotateCcw,Radio,GitBranch} from 'lucide-react';
import type {BusinessData} from './BusinessGraph';

export type RetrievalTrace={strategy:string;stage:string;state?:string;context_graph:BusinessData;
 active_node_ids?:string[];active_edge_ids?:string[];visited_node_ids?:string[];visited_edge_ids?:string[];
 result_node_ids?:string[];result_edge_ids?:string[];excluded_node_ids?:string[];excluded_edge_ids?:string[];
 seed_node_ids?:string[];selected_seed?:string;anchor?:string;paths?:{target:string;node_ids:string[];edge_ids:string[];directions:string[]}[];
 candidates?:any[];[key:string]:any};
export type TraceEvent={id:number;title:string;seconds:number;type:string;data:{trace?:RetrievalTrace;[key:string]:any}};
type Stage={id:string;label:string;hint:string;figure:string};
const routes:Record<string,{title:string;note:string;stages:Stage[]}>= {
 structured:{title:'结构化查询路径',note:'按 SPARQL 的逻辑语义分段求值；这里不是查询引擎内部的物理执行计划。',stages:[
  {id:'bind',label:'绑定编号',hint:'定位确定的业务对象',figure:'bind'},
  {id:'match',label:'图模式匹配',hint:'匹配三元组中的变量',figure:'match'},
  {id:'join',label:'共享变量 JOIN',hint:'连接同一包裹与运单',figure:'join'},
  {id:'filter',label:'条件 FILTER',hint:'过滤较早的物流记录',figure:'filter'},
  {id:'project',label:'字段 SELECT',hint:'返回指定列与证据',figure:'table'}]},
 graph:{title:'关系遍历路径',note:'BFS 用队列逐层扩展，已访问集合去重。本次允许双向访问；箭头仍表示原始业务关系。',stages:[
  {id:'anchor',label:'起点入队',hint:'队列 + 已访问集合',figure:'queue'},
  {id:'expand',label:'逐层扩展与去重',hint:'新节点记录 parent',figure:'bfs'},
  {id:'bound',label:'检查深度边界',hint:'到达跳数后停止扩展',figure:'bound'},
  {id:'paths',label:'回溯发现路径',hint:'parent 连接到起点',figure:'path'}]},
 semantic:{title:'语义检索与图扩展路径',note:'有完整编号时精确定位；描述线索以向量召回 Top-5，选择候选后按指定关系范围扩展。',stages:[
  {id:'resolve',label:'解析输入',hint:'完整编号走精确定位',figure:'bind'},
  {id:'index',label:'准备向量索引',hint:'文本 ↔ entity_id ↔ 向量',figure:'index'},
  {id:'encode',label:'编码查询线索',hint:'相同模型与向量空间',figure:'encode'},
  {id:'rank',label:'余弦排序 Top-k',hint:'召回最多 5 个候选',figure:'rank'},
  {id:'map',label:'映射与选择候选',hint:'实体 ID 对齐，用户选择',figure:'map'},
  {id:'expand',label:'沿图关系扩展',hint:'按关系范围与跳数展开',figure:'bfs'},
  {id:'organize',label:'去重并组织依据',hint:'节点 + 关系 + 来源',figure:'table'}]}
};

function Figure({kind}:{kind:string}){
 const dot=(x:number,y:number,text?:string,fill=false)=><g><circle cx={x} cy={y} r="7" fill={fill?'currentColor':'var(--route-bg)'} stroke="currentColor" strokeWidth="1.4"/>{text&&<text x={x} y={y+3} fill={fill?'#fff':'currentColor'} stroke="none" textAnchor="middle" fontSize="8">{text}</text>}</g>;
 const line=(x1:number,y1:number,x2:number,y2:number)=><path d={`M${x1},${y1}L${x2},${y2}`} fill="none" stroke="currentColor" strokeWidth="1.3"/>;
 let content;
 switch(kind){
  case 'bind':content=<><rect x="12" y="14" width="40" height="23" rx="5"/><text x="32" y="29" stroke="none" fill="currentColor" textAnchor="middle" fontSize="12">编号</text>{line(54,25,84,25)}{dot(93,25,'O',true)}</>;break;
  case 'match':content=<>{line(25,12,61,12)}{line(61,36,97,36)}{dot(18,12,'O')}{dot(68,12,'P',true)}{dot(54,36,'P',true)}{dot(104,36,'W')}<path d="M70 21 56 28" strokeDasharray="2 2"/></>;break;
  case 'join':content=<>{line(24,10,62,25)}{line(24,40,62,25)}{line(70,25,104,25)}{dot(17,10,'P')}{dot(17,40,'P')}{dot(67,25,'=',true)}{dot(112,25)}</>;break;
  case 'filter':content=<>{dot(15,11)}{dot(15,39)}<path d="M30 7h35L53 26v16h-9V26z"/>{line(68,24,101,24)}{dot(111,24,'✓',true)}<path d="m76 35 10 9m0-9-10 9" opacity=".5"/></>;break;
  case 'queue':content=<><rect x="13" y="12" width="64" height="28" rx="4"/><path d="M36 12v28M57 12v28"/><text x="25" y="30" stroke="none" fill="currentColor" fontSize="12" textAnchor="middle">A</text>{line(81,26,111,26)}<path d="m106 22 5 4-5 4"/></>;break;
  case 'bfs':content=<>{line(27,25,64,10)}{line(27,25,64,40)}{line(76,10,108,25)}{line(76,40,108,25)}{dot(20,25,'A',true)}{dot(70,10,'B')}{dot(70,40,'C')}{dot(114,25,'D')}</>;break;
  case 'bound':content=<>{line(20,25,55,25)}{line(65,25,101,25)}{dot(17,25,'A',true)}{dot(61,25,'B',true)}{dot(108,25,'C')}<path d="M85 3v44" strokeDasharray="3 3"/><text x="85" y="48" fontSize="8" textAnchor="middle" fill="currentColor" stroke="none">hops</text></>;break;
  case 'path':content=<>{line(20,25,59,25)}{line(66,25,108,25)}{dot(17,25,'A',true)}{dot(63,25,'B',true)}{dot(111,25,'D',true)}<path d="m42 21-6 4 6 4m44-8-6 4 6 4"/></>;break;
  case 'index':content=<><path d="M13 8h26v35H13zM18 17h17M18 23h17M18 29h12"/>{line(44,25,73,25)}<rect x="78" y="9" width="34" height="32" rx="4"/><path d="M78 20h34M78 30h34M90 9v32M101 9v32"/></>;break;
  case 'encode':content=<><text x="16" y="32" fill="currentColor" stroke="none" fontSize="22">T</text>{line(36,25,62,25)}<path d="M79 10h-7v30h7m29-30h7v30h-7"/><text x="94" y="32" fill="currentColor" stroke="none" fontSize="17" textAnchor="middle">q</text></>;break;
  case 'rank':content=<><path d="M25 9v33m-5-5 5 5 5-5"/><rect x="40" y="8" width="68" height="8" rx="2" fill="currentColor" opacity=".85"/><rect x="40" y="22" width="49" height="8" rx="2" opacity=".65"/><rect x="40" y="36" width="28" height="8" rx="2" opacity=".4"/></>;break;
  case 'map':content=<><rect x="10" y="13" width="45" height="26" rx="5"/><text x="32" y="30" fill="currentColor" stroke="none" textAnchor="middle" fontSize="12">ID</text>{line(58,25,87,25)}{dot(99,25,'E',true)}</>;break;
  default:content=<><rect x="27" y="7" width="72" height="36" rx="4"/><path d="M27 19h72M27 31h72M51 7v36M76 7v36"/><path d="m103 31 7 7 13-15" strokeWidth="2"/></>;
 }
 return <svg className="route-figure" viewBox="0 0 134 52" fill="none" stroke="currentColor" strokeWidth="1.3" aria-hidden="true">{content}</svg>;
}

export function RetrievalPath({strategy,events,index,playing,running,preview,failed,waiting,onIndex,onPlay,onPause,onDetails,trace}: {
 strategy:string;events:TraceEvent[];index:number;playing:boolean;running:boolean;preview:boolean;failed:boolean;waiting:boolean;
 onIndex:(index:number)=>void;onPlay:()=>void;onPause:()=>void;onDetails:()=>void;trace?:RetrievalTrace
}){
 const base=routes[strategy]||routes.structured;
 const exact=strategy==='semantic'&&trace?.resolution==='exact';
 const route=exact?{...base,title:'完整编号精确定位与图扩展',stages:base.stages.filter(s=>['resolve','expand','organize'].includes(s.id))}:base;
 const visited=new Set(events.slice(0,index+1).map(e=>e.data.trace?.stage));
 const current=events[index];const complete=!running&&!waiting&&index===events.length-1&&trace?.state!=='error';
 let detail='先看路径图例，再执行查询；图中高亮与下方业务实体联动。';
 if(trace){
  if(strategy==='structured')detail=trace.stage==='bind'?`绑定 ${trace.bindings??0} 个订单对象`:trace.stage==='match'?`订单—包裹：${trace.left_count} 条 · 包裹—运单—事件：${trace.right_count} 条`:trace.stage==='join'?`共享变量 ${trace.variable} · JOIN 后 ${trace.join_count} 行`:trace.stage==='filter'?`最新事件条件：${trace.before_count} 行 → ${trace.after_count} 行`:`SELECT 返回 ${trace.row_count??0} 行 · parcelNo / waybillNo / status / time`;
  else if(strategy==='graph')detail=`当前 ${trace.depth??0} / ${trace.max_hops??'—'} 跳 · 已访问 ${trace.visited_node_ids?.length||0} 个实体 · 本轮队列 ${trace.queue?.length||0} 个${trace.skipped?` · 跳过已访问 ${trace.skipped} 次`:''}${trace.boundary?' · '+trace.boundary:''}`;
  else detail=trace.stage==='resolve'?(exact?`完整编号 ${trace.order_number||''} · 精确匹配，不调用 Embedding`:'未提供完整编号，使用描述进行向量召回'):trace.stage==='index'?`${trace.units??'—'} 条订单概述 · ${trace.dimensions??512} 维${trace.cache_hit?' · 命中缓存':''}`:trace.stage==='encode'?`使用相同 Embedding 模型生成查询向量 q`:trace.stage==='rank'||trace.stage==='map'?`${trace.candidates?.length??'—'} 个候选 · ${trace.selected_seed?'已选择图扩展起点':'相似度不是身份确认，选择后扩展'}`: `图扩展 ${trace.depth??0} / ${trace.max_hops??'—'} 层 · 已访问 ${trace.visited_node_ids?.length||0} 个实体`;
  if(trace.scope)detail+=` · ${trace.scope==='delivery'?'配送关系':'全部业务关系'} · 双向遍历（限当前订单）`;
  if(exact&&trace.stage!=='resolve')detail='精确定位，已跳过向量召回 · '+detail;
 }
 if(trace?.state==='running')detail=(current?.title||'正在执行当前阶段')+'…';
 const status=failed?(playing?'执行失败 · 正在回放':'本次执行失败'):running?'实时跟随':waiting?'待选择候选':playing?'执行已完成 · 正在回放':events.length?index<events.length-1?'历史步骤':preview?'示例记录':'执行完成':'路径图例';
 return <section className="retrieval-path-panel" aria-label={route.title}>
  <div className="route-heading"><h2><GitBranch size={19}/>{route.title}<span>路径图例</span></h2><div className="route-controls"><span className={'route-status '+(trace?.state==='error'?'error':playing?'replaying':running?'live':'')}>{running&&<Radio size={12}/>} {status}</span>
    <button aria-label="上一步" disabled={running||index<=0} onClick={()=>onIndex(index-1)}><ChevronLeft size={15}/></button><span className="route-counter">{events.length?index+1:0} / {events.length}</span><button aria-label="下一步" disabled={running||index>=events.length-1} onClick={()=>onIndex(index+1)}><ChevronRight size={15}/></button>
    <button className="route-replay" disabled={running||waiting||!events.length} onClick={playing?onPause:onPlay}>{playing?<Pause size={13}/>:<RotateCcw size={13}/>} {playing?'暂停':'回放'}</button>
    <button className="text-button" disabled={!events.length} onClick={onDetails}>查看详情<ArrowRight size={13}/></button></div></div>
  <div className="route-stages">{route.stages.map((stage,i)=>{
    const isCurrent=trace?.stage===stage.id;const passed=visited.has(stage.id);const done=passed&&(!isCurrent||complete);
    const cls=isCurrent&&trace?.state==='error'?'failed':isCurrent&&!complete?'current':done?'done':'';
    const eventIndex=events.map(e=>e.data.trace?.stage).lastIndexOf(stage.id);
    return <div className="route-stage-wrap" key={stage.id}><button className={'route-stage '+cls} disabled={eventIndex<0||running} onClick={()=>onIndex(eventIndex)} title={stage.hint} data-stage={stage.id} data-state={cls||'idle'}><Figure kind={stage.figure}/><div><strong>{stage.label}</strong><small>{stage.hint}</small></div></button>{i<route.stages.length-1&&<ArrowRight className={'route-connector '+(visited.has(route.stages[i+1].id)?'visited':'')} size={19}/>}</div>;
  })}</div>
  <div className="route-caption"><span>{detail}</span><small>{current?`${current.title} · 实际 +${current.seconds.toFixed(3)}s`:route.note}</small></div>
 </section>;
}
