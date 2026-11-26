import {useEffect,useRef,useState} from 'react';
import {ArrowRight,Check,ChevronDown,FileText,Loader2,MessageSquareText,Pause,PenLine,ShieldCheck,UserRoundCheck} from 'lucide-react';
import './human-review.css';

export function HumanReviewCard({review,submitting,focus,onDecision,onPdf}:{review:any;submitting:boolean;focus:number;onDecision:(action:'continue'|'revise'|'stop',note:string)=>void;onPdf:(hit:any)=>void}){
  const [action,setAction]=useState<'continue'|'revise'>('continue'),[note,setNote]=useState('');
  const card=useRef<HTMLElement>(null);
  useEffect(()=>{const frame=requestAnimationFrame(()=>{const parent=card.current?.closest('.cs-trace-scroll');if(parent&&card.current)parent.scrollTop+=card.current.getBoundingClientRect().top-parent.getBoundingClientRect().top-8;});return()=>cancelAnimationFrame(frame);},[review.review_id,focus]);
  return <section className="human-review" ref={card} aria-label="等待人工审核">
    <header><span className="hr-avatar"><UserRoundCheck size={24}/></span><div><span className="hr-eyebrow">HUMAN IN THE LOOP</span><h3>{review.title}</h3></div><span className="hr-state"><Pause size={10} fill="currentColor"/>等待人工审核</span></header>
    <div className="hr-body"><div className="hr-reasons">{review.reasons.map((reason:any)=><div key={reason.code}><b>{reason.title}</b><p>{reason.detail}</p></div>)}</div>
      <div className="hr-evidence"><article className="hr-statement"><span><MessageSquareText size={13}/>用户陈述</span><p>“{review.request}”</p><small>待核对的收货情况</small></article><article className="hr-record"><span><FileText size={13}/>系统记录</span>{review.evidence.map((item:any)=><div key={item.parcel}><b>{item.product||item.parcel}<i>{item.status}</i></b><p>{item.receipt||'没有可确认本人收货的回执'}</p><small>{item.waybill||'运单未记录'} · {item.time?.replaceAll('T',' ')||'事件时间未记录'}</small></div>)}</article></div>
      <div className="hr-recommendation"><ShieldCheck size={18}/><div><b>建议的处理方向</b><p>{review.recommendation}</p></div></div>
      <div className="hr-rule">{review.rule&&<button onClick={()=>onPdf(review.rule)}><FileText size={12}/>{review.rule.document} · 第 {review.rule.page} 页<ArrowRight size={12}/></button>}<small>数据快照 {review.snapshot?.replace('T',' ')||'时间未提供'}</small></div>
      {review.rule&&<details className="hr-rule-text"><summary>查看本次条款依据<ChevronDown size={12}/></summary><p>{review.rule.text}</p></details>}
      <fieldset disabled={submitting}><legend>你的处理决定</legend><div className="hr-options">
        <label className={action==='continue'?'selected':''}><input type="radio" name={'review-'+review.review_id} value="continue" checked={action==='continue'} onChange={()=>setAction('continue')}/><span className="hr-radio">{action==='continue'&&<Check size={10}/>}</span><span><b>按建议继续</b><small>保留事实边界，生成回复</small></span></label>
        <label className={action==='revise'?'selected':''}><input type="radio" name={'review-'+review.review_id} value="revise" checked={action==='revise'} onChange={()=>setAction('revise')}/><span className="hr-radio">{action==='revise'&&<Check size={10}/>}</span><span><b>补充处理意见</b><small>让 Agent 按你的意见继续</small></span></label>
      </div><label className="hr-note-label"><PenLine size={12}/>{action==='revise'?'处理意见（必填）':'审核备注（选填）'}<textarea aria-label="人工审核意见" placeholder="例如：请先询问用户是否向物业核实，暂不承诺退款或补发。" maxLength={1000} value={note} onChange={e=>setNote(e.target.value)}/></label></fieldset>
    </div><footer><button className="hr-stop" disabled={submitting} onClick={()=>onDecision('stop',note)}>终止本次处理</button><button className="hr-continue" disabled={submitting||(action==='revise'&&!note.trim())} onClick={()=>onDecision(action,note)}>{submitting?<Loader2 size={14} className="spin"/>:<UserRoundCheck size={14}/>} {action==='revise'?'提交意见并继续':'确认并继续'}<ArrowRight size={14}/></button></footer>
    <p className="hr-boundary">确认后继续本次任务，审核意见不会改写原始业务记录。</p>
  </section>;
}
