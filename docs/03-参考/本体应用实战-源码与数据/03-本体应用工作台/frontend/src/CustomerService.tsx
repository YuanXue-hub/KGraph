import {useEffect, useRef, useState} from 'react';
import {ArrowUp, Bot, CheckCircle2, Headphones, Loader2, Copy, Send, Play, X, MessageCircle, ChevronDown, PenLine, Users, BriefcaseBusiness} from 'lucide-react';
import './customer-service.css';
import {CustomerProgress, CustomerTrace} from './CustomerTrace';
import {HumanReviewCard} from './HumanReviewCard';

type Event = {id:number; type:string; title:string; seconds:number; data:any};
type Message = {role:'user'|'assistant'; text:string};
type Turn = {id:string; question:string; events:Event[]; status:string; result?:any};
async function api(path:string,body?:any){
  const response=await fetch('/api'+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:undefined);
  const data=await response.json();if(!response.ok)throw Object.assign(new Error(data.detail||'操作未完成'),{status:response.status});return data;
}
export function CustomerService({bootstrap,visible,onBusy,onSettings,onPdf}:{bootstrap:any;visible:boolean;onBusy:(busy:boolean)=>void;onSettings:()=>void;onPdf:(hit:any)=>void}){
  const example=bootstrap?.default_order==='20260919001042'?'订单 20260919001042，咖啡机收到了，奶泡壶怎么还没到？':`请帮我查一下订单 ${bootstrap?.default_order||''} 的配送情况。`;
  const reviewExample='订单 20260919001042，咖啡机物流显示已签收，但我本人没有收到咖啡机，请帮我核查。';
  const hasReviewExample=bootstrap?.orders?.some((order:any)=>order.number==='20260919001042');
  const [open,setOpen]=useState(true),[input,setInput]=useState(example),[question,setQuestion]=useState(''),[reply,setReply]=useState('');
  const [messages,setMessages]=useState<Message[]>([]),[turn,setTurn]=useState<Turn|null>(null);
  const [questionExpanded,setQuestionExpanded]=useState(true),[stageFocus,setStageFocus]=useState<{id:number;revision:number}|null>(null);
  const [review,setReview]=useState<any|null>(null),[reviewSubmitting,setReviewSubmitting]=useState(false),[reviewFocus,setReviewFocus]=useState(0);
  const [running,setRunning]=useState(false),[waiting,setWaiting]=useState<any[]>([]),[error,setError]=useState(''),[copied,setCopied]=useState(false),[sent,setSent]=useState(false),[awaiting,setAwaiting]=useState(false);
  const stream=useRef<EventSource|null>(null),current=useRef(''),previous=useRef<string|null>(null),chatBody=useRef<HTMLDivElement>(null),sending=useRef(false),pendingQuestion=useRef('');
  const replyInput=useRef<HTMLTextAreaElement>(null);
  const busy=running||waiting.length>0||!!review;
  useEffect(()=>{onBusy(busy);},[busy,onBusy]);
  useEffect(()=>()=>stream.current?.close(),[]);
  useEffect(()=>{chatBody.current?.scrollTo({top:chatBody.current.scrollHeight});},[messages,awaiting,open]);
  function updateTurn(id:string,fn:(turn:Turn)=>Turn){setTurn(t=>t?.id===id?fn(t):t);}
  function finish(id:string,result:any){
    setRunning(false);sending.current=false;previous.current=id;setWaiting([]);setReview(null);
    updateTurn(id,t=>({...t,status:'completed',result}));setReply(result.reply||result.summary);setCopied(false);setSent(false);
  }
  function connect(id:string){
    const source=new EventSource('/api/runs/'+id+'/events');stream.current=source;
    source.onmessage=message=>{
      if(current.current!==id)return;
      const event:Event=JSON.parse(message.data);
      updateTurn(id,t=>t.events.some(e=>e.id===event.id)?t:{...t,events:[...t.events,event]});
      if(event.type==='needs_input'){setWaiting(event.data.candidates);setRunning(false);updateTurn(id,t=>({...t,status:'waiting'}));}
      if(event.type==='needs_review'){setReview(event.data);setWaiting([]);setRunning(false);updateTurn(id,t=>({...t,status:'waiting_review'}));}
      if(event.type==='review_resolved'){setReview(null);}
      if(event.type==='cancelled'){source.close();setReview(null);setRunning(false);sending.current=false;setWaiting([]);updateTurn(id,t=>({...t,status:'cancelled'}));}
      if(event.type==='result'){source.close();finish(id,event.data);}
      if(event.type==='error'){
        source.close();setRunning(false);sending.current=false;setWaiting([]);setReview(null);setError(event.data.message);updateTurn(id,t=>({...t,status:'failed'}));
      }
    };
    source.onerror=async()=>{
      source.close();
      try{
        const run=await api('/runs/'+id);
        if(current.current!==id)return;
        updateTurn(id,t=>({...t,events:run.events,status:run.status,result:run.result}));
        if(run.status==='completed'){finish(id,run.result);return;}
        if(run.status==='waiting'){
          if(run.waiting_for==='review'){
            setReview(run.pending_review);setWaiting([]);updateTurn(id,t=>({...t,status:'waiting_review'}));
            setError('连接已断开，提交审核决定后将恢复连接。');
          }else{
            setWaiting(run.events.findLast((e:Event)=>e.type==='needs_input')?.data.candidates||[]);
            setError('连接已断开，确认订单后将恢复连接。');
          }
        }else if(run.status==='running'){connect(id);return;}
        else{setError(run.events.findLast((e:Event)=>e.type==='error')?.data.message||'本次执行未完成。');setWaiting([]);}
      }catch{setError('无法读取任务状态，请检查后端服务。');}
      setRunning(false);sending.current=false;
    };
  }
  async function processQuestion(){
    const text=question.trim();if(!text||busy||sending.current)return;
    sending.current=true;setRunning(true);setError('');setReply('');setCopied(false);setSent(false);setAwaiting(true);setQuestionExpanded(false);setTurn(null);setStageFocus(null);
    if(pendingQuestion.current!==text){setMessages(all=>[...all,{role:'user',text}]);pendingQuestion.current=text;}
    try{
      const run=await api('/runs',{mode:'agent',customer:true,task:text,previous_run_id:previous.current});
      current.current=run.id;stream.current?.close();setTurn({id:run.id,question:text,events:[],status:'running'});connect(run.id);
    }catch(e:any){if(e.status===409)previous.current=null;setError(e.message);setRunning(false);sending.current=false;setQuestionExpanded(true);}
  }
  function editQuestion(text:string){setQuestion(text);setReply('');setTurn(null);setError('');setCopied(false);setSent(false);}
  function loadExample(text:string){editQuestion(text);setInput(text);previous.current=null;setReview(null);setStageFocus(null);}
  function customerSend(){
    const text=input.trim();if(!text||busy)return;
    setMessages(all=>[...all,{role:'user',text}]);pendingQuestion.current=text;setQuestion(text);setInput('');setAwaiting(true);setReply('');setTurn(null);setError('');setSent(false);setCopied(false);setQuestionExpanded(true);setStageFocus(null);
  }
  async function choose(number:string){
    setRunning(true);setError('');
    try{await api('/runs/'+current.current+'/confirm',{order_number:number});setWaiting([]);updateTurn(current.current,t=>({...t,status:'running'}));if(stream.current?.readyState===EventSource.CLOSED)connect(current.current);}
    catch(e:any){setError(e.message);setRunning(false);}
  }
  async function cancel(){
    try{await api('/runs/'+current.current+'/cancel',{});stream.current?.close();updateTurn(current.current,t=>({...t,status:'cancelled'}));setWaiting([]);sending.current=false;setError('已取消订单选择，可以修改问题后重新处理。');}catch(e:any){setError(e.message);}
  }
  async function reviewDecision(action:'continue'|'revise'|'stop',note:string){
    if(!review||reviewSubmitting)return;
    setReviewSubmitting(true);setRunning(true);setError('');
    try{
      await api('/runs/'+current.current+'/review',{review_id:review.review_id,action,note});
      setReview(null);
      if(action==='stop'){
        const stopped=await api('/runs/'+current.current);
        stream.current?.close();updateTurn(current.current,t=>({...t,status:'cancelled',events:stopped.events}));setRunning(false);sending.current=false;
      }else{
        updateTurn(current.current,t=>t.status==='completed'?t:{...t,status:'running'});
        if(stream.current?.readyState===EventSource.CLOSED)connect(current.current);
      }
    }catch(e:any){setError(e.message);setRunning(false);}
    finally{setReviewSubmitting(false);}
  }
  async function copyReply(){
    try{await navigator.clipboard.writeText(reply);setCopied(true);}catch{setError('未能写入剪贴板，请选中回复文字复制。');}
  }
  function replyToCustomer(){
    if(!reply.trim()||busy||sent)return;
    setMessages(all=>[...all,{role:'assistant',text:reply.trim()}]);setAwaiting(false);setSent(true);setOpen(true);pendingQuestion.current='';
  }
  function navigateStage(id:number){if(id===-1){replyInput.current?.focus();return;}if(id===-2){setReviewFocus(v=>v+1);return;}setStageFocus(old=>({id,revision:(old?.revision||0)+1}));}
  return <div className="cs-page" hidden={!visible}>
    <header className="cs-heading"><div><h1>企业 AI 服务台</h1><p>面向员工、客户与业务伙伴的统一服务入口。</p></div><div className="cs-usecases" aria-label="企业服务应用场景"><article><Users size={16}/><div><strong>员工支持</strong><span>账号权限 · 入职与资产</span></div><small>可拓展</small></article><article><BriefcaseBusiness size={16}/><div><strong>业务协同</strong><span>采购进度 · 工单跟进</span></div><small>可拓展</small></article><article className="current"><Headphones size={16}/><div><strong>客户服务</strong><span>订单配送 · 履约核查</span></div><small>当前演示</small></article></div></header>
    <div className="cs-workspace"><section className="cs-service"><header className="cs-role"><Headphones size={18}/><h2>服务人员视角</h2><span className="cs-demo-label">当前演示 · 订单配送核查</span></header>
      <div className={'cs-question '+(!questionExpanded?'is-collapsed':'')}>{questionExpanded?<><div className="cs-section-label"><b>服务请求</b><div><span className="cs-example-actions"><button disabled={busy} onClick={()=>loadExample(example)}>① 自动处理示例</button><button disabled={busy||!hasReviewExample} title={hasReviewExample?'有签收记录但用户表示未收到，需人工审核':'当前本体不包含本示例订单'} onClick={()=>loadExample(reviewExample)}>② 人工审核示例</button></span>{turn&&<button onClick={()=>setQuestionExpanded(false)} aria-label="收起服务请求">收起<ChevronDown size={12}/></button>}</div></div><textarea aria-label="服务请求" value={question} onChange={e=>editQuestion(e.target.value)} placeholder="粘贴用户的问题，或从右侧提交一条服务请求…" maxLength={2000} disabled={busy}/><div className="cs-question-actions"><span>{running?'Agent 正在查询业务证据':review?'请先完成下方人工审核':waiting.length?'请先确认要查询的订单':turn?.status==='completed'?'处理完成，请核对下方回复':'准备好请求后，由服务人员启动处理'}</span><button className="primary-button" disabled={busy||!question.trim()} onClick={processQuestion}>{running?<Loader2 size={15} className="spin"/>:<Play size={14}/>}让 Agent 处理</button></div></>:<button className="cs-question-summary" onClick={()=>setQuestionExpanded(true)} aria-label="展开服务请求"><MessageCircle size={17}/><span><small>本次服务请求</small><strong>{question}</strong></span><span className="cs-question-edit">{busy?'查看问题':'展开 / 编辑'}<ChevronDown size={14}/></span></button>}</div>
      <div className="cs-process"><div className="cs-section-label"><b><span className={'cs-process-dot '+(running?'active':'')}/>处理过程</b><span>{running?'执行中':review?'等待人工审核':waiting.length?'等待确认':turn?.status==='completed'?'已完成':turn?.status==='cancelled'?'已终止':turn?.status==='failed'?'未完成':'待开始'}</span></div>
        <CustomerProgress turn={turn} running={running} onSelect={navigateStage}/>
        <div className="cs-trace-scroll">{turn?<CustomerTrace key={turn.id} turn={turn} focus={stageFocus} onPdf={onPdf}/>:<div className="cs-idle"><Bot size={19}/><p>{running?'请求已提交，等待模型选择工具。':'启动后，对象定位、关联事实、状态与规则核查会逐步显示在这里。'}</p></div>}
          {review&&<HumanReviewCard key={review.review_id} review={review} submitting={reviewSubmitting} focus={reviewFocus} onDecision={reviewDecision} onPdf={onPdf}/>}
          {waiting.length>0&&<div className="cs-choices"><p>找到多笔订单，请根据客户信息选择：</p>{waiting.map(c=><button key={c.order_number} disabled={running} onClick={()=>choose(c.order_number)}><b>{c.order_number}</b><span>{c.customer} · {c.products}</span></button>)}<button className="cs-cancel" disabled={running} onClick={cancel}>取消并修改问题</button></div>}
          {error&&<div role="alert" className="cs-error">{error}{!bootstrap?.model_connected&&<button onClick={onSettings}>打开模型设置</button>}</div>}
        </div>
      </div>
      {turn?.result?<div className="cs-reply"><div className="cs-section-label"><b><PenLine size={13}/>给用户的回复</b><span>{sent?'已回复到右侧用户窗口':'草稿已生成 · 请核对后发送'}</span></div><textarea ref={replyInput} aria-label="给用户的回复" placeholder="Agent 生成的回复将出现在这里，服务人员核对后再发送。" value={reply} onChange={e=>{setReply(e.target.value);setCopied(false);setSent(false);}} disabled={busy}/><div className="cs-reply-actions"><small>业务数据快照：{bootstrap?.snapshot?.replace('T',' ')||'时间未提供'}</small><button disabled={!reply.trim()||busy} onClick={copyReply}>{copied?<CheckCircle2 size={14}/>:<Copy size={14}/>} {copied?'已复制':'复制回复'}</button><button className="cs-send-reply" disabled={!reply.trim()||busy||sent} onClick={replyToCustomer}><Send size={14}/>{sent?'已回复':'回复用户'}</button></div></div>:<div className="cs-reply-placeholder"><PenLine size={16}/><span>给用户的回复</span><small>{review?'人工审核通过后，继续生成回复':turn?.status==='cancelled'?'本次已终止，未生成或发送回复':running?'查证后生成，人工核对后发送':'完成处理后，回复草稿会出现在这里'}</small></div>}
    </section><aside className="cs-customer-side"><span>用户视角</span>{!open&&<><p>点击右下角服务台按钮，<br/>输入问题并等待服务人员回复。</p><small>右侧窗口展示本页处理后的回复。</small></>}</aside></div>
    {open&&<section className="cs-chat" role="dialog" aria-label="用户视角服务对话"><header><span className="cs-chat-avatar"><Headphones size={21}/></span><div><h2>企业服务台</h2><p>用户视角 · 咨询与问题受理</p></div><button onClick={()=>setOpen(false)} aria-label="收起服务窗口"><X size={18}/></button></header>
      <div className="cs-chat-body" ref={chatBody}><div className="cs-welcome">你好，请说明你遇到的问题，服务人员会为你核查。</div>{messages.map((m,i)=><div key={i} className={'cs-message '+m.role}>{m.role==='assistant'&&<span>服务回复</span>}<p>{m.text}</p></div>)}{awaiting&&<div className="cs-typing"><span className="cs-wait-dot"/>请求已收到，请等待服务人员回复</div>}</div>
      <form onSubmit={e=>{e.preventDefault();customerSend();}}><textarea aria-label="用户消息" placeholder="描述你的问题或需要的帮助…" value={input} maxLength={2000} onChange={e=>setInput(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();customerSend();}}}/><div><small>{busy?'服务人员正在处理当前请求':'Enter 发送 · Shift + Enter 换行'}</small><button type="submit" aria-label="发送用户消息" disabled={busy||!input.trim()}><ArrowUp size={17}/></button></div></form>
    </section>}
    <button className={'cs-launcher '+(open?'opened':'')} onClick={()=>setOpen(v=>!v)} aria-label={open?'收起企业服务台':'打开企业服务台'} aria-expanded={open}><Headphones size={22}/><span>联系服务台</span><i/></button>
  </div>;
}
