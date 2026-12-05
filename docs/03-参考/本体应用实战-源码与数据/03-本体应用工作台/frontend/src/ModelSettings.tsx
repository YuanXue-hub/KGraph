import {useEffect,useState} from 'react';
import {Settings2,KeyRound,MessagesSquare,ScanSearch,Save,Loader2,CheckCircle2,AlertCircle,PlugZap} from 'lucide-react';
import './model-settings.css';

type Settings={base_url:string;chat_model:string;embedding_model:string;api_key_configured:boolean;embedding_dimensions:number};
async function request(path:string,body?:unknown){
 const response=await fetch('/api/settings/models'+path,body===undefined?undefined:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 const data=await response.json();if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'配置未保存，请检查填写内容');return data;
}
export function ModelSettings({onSaved,onBusy}:{onSaved:(data:Settings)=>void;onBusy:(busy:boolean)=>void}){
 const [saved,setSaved]=useState<Settings|null>(null),[form,setForm]=useState({base_url:'',chat_model:'',embedding_model:''});
 const [key,setKey]=useState(''),[clearKey,setClearKey]=useState(false),[busy,setBusy]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState(''),[checks,setChecks]=useState<any>(null);
 useEffect(()=>{request('').then(data=>{setSaved(data);setForm(data);}).catch(e=>setError(e.message));},[]);
 const dirty=!!key||clearKey||!!saved&&(['base_url','chat_model','embedding_model'] as const).some(k=>form[k]!==saved[k]);
 const change=(field:keyof typeof form,value:string)=>{setForm({...form,[field]:value});setNotice('');setChecks(null);};
 async function act(kind:'save'|'test'){
  setBusy(kind);onBusy(true);setError('');setNotice('');setChecks(null);
  try{
   if(kind==='save'){
    const data=await request('',{base_url:form.base_url,chat_model:form.chat_model,embedding_model:form.embedding_model,api_key:key||null,clear_api_key:clearKey});
    setSaved(data);setForm(data);setKey('');setClearKey(false);onSaved(data);
    setNotice(data.api_key_configured?'配置已生效，可返回 Agent 核查或语义检索使用。':clearKey?'API Key 已清除；结构化查询与关系遍历仍可使用。':'模型配置已保存，填写 API Key 后可使用在线功能。');
   }else{setChecks(await request('/test',{}));}
  }catch(e:any){setError(e.message);}finally{setBusy('');onBusy(false);}
 }
 return <section className="model-settings-page">
  <div className="settings-heading"><span><Settings2 size={26}/></span><div><h1>模型接口设置</h1><p>为 Agent 问答、语义检索和知识库检索连接在线模型。</p></div><b className={saved?.api_key_configured?'configured':''}>{saved?.api_key_configured?'API Key 已配置':'等待配置 API Key'}</b></div>
  <form onSubmit={e=>{e.preventDefault();void act('save');}}>
   <section className="settings-section"><h2><PlugZap size={20}/>连接模型服务</h2><p>使用 OpenRouter 或兼容 OpenAI 的接口。</p>
    <label>接口地址 <span>Base URL</span><input aria-label="模型接口地址" type="url" required placeholder="https://openrouter.ai/api/v1" value={form.base_url} onChange={e=>change('base_url',e.target.value)} disabled={!!busy||!saved}/></label>
    <label>API Key <span><KeyRound size={12}/>仅在当前后端进程中使用</span><input aria-label="模型 API Key" type="password" autoComplete="new-password" spellCheck={false} placeholder={saved?.api_key_configured?'已配置；留空保留当前 Key':'粘贴服务商提供的 API Key'} value={key} onChange={e=>{setKey(e.target.value);setClearKey(false);setNotice('');}} disabled={!!busy||!saved}/></label>
    {saved?.api_key_configured&&<label className="clear-key"><input type="checkbox" checked={clearKey} onChange={e=>{setClearKey(e.target.checked);setKey('');setNotice('');}} disabled={!!busy}/>清除当前 API Key</label>}
   </section>
   <div className="model-settings-grid"><section className="settings-section"><h2><MessagesSquare size={20}/>问答模型</h2><p>用于 Agent 理解任务、选择工具和组织回答。</p><label>模型名称<input aria-label="问答模型名称" required value={form.chat_model} placeholder="openai/gpt-4.1-mini" onChange={e=>change('chat_model',e.target.value)} disabled={!!busy||!saved}/></label><small>Agent 需要模型支持工具调用（Tool Calling）。</small></section>
   <section className="settings-section"><h2><ScanSearch size={20}/>向量模型</h2><p>用于语义候选召回与业务文档检索。</p><label>模型名称<input aria-label="向量模型名称" required value={form.embedding_model} placeholder="openai/text-embedding-3-small" onChange={e=>change('embedding_model',e.target.value)} disabled={!!busy||!saved}/></label><small>当前索引使用 512 维；更换模型后按新配置构建向量。</small></section></div>
   {error&&<div role="alert" className="settings-error"><AlertCircle size={17}/>{error}</div>}
   {notice&&<div role="status" className="settings-notice"><CheckCircle2 size={17}/>{notice}</div>}
   {checks&&<div className="connection-checks">{(['chat','embedding'] as const).map(kind=><div key={kind} className={checks[kind].ok?'ok':'failed'}>{checks[kind].ok?<CheckCircle2 size={18}/>:<AlertCircle size={18}/>}<strong>{kind==='chat'?'问答模型':'向量模型'}</strong><span>{checks[kind].message}</span></div>)}<small>连接检查验证接口响应；Agent 的工具调用效果请在实际任务中核对。</small></div>}
   <div className="settings-actions"><button className="primary-button" type="submit" disabled={!!busy||!saved}>{busy==='save'?<Loader2 size={16} className="spin"/>:<Save size={16}/>}保存配置</button><button className="test-model-button" type="button" disabled={!!busy||!saved?.api_key_configured||dirty} onClick={()=>void act('test')}>{busy==='test'?<Loader2 size={16} className="spin"/>:<PlugZap size={16}/>}验证接口</button><span>{dirty?'先保存配置，再验证接口。':'验证接口会发送少量问答和向量请求，可能产生费用。'}</span></div>
   <p className="settings-storage-note">接口地址和模型名称保存在本机。API Key 不写入文件或浏览器存储，后端重启后需重新填写；保存配置本身不调用模型。</p>
  </form>
 </section>;
}
