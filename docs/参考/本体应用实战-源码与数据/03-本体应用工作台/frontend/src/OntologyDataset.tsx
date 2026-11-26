import {FileText,Network,Upload,X,Link2} from 'lucide-react';
import './ontology-dataset.css';

export function OntologyDataset({data,busy,onClose,onImport}:{data:any;busy:boolean;onClose:()=>void;onImport:()=>void}){
 const dataset=data.dataset,model=dataset.model;
 return <div className="ontology-overlay" onClick={onClose}><section className="ontology-dialog" role="dialog" aria-modal="true" aria-label="当前业务本体" onClick={e=>e.stopPropagation()}>
  <header><div><span>当前业务本体</span><h2>{dataset.title}</h2></div><button className="icon-button" aria-label="关闭本体信息" onClick={onClose}><X size={22}/></button></header>
  <div className="ontology-file"><FileText size={28}/><div><strong>{dataset.filename}</strong><span>{dataset.origin} · RDF/XML</span></div><button className="primary-button" disabled={busy} onClick={onImport}><Upload size={16}/>{busy?'正在导入':'导入 OWL'}</button></div>
  <dl className="ontology-metadata"><div><dt>文件指纹 SHA-256</dt><dd>{dataset.sha256}</dd></div><div><dt>业务快照</dt><dd>{data.snapshot||'文件未提供'}</dd></div></dl>
  <div className="ontology-counts"><span><b>{model.classes.length}</b>种类型</span><span><b>{model.object_properties.length}</b>种关系</span><span><b>{model.data_properties.length}</b>种数据属性</span><span><b>{data.stats.individuals.toLocaleString()}</b>个实例</span></div>
  <h3><Network size={17}/>本体中定义的业务类型</h3><div className="ontology-classes">{model.classes.map((c:any)=><div key={c.id} title={c.id}><strong>{c.label}</strong><span>{c.instances.toLocaleString()} 个实例</span></div>)}</div>
  <h3><Link2 size={17}/>本体中定义的关系</h3><div className="ontology-relations">{model.object_properties.map((p:any)=><div key={p.id} title={p.id}><span>{p.domain.join('、')||'未声明定义域'}</span><b>{p.label}</b><span>{p.range.join('、')||'未声明值域'}</span></div>)}</div>
  <p className="ontology-import-note">导入会替换当前本体，并清空上一次查询结果。支持当前客户订单业务模型的 RDF/XML .owl 文件；业务规范 PDF 独立保留。</p>
 </section></div>;
}
