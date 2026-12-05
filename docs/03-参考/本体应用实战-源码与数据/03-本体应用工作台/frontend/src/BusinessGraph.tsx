import {Fragment,useEffect,useMemo,useRef,useState} from 'react';
import {ReactFlow,Handle,Position,MarkerType,type ReactFlowInstance,type Node,type Edge} from '@xyflow/react';
import {UserRound,Package,Truck,Flag,Check,CheckCircle2,FileText,Headset,Box,Minus,Plus,Maximize2,Network} from 'lucide-react';
import type {RetrievalTrace} from './RetrievalPath';

export type BusinessEntity={id:string;label:string;display?:string;kind:string;type:string;identifier?:string;event_time?:string};
export type BusinessData={nodes:BusinessEntity[];edges:{id:string;source:string;target:string;type:string;predicate?:string}[]};
export const entityNumber=(node:BusinessEntity)=>node.identifier||decodeURIComponent(node.id.split(':').at(-1)||'');
export function caption(node:BusinessEntity):[string,string]{
 const value=node.display||node.label;
 switch(node.kind){
  case 'Order':return ['订单',entityNumber(node)];
  case 'Customer':return ['客户',node.label.replace(/[（(].*$/,'')];
  case 'Parcel':return ['包裹',entityNumber(node).slice(-4)];
  case 'Waybill':return ['运单',entityNumber(node).slice(-4)];
  case 'Product':return ['商品',value];
  case 'LogisticsEvent':return [value.split('\n')[0],value.split('\n')[1]||''];
  case 'Ticket':return ['客服工单','#…'+entityNumber(node).slice(-4)];
  case 'Receipt':return ['签收回执',''];
  default:return [node.type,value===node.type?'':value];
 }
}
export function EntityGlyph({kind,status='',size=23}:{kind:string;status?:string;size?:number}){
 const Icon=kind==='Order'?FileText:kind==='Customer'?UserRound:kind==='Parcel'?Package:kind==='Waybill'?Truck:
   kind==='Product'||kind==='OrderLine'||kind==='PackingAllocation'?Box:kind==='Ticket'?Headset:
   kind==='LogisticsEvent'?(status==='已签收'?Flag:status==='运输中'?Truck:CheckCircle2):FileText;
 return <span className={'entity-glyph kind-'+kind+(status==='已签收'?' delivered':'')}><Icon size={size} strokeWidth={1.8}/></span>;
}
function BusinessNode({data}:any){
 return <div className={'business-node kind-'+data.entity.kind+(data.active?' is-active':'')+(data.frontier?' is-frontier':'')+(data.retrievalState?' trace-'+data.retrievalState:'')} title={data.entity.label} data-entity-id={data.entity.id} data-retrieval-state={data.retrievalState||'none'}>
  {Object.entries(Position).map(([key,value])=><Fragment key={key}><Handle type="source" position={value as Position} id={'s-'+value}/><Handle type="target" position={value as Position} id={'t-'+value}/></Fragment>)}
  <EntityGlyph kind={data.entity.kind} status={data.title}/><div className="business-node-text"><strong>{data.title}</strong>{data.subtitle&&<span>{data.subtitle}</span>}</div>
  {data.active&&<i className="node-selected-check"><Check size={10} strokeWidth={3}/></i>}
  {data.score!=null&&<span className="node-retrieval-score">#{data.rank} · {data.score.toFixed(3)}</span>}
 </div>;
}
const nodeTypes={business:BusinessNode};

// 这里只组织局部图的显示。聚合卡片保留所有原始成员 ID；查询数据不被改写。
function layout(graph:BusinessData,selected:string|undefined,frontier:string[],trace?:RetrievalTrace){
 const byKind=(kind:string)=>graph.nodes.filter(n=>n.kind===kind).sort((a,b)=>a.id.localeCompare(b.id));
 const byId=new Map(graph.nodes.map(n=>[n.id,n]));
 const nodes:Node[]=[],edges:Edge[]=[];const added=new Set<string>();
 const lineIds=byKind('OrderLine').map(n=>n.id),allocationIds=byKind('PackingAllocation').map(n=>n.id);
 const groupId='order-lines-group';
 const focusPath=trace?.paths?.find(p=>p.target===selected&&selected!==trace.anchor);
 const activeNodes=new Set(focusPath?.node_ids||trace?.active_node_ids||[]),activeEdges=new Set(focusPath?.edge_ids||trace?.active_edge_ids||[]);
 const visitedNodes=new Set(trace?.visited_node_ids||[]),visitedEdges=new Set(trace?.visited_edge_ids||[]);
 const resultNodes=new Set(trace?.result_node_ids||[]),resultEdges=new Set(trace?.result_edge_ids||[]);
 const excludedNodes=new Set(trace?.excluded_node_ids||[]),excludedEdges=new Set(trace?.excluded_edge_ids||[]);
 function add(n:BusinessEntity,x:number,y:number,width:number,height:number,title?:string,subtitle?:string,members?:string[]){
  if(added.has(n.id))return;added.add(n.id);const text=caption(n);
  // 卡片尺寸固定，明确连接点，避免快速事件更新时等待 DOM 重测而短暂丢失连线。
  const handles=Object.values(Position).flatMap(position=>(['source','target'] as const).map(type=>({
   id:(type==='source'?'s-':'t-')+position,type,position,width:3,height:3,
   x:(position===Position.Left?0:position===Position.Right?width:width/2)-1.5,
   y:(position===Position.Top?0:position===Position.Bottom?height:height/2)-1.5
  })));
  nodes.push({id:n.id,type:'business',position:{x:x-width/2,y:y-height/2},width,height,initialWidth:width,initialHeight:height,handles,style:{width,height},draggable:false,
   data:{entity:n,title:title??text[0],subtitle:subtitle??text[1],members,
   retrievalState:!trace?null:excludedNodes.has(n.id)?'excluded':activeNodes.has(n.id)?'current':resultNodes.has(n.id)?'result':visitedNodes.has(n.id)?'visited':'dim',
   score:trace?.candidates?.find(c=>c.entity_id===n.id)?.score,rank:(trace?.candidates?.findIndex(c=>c.entity_id===n.id)??-1)+1,
   active:selected===n.id||!!members?.includes(selected||''),frontier:frontier.includes(n.id)||!!members?.some(id=>frontier.includes(id))}});
 }
 function edge(source:string,target:string,label='',s='right',t='left',color='#91a4c7',id?:string){
  if(!added.has(source)||!added.has(target))return;
  const key=id||source+'>'+target;if(edges.some(e=>e.id===key))return;
  const status=!trace?'normal':excludedEdges.has(key)?'excluded':activeEdges.has(key)?'current':resultEdges.has(key)?'result':visitedEdges.has(key)?'visited':'dim';
  const stroke=status==='current'?'#e89b30':status==='result'?'#22a27e':status==='visited'?'#8e70d7':color;
  edges.push({id:key,source,target,sourceHandle:'s-'+s,targetHandle:'t-'+t,type:'default',label,className:'trace-edge-'+status,animated:status==='current',data:{retrievalState:status},
   markerEnd:{type:MarkerType.ArrowClosed,color:stroke,width:9,height:9},style:{stroke,strokeWidth:status==='current'?2.5:status==='result'?1.8:1,opacity:status==='dim'?.15:status==='excluded'?.28:1,strokeDasharray:status==='excluded'?'4 3':undefined},
   labelStyle:{fill:'#7085a9',fontSize:11},labelBgStyle:{fill:'#f8faff',fillOpacity:.9},labelBgPadding:[3,2],labelBgBorderRadius:3});
 }
 if(trace&&graph.nodes.length>1&&graph.nodes.every(n=>n.kind==='Order')){
  const ordered=trace.candidates?.map(c=>byId.get(c.entity_id)).filter((n):n is BusinessEntity=>!!n)||graph.nodes;
  ordered.forEach((n:BusinessEntity,i:number)=>add(n,210+(i%3)*230,135+Math.floor(i/3)*150,186,58));
  return {nodes,edges};
 }
 byKind('Order').forEach((n,i)=>add(n,338,178+i*75,184,54));
 byKind('Customer').forEach((n,i)=>add(n,175,58+i*65,108,49));
 byKind('Ticket').forEach((n,i)=>add(n,81,183+i*60,119,47));
 if(lineIds.length&&!trace){
  const qty=byKind('OrderLine').reduce((sum,n)=>sum+Number((n.display||'').match(/(\d+)件/)?.[1]||1),0);
  add({id:groupId,label:'订单明细与装箱记录',type:'订单明细',kind:'OrderLine'},291,283,117,53,'订单明细',qty+' 件商品',[...lineIds,...allocationIds]);
 }
 if(trace){
  byKind('OrderLine').forEach((n,i)=>add(n,250+(i%2)*140,280+Math.floor(i/2)*70,119,49,'订单明细 '+String(i+1).padStart(2,'0'),(n.display||'').split('·')[1]?.trim()||''));
  byKind('PackingAllocation').forEach((n,i)=>add(n,i===0?523:655+(i-1)%2*125,i===0?219:359+Math.floor((i-1)/2)*64,108,42,'装箱明细 '+String(i+1).padStart(2,'0'),''));
 }
 byKind('Product').forEach((n,i)=>add(n,228+(i%2)*157,384+Math.floor(i/2)*67,n.display?.length&&n.display.length>3?123:109,54));
 const parcels=byKind('Parcel');
 parcels.forEach((parcel,i)=>{
  const y=106+i*188;add(parcel,523,y,102,49);
  const waybill=graph.edges.filter(e=>e.source===parcel.id).map(e=>byId.get(e.target)).find(n=>n?.kind==='Waybill');
  if(waybill){
   add(waybill,668,i===0?90:y,94,49);
   const events=graph.edges.filter(e=>e.source===waybill.id).map(e=>byId.get(e.target)).filter((n):n is BusinessEntity=>n?.kind==='LogisticsEvent').sort((a,b)=>(a.display||'').split('\n')[1]?.localeCompare((b.display||'').split('\n')[1])||0);
   events.forEach((n,j)=>add(n,816,(i===0?45:264)+(i>1?(i-1)*188:0)+j*52,115,44));
   const receipt=graph.edges.filter(e=>e.target===waybill.id).map(e=>byId.get(e.source)).find(n=>n?.kind==='Receipt');
   if(receipt)add(receipt,627,y+76,118,43);
  }
 });
 // 关系遍历中可能只到达部分层级，仍按真实已访问节点显示。
 graph.nodes.filter(n=>!added.has(n.id)&&!['OrderLine','PackingAllocation'].includes(n.kind)).forEach((n,i)=>add(n,610+(i%2)*165,230+Math.floor(i/2)*66,112,48));
 for(const e of graph.edges){
  const a=byId.get(e.source),b=byId.get(e.target);if(!a||!b)continue;
  if(trace){
   const s=a.kind==='Order'&&b.kind==='OrderLine'?'bottom':a.kind==='OrderLine'&&b.kind==='Product'?'bottom':a.kind==='PackingAllocation'?(b.kind==='Parcel'?'top':'left'):a.kind==='Ticket'&&b.kind==='Customer'?'top':a.kind==='Receipt'?'top':'right';
   const t=b.kind==='Product'||a.kind==='Order'&&b.kind==='OrderLine'?'top':a.kind==='Customer'&&b.kind==='Order'?'top':a.kind==='PackingAllocation'?(b.kind==='Parcel'?'bottom':'right'):a.kind==='Receipt'?'bottom':'left';
   edge(a.id,b.id,b.kind==='LogisticsEvent'?'':e.type,s,t,'#91a4c7',e.id);continue;
  }
  if(a.kind==='Customer'&&b.kind==='Order')edge(a.id,b.id,'下单客户','right','top');
  else if(a.kind==='Order'&&b.kind==='Parcel')edge(a.id,b.id,'包含包裹','right','left','#7c9eca');
  else if(a.kind==='Order'&&b.kind==='OrderLine')edge(a.id,groupId,'包含商品','bottom','top');
  else if(a.kind==='OrderLine'&&b.kind==='Product')edge(groupId,b.id,'包含','bottom','top','#82b3ad');
  else if(a.kind==='Parcel'&&b.kind==='Waybill')edge(a.id,b.id,'关联运单','right','left','#8faacb');
  else if(a.kind==='Waybill'&&b.kind==='LogisticsEvent')edge(a.id,b.id,'','right','left','#9baec8',e.id);
  else if(a.kind==='Receipt'&&b.kind==='Waybill')edge(b.id,a.id,'关联回执','bottom','top','#93a6c5',e.id);
  else if(a.kind==='Ticket'&&b.kind==='Order')edge(b.id,a.id,'关联工单','left','right','#9a9ac6',e.id);
 }
 return {nodes,edges};
}

export function BusinessGraph({graph,selectedId,frontier,onSelect,trace}:{graph:BusinessData;selectedId?:string;frontier:string[];onSelect:(id:string,members?:string[])=>void;trace?:RetrievalTrace}){
 const container=useRef<HTMLDivElement>(null),flow=useRef<ReactFlowInstance|null>(null);const [zoom,setZoom]=useState(1);
 const diagram=useMemo(()=>layout(graph,selectedId,frontier,trace),[graph,selectedId,frontier,trace]);
 const focusPath=trace?.paths?.find(p=>p.target===selectedId&&selectedId!==trace.anchor);
 const membersKey=diagram.nodes.map(n=>n.id).join('|');
 function fit(){flow.current?.fitView({padding:.05,duration:0,maxZoom:1});}
 useEffect(()=>{
  const observer=new ResizeObserver(()=>{
   if(!flow.current||!container.current)return;
   fit();
  });
  if(container.current)observer.observe(container.current);
  return()=>observer.disconnect();
 },[membersKey]);
 return <div className="business-graph graph-area" ref={container}>
  <ReactFlow nodes={diagram.nodes} edges={diagram.edges} nodeTypes={nodeTypes} defaultViewport={{x:0,y:0,zoom:1}} minZoom={.35} maxZoom={2}
   nodesDraggable={false} nodesConnectable={false} elementsSelectable={false} panOnScroll={false} preventScrolling={false} proOptions={{hideAttribution:true}}
   onInit={instance=>{flow.current=instance;setTimeout(fit,0);}}
   onMove={(_,viewport)=>setZoom(viewport.zoom)}
   onNodeClick={(_,node)=>{const m=node.data.members as string[]|undefined;onSelect(m?.[0]||node.id,m);}}/>
  {trace&&!graph.nodes.length&&<div className="trace-empty-graph"><Network size={27}/><strong>{trace.state==='error'?'本阶段未能取得业务实体':trace.resolution==='exact'?'正在按完整编号定位订单':trace.strategy==='semantic'?'等待候选映射到业务实体':'正在定位业务对象'}</strong><span>{trace.resolution==='exact'?'精确匹配成功后开始图扩展，本分支不使用向量召回。':trace.strategy==='semantic'?'向量索引与查询编码阶段，不表示已经访问业务图谱。':'图模式的命中结果将在完成查询后显示。'}</span></div>}
  {trace&&!!graph.nodes.length&&<div className="trace-graph-note">{focusPath?<>发现路径：{focusPath.node_ids.map(id=>graph.nodes.find(n=>n.id===id)?.type||'实体').join(' → ')}</>:<>已访问 {trace.visited_node_ids?.length||0} / {graph.nodes.length} 个实体 · <b>本步 {trace.active_node_ids?.length||0}</b></>}</div>}
  <button className="graph-fit icon-button" onClick={fit} aria-label="适应画布" title="适应画布"><Maximize2 size={17}/></button>
  <div className="graph-zoom"><div><button onClick={()=>flow.current?.zoomOut()} aria-label="缩小图谱"><Minus size={15}/></button><span>{Math.round(zoom*100)}%</span><button onClick={()=>flow.current?.zoomIn()} aria-label="放大图谱"><Plus size={16}/></button></div><button onClick={fit} aria-label="重置图谱视图"><Maximize2 size={15}/></button></div>
  <div className="business-legend">{(trace?[['未访问','#d2d9e4'],['本步／路径','#e89b30'],['已访问','#9878d7'],['返回结果','#22a27e'],['过滤排除','#b2b9c7']]:[['订单','#6928eb'],['客户','#9562e7'],['包裹','#187be9'],['商品','#14987e'],['物流事件','#8194b8'],['其他','#a4b1c8']]).map(([name,color])=><span key={name}><i style={{background:color}}/>{name}</span>)}</div>
 </div>;
}

export function relatedEntities(graph:BusinessData,id:string){
 const ids=[...new Set(graph.edges.flatMap(e=>e.source===id?[e.target]:e.target===id?[e.source]:[]))];
 return ids.map(id=>graph.nodes.find(n=>n.id===id)).filter((n):n is BusinessEntity=>!!n);
}
export function parcelState(graph:BusinessData,node:BusinessEntity){
 const waybill=relatedEntities(graph,node.id).find(n=>n.kind==='Waybill');
 const events=waybill?relatedEntities(graph,waybill.id).filter(n=>n.kind==='LogisticsEvent'):[];
 const latest=events.sort((a,b)=>(Date.parse(b.event_time||'')||0)-(Date.parse(a.event_time||'')||0))[0];
 return latest?`${(latest.display||'').split('\n')[0]}${latest.event_time?' · '+latest.event_time.replace('T',' ').slice(0,16):''}`:'缺少物流记录';
}

export function EntityPanel({entity,graph,dataset,onSelect,onEvidence}:{entity:any;graph:BusinessData|null;dataset?:{title:string;filename:string};onSelect:(id:string,members?:string[])=>void;onEvidence:()=>void}){
 if(!entity||!graph)return <div className="empty-inspector"><Network size={29}/><h3>选择一个实体</h3><p>点击图中的业务对象，查看属性与来源。</p></div>;
 const node:BusinessEntity=entity.node;const [title,subtitle]=caption(node);
 const allRelated=relatedEntities(graph,node.id);
 const related=node.kind==='Order'?allRelated.filter(n=>['Customer','Parcel'].includes(n.kind)):allRelated;
 related.sort((a,b)=>(a.kind==='Customer'?-1:a.kind==='Parcel'?0:1)-(b.kind==='Customer'?-1:b.kind==='Parcel'?0:1)||a.id.localeCompare(b.id));
 const parcels=allRelated.filter(n=>n.kind==='Parcel').length,lines=allRelated.filter(n=>n.kind==='OrderLine').length;
 return <>
  <div className="entity-hero"><EntityGlyph kind={node.kind} status={title} size={26}/><div><h3 className="entity-title">{title}</h3>{subtitle&&<strong>{subtitle}</strong>}</div><span className="selected-badge">已选中</span></div>
  <section className="entity-section"><h4>基本信息</h4><dl className="entity-info"><dt>实体类型</dt><dd>{node.type}</dd><dt>所属本体</dt><dd>{dataset?.title||'当前本体'}</dd></dl>
   {node.kind==='Order'?<div className="entity-counts"><div><span>图内包裹</span><strong>{parcels} 个</strong></div><div><span>图内订单明细</span><strong>{lines} 条</strong></div></div>:<dl className="entity-info"><dt>图内直接关联</dt><dd>{allRelated.length} 个实体</dd></dl>}
   <details className="all-properties"><summary>全部属性</summary><div className="property-list">{entity.properties.map((p:any,i:number)=><div key={i}><span>{p.name}</span><strong>{p.value}</strong></div>)}</div></details>
  </section>
  {entity.groupMembers?.length>1&&<section className="entity-section"><h4>聚合记录 · {entity.groupMembers.length} 条</h4>{entity.groupMembers.map((id:string)=>{const n=graph.nodes.find(n=>n.id===id);return n&&<button key={id} className="related-entity" onClick={()=>onSelect(id)}><EntityGlyph kind={n.kind}/><span><strong>{n.type}</strong><small>{n.label}</small></span><ChevronRightIcon/></button>;})}</section>}
  <section className="entity-section direct-relations"><h4>直接关联</h4>{related.map(n=>{const [t,s]=caption(n);return <button key={n.id} className="related-entity" onClick={()=>onSelect(n.id)}><EntityGlyph kind={n.kind} status={t}/><span><strong>{n.kind==='Customer'?s:n.kind==='Parcel'?'包裹 '+s:n.kind==='Order'?t+' '+s:s||t}</strong><small>{n.kind==='Customer'?'客户 · 下单客户':n.kind==='Parcel'?parcelState(graph,n):n.type}</small></span><ChevronRightIcon/></button>;})}
   {!related.length&&<p className="muted">当前子图没有其他直接关联。</p>}
  </section>
  <section className="entity-section data-origin"><h4>数据来源</h4><div><span className="origin-icon"><LayersIcon/></span><span><strong>{dataset?.filename||'当前 OWL 文件'}</strong><small>{entity.sources?.length||0} 项原始资料记录</small></span><button onClick={onEvidence}>查看来源依据 <ExternalIcon/></button></div></section>
 </>;
}

function ChevronRightIcon(){return <svg viewBox="0 0 16 16" width="15" height="15" fill="none"><path d="m6 4 4 4-4 4" stroke="currentColor" strokeWidth="1.2"/></svg>;}
function LayersIcon(){return <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6"><ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v13c0 4 16 4 16 0V5M4 10c0 4 16 4 16 0M4 15c0 4 16 4 16 0"/></svg>;}
function ExternalIcon(){return <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor"><path d="M9 2h5v5M14 2 7 9M6 3H3v10h10v-3"/></svg>;}
