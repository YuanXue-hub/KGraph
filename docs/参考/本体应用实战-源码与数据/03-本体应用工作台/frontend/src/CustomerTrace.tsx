import {useEffect, useRef, useState} from 'react';
import {ArrowDown, ArrowUpRight, AlertCircle, Bot, CheckCircle2, ChevronDown, FileText, Loader2, MessageCircle, Network, PackageCheck, Search, ShieldCheck, X, PenLine, UserRoundCheck} from 'lucide-react';

type Event = {id:number;type:string;title:string;seconds:number;data:any};
type Turn = {id:string;question:string;events:Event[];status:string;result?:any};
const tools:Record<string,{title:string;purpose:string;use:string;Icon:typeof Search}>={
  find_orders:{title:'定位客户订单',purpose:'用客户提供的线索查找本体中的订单。',use:'确定后续查询的订单对象；多个候选需要人工确认。',Icon:Search},
  get_business_context:{title:'查询本体关联事实',purpose:'读取已确认订单的客户、商品、装箱、包裹和运单关系。',use:'取得商品与包裹、运单的对应关系，供后续逐包核对配送。',Icon:Network},
  get_logistics_records:{title:'核对每个包裹的物流',purpose:'执行 SPARQL，按事件时间筛选每个运单的最新记录。',use:'把包裹状态交给规范核对；无记录的包裹保留为信息缺口。',Icon:PackageCheck},
  check_delivery_policy:{title:'检索规范并核对条件',purpose:'检索 PDF 原文，再核对渠道、包裹清单及签收条件。',use:'把适用条款、条件核对结果和缺口交给模型拟写服务回复。',Icon:ShieldCheck},
  expand_order_graph:{title:'扩展订单关系',purpose:'从已确认订单出发，按本体中的关系逐层访问关联对象。',use:'补充订单相关实体及其连接关系。',Icon:Network},
};
const text=(value:any):string=>value==null||value===''?'未记录':typeof value==='object'?JSON.stringify(value):String(value);
const time=(value:any)=>value?String(value).replace('T',' '):'时间未记录';
const phases=[
  {label:'对象定位',names:['find_orders'],Icon:Search},
  {label:'关联查证',names:['get_business_context','expand_order_graph'],Icon:Network},
  {label:'状态核查',names:['get_logistics_records'],Icon:PackageCheck},
  {label:'规则核对',names:['check_delivery_policy'],Icon:ShieldCheck},
  {label:'人工审核',names:[],Icon:UserRoundCheck},
  {label:'回复草稿',names:[],Icon:PenLine},
];
export function CustomerProgress({turn,running,onSelect}:{turn:Turn|null;running:boolean;onSelect:(id:number)=>void}){
  const events=turn?.events||[];
  const reviewEvent=events.filter(e=>['review_check','needs_review','review_resolved'].includes(e.type)).at(-1);
  return <nav className="cs-progress" aria-label="服务处理阶段">{phases.map((phase,i)=>{
    const start=events.filter(e=>e.type==='step_start'&&phase.names.includes(e.data.tool)).at(-1);
    const end=start?events.find(e=>e.type==='step'&&e.data.call_id===start.data.call_id):undefined;
    const o=end?.data.output;
    let state='pending',label=turn?.status==='completed'?'本轮未调用':turn?.status==='failed'||turn?.status==='cancelled'?'未执行':'待执行';
    if(start){state=end?(o?.error?'failed':'complete'):turn?.status==='failed'||turn?.status==='cancelled'?'failed':'active';label=end?(o?.error?'返回错误':'已返回'):state==='failed'?'未完成':'查询中';}
    if(o&&!o.error){
      if(i===0)label=`找到 ${o.candidates?.length||0} 笔订单`;
      if(i===1)label=o.packet?`关联 ${o.packet.parcel_count} 个包裹`:`${o.nodes} 个实体`;
      if(i===2)label=`返回 ${o.rows?.length||0} 条状态`;
      if(i===3)label=`召回 ${o.hits?.length||0} 条条款`;
    }
    if(i===0&&turn?.status==='waiting'){state='waiting';label='等待人工确认';}
    if(i===4){
      if(reviewEvent?.type==='needs_review'){state='waiting';label='等待你的判断';}
      else if(reviewEvent?.type==='review_resolved'){state=reviewEvent.data.action==='stop'?'failed':'complete';label=reviewEvent.data.action==='stop'?'人工已终止':'已审核 · 继续';}
      else if(reviewEvent?.type==='review_check'){state='skipped';label='本轮无需介入';}
      else label=turn?.status==='completed'?'本轮未触发':'按证据判断';
    }
    if(i===5){
      if(turn?.result){state='complete';label=turn.result.needs_details?'待补充信息':'待人工核对';}
      else if(running&&turn?.status!=='waiting_review'&&phases.slice(0,4).every(p=>events.some(e=>e.type==='step'&&p.names.includes(e.data.tool)&&!e.data.output?.error))){state='active';label='等待模型响应';}
      else label=turn?.status==='failed'||turn?.status==='cancelled'?'未生成':'待生成';
    }
    return <button key={phase.label} className={'cs-progress-step '+state} aria-label={'查看阶段：'+phase.label} aria-current={state==='active'||state==='waiting'?'step':undefined} disabled={i===5?!turn?.result:i===4?!reviewEvent:!start} onClick={()=>onSelect(i===5?-1:i===4?(reviewEvent?.type==='needs_review'?-2:reviewEvent!.id):start!.id)}><span className="cs-progress-icon">{state==='complete'?<CheckCircle2 size={17}/>:state==='active'?<Loader2 size={17} className="spin"/>:state==='failed'?<AlertCircle size={17}/>:<phase.Icon size={17}/>}</span><span><strong>{phase.label}</strong><small>{label}</small></span></button>;
  })}</nav>;
}
function summary(name:string,o:any){
  if(!o)return '等待工具返回查询结果';
  if(o.error)return o.error;
  if(name==='find_orders')return `找到 ${o.candidates?.length||0} 笔订单`+(o.candidates?.length===1?' · '+o.candidates[0].order_number:'');
  if(name==='get_business_context')return `${(o.packet?.customers||[]).join('、')||'客户未记录'} · ${o.packet?.products?.map((p:any)=>p.name).join('、')||'商品未记录'} · ${o.packet?.parcel_count??0} 个包裹`;
  if(name==='get_logistics_records')return o.parcels?.map((p:any)=>(p.items?.map((i:any)=>i.name).join('、')||p.number)+'：'+(p.latest_events?.map((e:any)=>e.status).join(' / ')||'无物流记录')).join('；')||`返回 ${o.rows?.length||0} 条记录`;
  if(name==='check_delivery_policy')return `${o.title} · 召回 ${o.hits?.length||0} 条规范片段`;
  if(name==='expand_order_graph')return `取得 ${o.nodes} 个实体、${o.relations} 条关系`;
  return '已取得工具返回';
}
function Table({columns,rows}:{columns:string[];rows:any[][]}){
  return rows.length?<div className="cs-evidence-table"><table><thead><tr>{columns.map(c=><th key={c}>{c}</th>)}</tr></thead><tbody>{rows.map((row,i)=><tr key={i}>{row.map((v,j)=><td key={j}>{text(v)}</td>)}</tr>)}</tbody></table></div>:<p className="cs-detail-muted">本次未返回相关记录。</p>;
}
function Sources({sources}:{sources:any[]}){
  if(!sources?.length)return null;
  return <details className="cs-evidence-disclosure"><summary>事实来源 · {sources.length} 项<ChevronDown size={13}/></summary><div className="cs-source-records">{sources.map((s,i)=><p key={i}><FileText size={13}/><span><b>{s.file}</b><small>{typeof s.location==='object'?Object.entries(s.location||{}).map(([k,v])=>k+'：'+text(v)).join(' · '):text(s.location)}</small></span></p>)}</div></details>;
}
function DeliveryCards({parcels}:{parcels:any[]}){
  return <div className="cs-delivery-cards">{(parcels||[]).map((p:any)=>{
    const latest=p.latest_events||[],signed=latest.length>0&&latest.every((e:any)=>e.status==='已签收');
    const state=latest.length?(signed?'signed':'in-transit'):'unknown';
    const receipt=p.receipts?.[0],receiver=receipt?.['签收人原文'],method=receipt?.['签收方式'];
    return <article className={'cs-delivery-card '+state} key={p.number}><header><span className="cs-parcel-icon"><PackageCheck size={19}/></span><div><h5>{p.items?.map((item:any)=>item.name).join('、')||'商品未记录'}</h5><small>{p.items?.map((item:any)=>(item.quantity||'数量未记录')+' 件').join(' · ')}</small></div><span className="cs-delivery-status">{signed?<CheckCircle2 size={12}/>:<span className="cs-status-mini"/>}{latest.length?latest.map((e:any)=>e.status).join(' / '):'信息缺失'}</span></header>
      <div className="cs-parcel-route"><div><span>包裹</span><b>{p.number||'未记录'}</b></div><ArrowDown size={13}/><div><span>运单</span><b>{p.waybill||'未记录'}</b></div></div>
      <footer><span className={'cs-evidence-tag '+(latest.length?'fact':'unknown')}>{latest.length?'本体记录':'待核实'}</span><p>{signed?(method||'有签收记录')+(receiver?' · '+receiver:''):latest.length?(latest.map((e:any)=>e.location||e.description).filter(Boolean).join(' / ')||'尚无签收记录'):'本体中没有物流事件'}</p><small>{latest.length?latest.map((e:any)=>time(e.time)).join(' / '):'无法确定当前配送状态'}</small>{signed&&<small>签收记录不等于客户本人已收到</small>}</footer>
    </article>;
  })}</div>;
}
function ContextFacts({output,graph}:{output:any;graph:any}){
  const p=output.packet;
  if(!p)return null;
  const names=new Map<string,string>((graph?.nodes||[]).map((n:any)=>[n.id,n.label]));
  return <><div className="cs-fact-grid"><span>订单编号<b>{p.order_number}</b></span><span>客户<b>{p.customers?.join('、')||'未记录'}</b></span><span>销售渠道<b>{p.sales_channel||'未记录'}</b></span><span>包裹清单完整性<b>{p.manifest_complete==='true'||p.manifest_complete==='1'?'本体记录为完整':p.manifest_complete==='false'||p.manifest_complete==='0'?'本体记录为不完整':'未记录'}</b></span></div>
    <h4>查到的商品、包裹与运单对应关系</h4><DeliveryCards parcels={p.parcels}/>
    <details className="cs-evidence-disclosure"><summary>商品装箱明细<ChevronDown size={13}/></summary><Table columns={['商品','装箱数量','包裹编号','运单编号']} rows={(p.parcels||[]).flatMap((parcel:any)=>(parcel.items?.length?parcel.items:[{}]).map((item:any)=>[item.name,item.quantity,parcel.number,parcel.waybill]))}/><p className="cs-detail-muted">按本体中的装箱记录关联商品、包裹和运单。</p></details>
    {graph?.edges?.length>0&&<details className="cs-evidence-disclosure"><summary>本体中的实际关系 · {graph.edges.length} 条<ChevronDown size={13}/></summary><p className="cs-detail-muted">以下为本次返回的订单上下文关系，箭头方向与 RDF 原始关系一致；不表示 SDK 的访问顺序。</p><Table columns={['起点实体','本体关系 →','目标实体']} rows={graph.edges.map((e:any)=>[names.get(e.source)||e.source,e.type,names.get(e.target)||e.target])}/></details>}
    {p.conversations?.length>0&&<details className="cs-evidence-disclosure"><summary><span className="cs-evidence-tag statement">客户陈述</span>待物流事实核对<ChevronDown size={13}/></summary>{p.conversations.map((c:any,i:number)=><blockquote key={i}>{c.text}<small>{c.file} · {text(c.location)}</small></blockquote>)}</details>}
    <p className="cs-detail-muted">Semantica 返回 {output.contexts} 条上下文；实际调用图查询 {output.query_calls} 次、邻居查询 {output.neighbor_calls} 次。</p><Sources sources={p.sources}/>
  </>;
}
function LogisticsFacts({output}:{output:any}){
  return <><h4>查询返回的最新物流记录</h4><DeliveryCards parcels={output.parcels}/><details className="cs-evidence-disclosure"><summary>完整物流查询结果表<ChevronDown size={13}/></summary><Table columns={['包裹编号','运单编号','最新状态','事件时间']} rows={(output.rows||[]).map((r:any)=>[r.parcelNo,r.waybillNo,r.status,time(r.time)])}/></details>
    <details className="cs-evidence-disclosure"><summary>查看实际执行的 SPARQL<ChevronDown size={13}/></summary><pre>{output.query}</pre></details>
    {(output.parcels||[]).map((p:any)=><details className="cs-evidence-disclosure" key={p.number}><summary>{p.items?.map((i:any)=>i.name).join('、')||p.number} · 物流经过与回执<ChevronDown size={13}/></summary><p className="cs-detail-muted">包裹 {p.number} · 运单 {p.waybill||'未记录'}</p><Table columns={['事件时间','状态','地点','记录说明']} rows={[...(p.events||[])].sort((a:any,b:any)=>String(a.time).localeCompare(String(b.time))).map((e:any)=>[time(e.time),e.status,e.location,e.description])}/><h4>签收回执</h4>{p.receipts?.length?p.receipts.map((r:any,i:number)=><Table key={i} columns={['字段','记录值']} rows={Object.entries(r)}/>):<p className="cs-detail-muted">本体中未记录该运单的签收回执。</p>}</details>)}
    <p className="cs-snapshot-note">数据时间：{time(output.snapshot)}。本体快照之后的物流状态未知。</p><Sources sources={output.sources}/>
  </>;
}
function PolicyFacts({output,events,onPdf}:{output:any;events:Event[];onPdf:(hit:any)=>void}){
  return <><div className="cs-policy-verdict"><ShieldCheck size={20}/><div><span className="cs-evidence-tag policy">规范核对</span><h4>{output.title}</h4><p>{output.summary}</p></div></div><h4>条件与证据逐项对应</h4><div className="cs-condition-list">{(output.checks||[]).map((c:any,i:number)=>{
    const rule=i===0&&output.scope_rule?output.scope_rule:output.applied_rule;
    return <article className={'cs-condition '+(c.value===true?'met':c.value===false?'unmet':'unknown')} key={i}><span className="cs-condition-icon">{c.value===true?<CheckCircle2 size={17}/>:c.value===false?<X size={17}/>:<span>?</span>}</span><div><header><b>{c.label}</b><span>{c.value===true?'满足':c.value===false?'未满足':'待核实'}</span></header><p>{c.detail}</p>{rule&&<button className="cs-condition-source" onClick={()=>onPdf(rule)}><FileText size={12}/>条款依据 · 第 {rule.page} 页<ArrowUpRight size={12}/></button>}</div></article>;
  })}</div>
    <details className="cs-evidence-disclosure"><summary>条款检索经过<ChevronDown size={13}/></summary><div className="cs-search-progress">{events.filter(e=>!e.data.tool&&!e.data.graph).map(e=><details key={e.id}><summary>{e.title}<small>{e.data.hits?.length?`${e.data.hits.length} 条`:e.data.candidates?.length?`${e.data.candidates.length} 条候选`:e.data.chunks?`${e.data.chunks} 个片段`:e.data.model||''}</small></summary>{e.data.query&&<p>{e.data.query}</p>}{e.data.notice&&<p>{e.data.notice}</p>}{typeof e.data.cache_hit==='boolean'&&<p>{e.data.cache_hit?'复用已缓存的文档向量':'本次取得文档向量'}</p>}{e.data.candidates&&<Table columns={['规范文件','页码','检索得分']} rows={e.data.candidates.map((h:any)=>[h.document,h.page,h.bm25??h.similarity??h.score])}/>}</details>)}</div></details>
    <details className="cs-evidence-disclosure"><summary>核对结果明细表<ChevronDown size={13}/></summary><Table columns={['核对条件','结果','查到的依据']} rows={(output.checks||[]).map((c:any)=>[c.label,c.value===true?'满足':c.value===false?'未满足':'信息不足',c.detail])}/></details>
    {output.applied_rule&&<><h4>本次采用的规范原文</h4><blockquote>{output.applied_rule.text}</blockquote><button className="cs-pdf-evidence" onClick={()=>onPdf(output.applied_rule)}><FileText size={14}/>{output.applied_rule.document} · 第 {output.applied_rule.page} 页<ArrowUpRight size={14}/></button></>}
    {output.scope_rule&&<details className="cs-evidence-disclosure"><summary>规范适用范围<ChevronDown size={13}/></summary><blockquote>{output.scope_rule.text}</blockquote></details>}
    {output.hits?.length>0&&<details className="cs-evidence-disclosure"><summary>全部召回条款 · {output.hits.length} 条<ChevronDown size={13}/></summary>{output.hits.map((h:any)=><div className="cs-policy-hit" key={h.id}><button className="cs-pdf-evidence" onClick={()=>onPdf(h)}><FileText size={13}/>{h.document} · 第 {h.page} 页<ArrowUpRight size={13}/></button><p>{h.text}</p><small>{h.id===output.applied_rule?.id?'本次采用':'检索候选，不能仅凭相关性认定适用'} · RRF {h.rrf}</small></div>)}</details>}
  </>;
}
function Stage({event,done,events,index,status,latest,focus,onPdf}:{event:Event;done?:Event;events:Event[];index:number;status:string;latest:boolean;focus:number;onPdf:(hit:any)=>void}){
  const [expanded,setExpanded]=useState<boolean|null>(null);
  const element=useRef<HTMLElement>(null);
  useEffect(()=>{if(!focus)return;setExpanded(true);const frame=requestAnimationFrame(()=>{const parent=element.current?.closest('.cs-trace-scroll');if(parent&&element.current)parent.scrollTop+=element.current.getBoundingClientRect().top-parent.getBoundingClientRect().top-8;});return()=>cancelAnimationFrame(frame);},[focus]);
  const name=event.data.tool,output=done?.data.output;
  const info=tools[name]||{title:name,purpose:'查询工具返回的实际业务记录。',use:'供后续处理参考。',Icon:Bot};
  const failed=!!output?.error||(!done&&['failed','cancelled'].includes(status));
  const active=!done&&!failed,open=expanded??(active||(latest&&!!done));
  const graph=events.find(e=>e.data?.packet&&e.data?.graph)?.data.graph;
  const args=event.data.arguments||{};
  const query=args.clue||args.query||(args.order_number?'订单 '+args.order_number:'本次未提供查询参数');
  return <article ref={element} className={'cs-tool cs-stage '+(failed?'failed':done?'done':'active')} data-tool={name}><span className="cs-timeline-dot">{failed?<X size={16}/>:done?<CheckCircle2 size={17}/>:<Loader2 size={17} className="spin"/>}</span>
    <button className="cs-stage-toggle" aria-expanded={open} onClick={()=>setExpanded(!open)}><span className="cs-stage-index"><info.Icon size={16}/><small>{String(index).padStart(2,'0')}</small></span><span className="cs-stage-heading"><strong>{info.title}</strong><span>{done?summary(name,output):failed?'本次查询未完成':info.purpose}</span></span><span className="cs-stage-meta">{done&&<i className="cs-result-arrival" aria-label="已收到工具结果"/>}{done?(done.seconds-event.seconds).toFixed(2)+'s':failed?'未完成':'查询中'}<ChevronDown size={15} className={open?'expanded':''}/></span></button>
    {open&&<div className="cs-stage-body"><div className="cs-query-description"><span>本次查询</span><p>{query}</p><small>{info.purpose}</small></div>
      {output?.error?<p className="cs-error">{output.error}</p>:!output?<p className="cs-detail-muted">{failed?'工具未成功返回，本阶段没有可展示的结果。':'工具执行中，等待真实查询结果…'}</p>:<>
        {name==='find_orders'&&<><h4>查到的订单</h4><Table columns={['订单号','客户','关联商品']} rows={(output.candidates||[]).map((c:any)=>[c.order_number,c.customer,c.products])}/>{output.candidates?.some((c:any)=>c.score!=null)&&<Table columns={['候选订单','向量相似度']} rows={output.candidates.map((c:any)=>[c.order_number,c.score])}/>}<p className="cs-detail-muted">{output.notice||'后续查询使用本阶段定位到的订单编号。'}</p></>}
        {name==='get_business_context'&&<ContextFacts output={output} graph={graph}/>}
        {name==='get_logistics_records'&&<LogisticsFacts output={output}/>}
        {name==='check_delivery_policy'&&<PolicyFacts output={output} events={events} onPdf={onPdf}/>}
        {name==='expand_order_graph'&&<Table columns={['扩展层级','访问记录']} rows={(output.layers||[]).map((layer:any,i:number)=>[i,text(layer)])}/>}
        <div className="cs-stage-use"><b>本阶段结果的用途</b><p>{info.use}</p></div>
      </>}
      <details className="cs-evidence-disclosure cs-raw"><summary>技术详情 · 工具参数与原始返回<ChevronDown size={13}/></summary><pre>{JSON.stringify({tool:name,arguments:args,...(done?{output}:{})},null,2)}</pre></details>
    </div>}
  </article>;
}
export function CustomerTrace({turn,focus,onPdf}:{turn:Turn;focus?:{id:number;revision:number}|null;onPdf:(hit:any)=>void}){
  const container=useRef<HTMLElement>(null);
  useEffect(()=>{if(!focus)return;const element=container.current?.querySelector('[data-review-event="'+focus.id+'"]');const parent=element?.closest('.cs-trace-scroll');if(parent&&element)parent.scrollTop+=element.getBoundingClientRect().top-parent.getBoundingClientRect().top-8;},[focus]);
  const starts=turn.events.filter(e=>e.type==='step_start'&&e.data.tool);
  const visible=turn.events.filter(e=>starts.includes(e)||['needs_input','error','result','review_check','review_resolved'].includes(e.type)||(e.type==='step'&&e.data.tools));
  return <section className="cs-turn" ref={container}><div className="cs-timeline">{visible.map(e=>{
    if(e.data.tool){
      const done=turn.events.find(r=>r.type==='step'&&r.data.call_id===e.data.call_id);
      const next=starts.find(s=>s.id>e.id);
      const within=turn.events.filter(r=>r.id>e.id&&r.id<(done?.id??next?.id??Infinity));
      return <Stage key={e.id} event={e} done={done} events={within} index={starts.indexOf(e)+1} status={turn.status} latest={starts.at(-1)?.id===e.id} focus={focus?.id===e.id?focus.revision:0} onPdf={onPdf}/>;
    }
    if(e.data.tools)return <div key={e.id} className="cs-decision"><Bot size={15}/><span>模型调用：{e.data.tools.map((name:string)=>tools[name]?.title||name).join('、')}</span><small>+{e.seconds.toFixed(1)}s</small></div>;
    if(e.type==='review_check')return <div className="cs-review-clear" data-review-event={e.id} key={e.id}><ShieldCheck size={14}/><span>本轮无需人工介入 · 按现有证据继续处理</span></div>;
    if(e.type==='review_resolved')return <div className={'cs-review-record '+(e.data.action==='stop'?'stopped':'')} data-review-event={e.id} key={e.id}><strong><UserRoundCheck size={15}/>{e.data.action==='stop'?'人工已终止本次处理':e.data.action==='revise'?'人工补充意见，继续处理':'人工确认建议，继续处理'}</strong>{e.data.note&&<p>审核意见：{e.data.note}</p>}{e.data.action==='continue'&&<p>{e.data.recommendation}</p>}<small>{e.data.action==='stop'?'未生成或发送回复。':'决定已交给 Agent，原始业务记录保持不变。'}</small></div>;
    if(e.type==='result')return <details className="cs-completion" key={e.id}><summary><CheckCircle2 size={16}/>{e.data.needs_details?'已拟好补充信息问询':'回复草稿已生成'}<ChevronDown size={14}/></summary><div><b>{e.data.title}</b><p>{e.data.summary}</p>{e.data.next_actions?.map((s:string,i:number)=><p key={i}>后续建议：{s}</p>)}{e.data.limitations?.map((s:string,i:number)=><small key={i}>{s}</small>)}<p>草稿在下方回复框中，由服务人员核对后发送。</p></div></details>;
    return <div key={e.id} className={'cs-notice '+e.type}><MessageCircle size={16}/><span>{e.type==='error'?e.data.message:'请确认订单后继续'}</span></div>;
  })}{turn.status==='running'&&<div className="cs-live"><Loader2 className="spin" size={15}/>{turn.events.at(-1)?.title||'等待模型响应'}</div>}</div></section>;
}
