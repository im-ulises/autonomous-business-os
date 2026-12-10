"use client";
import {useEffect,useRef,useState} from "react";
import type {AutonomousApiClient,ApiCompany,ApiClient,ApiSoftware,ApiSoftwareInput,ApiSoftwarePhaseInput,ApiSoftwareMilestoneInput,ApiSoftwareReview} from "@/lib/api-client";
type Props={api:AutonomousApiClient;workspaceId:string;companies:ApiCompany[];clients:ApiClient[]};
const statuses={planning:"Planeación",building:"Construcción",at_risk:"En riesgo",paused:"Pausado",delivered:"Entregado (estado operativo)"};
const levels={implemented:"Implementado",staging:"Validado en staging",accepted:"Aceptación humana"};
const newMilestone=():ApiSoftwareMilestoneInput=>({title:"",deliverable:"",due_date:null,done:false});
const newPhase=():ApiSoftwarePhaseInput=>({title:"",description:"",status:"pending",milestones:[]});
export function LiveSoftware(props:Props){
  const [company,setCompany]=useState("");
  const current=props.companies.find(c=>c.id===company);
  return <section className="collab-panel"><h2>Software y roadmaps</h2>
    <label>Empresa<select value={current?.id||""} onChange={e=>setCompany(e.target.value)}><option value="">Selecciona empresa</option>{props.companies.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
    {current&&<Portfolio key={current.id} {...props} companyId={current.id}/>}
  </section>;
}
function Portfolio({api,workspaceId,companyId,clients}:Props&{companyId:string}){
  const [rows,setRows]=useState<ApiSoftware[]>([]),[selected,setSelected]=useState("");
  const [ready,setReady]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(""),[reload,setReload]=useState(0);
  const mounted=useRef(false),lock=useRef(false);
  useEffect(()=>{
    let active=true;mounted.current=true;setReady(false);setBusy(true);setError("");
    void api.listSoftwareProducts(workspaceId,companyId).then(r=>{if(active){setRows(r);setReady(true);}})
      .catch(e=>{if(active){setRows([]);setError(String(e));}}).finally(()=>{if(active)setBusy(false);});
    return()=>{active=false;mounted.current=false;};
  },[api,workspaceId,companyId,reload]);
  async function write<T>(fn:()=>Promise<T>,after:(r:T)=>void){
    if(lock.current||busy||!ready)return;lock.current=true;setBusy(true);setError("");
    try{const value=await fn();if(mounted.current)after(value);}
    catch(e){if(mounted.current)setError(String(e));}
    finally{lock.current=false;if(mounted.current)setBusy(false);}
  }
  const product=rows.find(p=>p.id===selected);
  return <>
    <button className="collab-ghost" disabled={busy} onClick={()=>{if(!ready||window.confirm("Actualizar puede descartar cambios sin guardar. ¿Continuar?"))setReload(n=>n+1);}}>Actualizar portafolio</button>
    {error&&<p role="alert" className="collab-error">{error}</p>}
    {!ready?<p>{busy?"Cargando…":"No disponible. Actualiza para reintentar."}</p>:<>
      <label>Producto<select value={product?.id||""} disabled={busy} onChange={e=>setSelected(e.target.value)}><option value="">Nuevo proyecto de software</option>{rows.map(p=><option key={p.id} value={p.id}>{p.name} · {statuses[p.status]}</option>)}</select></label>
      {rows.length===50&&<p>Mostrando los 50 productos más recientes.</p>}
      {!product?<SoftwareForm key={reload} companyId={companyId} clients={clients.filter(c=>c.company_id===companyId)} busy={busy} onSave={p=>void write(()=>api.createSoftware(workspaceId,p),row=>{setRows(prev=>[row,...prev.filter(x=>x.id!==row.id)].slice(0,50));setSelected(row.id);})}/>:<>
        <h3>{product.name}</h3><p>{product.description}</p><p>{statuses[product.status]} · Responsable: {product.owner||"Sin definir"}</p>
        <p>Stack: {product.stack||"Sin definir"} · Entrega: {product.target_date||"Sin fecha"}</p>
        <p>Repositorio: {product.repo_url||"Sin vínculo"}</p><p>Próxima acción: {product.next_action||"Sin definir"}</p>
        {product.phases.map(phase=><article key={phase.id} className="collab-client"><h3>{phase.title}</h3><p>{phase.description}</p>
          <p>{phase.milestones.filter(m=>m.done).length}/{phase.milestones.length} milestones marcados como terminados</p>
          {phase.milestones.map(m=><div key={m.id} className="collab-client">
            <label><input type="checkbox" checked={m.done} disabled={busy} onChange={e=>{const done=e.target.checked;void write(()=>api.setMilestoneProgress(workspaceId,m.id,done),saved=>setRows(prev=>prev.map(p=>p.id===product.id?{...p,phases:p.phases.map(ph=>ph.id===phase.id?{...ph,milestones:ph.milestones.map(x=>x.id===m.id?{...x,done:saved.done}:x)}:ph)}:p)));}}/> {m.title}</label>
            <p>{m.deliverable} · {m.due_date||"Sin fecha"}</p>
            {!m.reviews.length?<p>Sin revisión humana registrada.</p>:m.reviews.map(r=><div key={r.id}><strong>{levels[r.level]}</strong><p>{r.summary}</p><p>Evidencia: {r.evidence_url}</p><small>{r.reviewed_at}</small></div>)}
            <form className="collab-form" onSubmit={e=>{
              e.preventDefault();const form=e.currentTarget,d=new FormData(form);
              if(!window.confirm("¿Registrar esta revisión humana de forma permanente?"))return;
              void write(()=>api.reviewSoftwareMilestone(workspaceId,m.id,{level:String(d.get("level")) as ApiSoftwareReview["level"],summary:String(d.get("summary")||""),evidence_url:String(d.get("evidence_url")||"")}),r=>{setRows(prev=>prev.map(p=>p.id===product.id?{...p,phases:p.phases.map(ph=>ph.id===phase.id?{...ph,milestones:ph.milestones.map(x=>x.id===m.id?{...x,reviews:[...x.reviews,r]}:x)}:ph)}:p));form.reset();});
            }}>
              <label>Tipo de revisión<select name="level">{Object.entries(levels).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
              <label>Evidencia HTTPS<input name="evidence_url" type="url" required maxLength={2048}/></label>
              <label>Resumen<textarea name="summary" required maxLength={20000}/></label>
              <button disabled={busy}>Registrar revisión</button>
            </form>
          </div>)}
        </article>)}
        <p className="collab-muted">La edición estructural de roadmaps existentes aún no está conectada. Marcar un milestone como terminado no representa aceptación.</p>
      </>}
    </>}
  </>;
}
function SoftwareForm({companyId,clients,busy,onSave}:{companyId:string;clients:ApiClient[];busy:boolean;onSave:(p:ApiSoftwareInput)=>void}){
  const [phases,setPhases]=useState<ApiSoftwarePhaseInput[]>([]);
  function patchPhase(index:number,patch:Partial<ApiSoftwarePhaseInput>){setPhases(prev=>prev.map((p,i)=>i===index?{...p,...patch}:p));}
  function patchMilestone(index:number,j:number,patch:Partial<ApiSoftwareMilestoneInput>){setPhases(prev=>prev.map((p,i)=>i===index?{...p,milestones:p.milestones.map((m,k)=>j===k?{...m,...patch}:m)}:p));}
  return <form className="collab-form" onSubmit={e=>{
    e.preventDefault();const d=new FormData(e.currentTarget),v=(k:string)=>String(d.get(k)||"");
    if(!v("name").trim())return;
    onSave({company_id:companyId,client_id:v("client_id")||null,name:v("name").trim(),description:v("description"),owner:v("owner"),stack:v("stack"),repo_url:v("repo_url"),spec_url:v("spec_url"),start_date:v("start_date")||null,target_date:v("target_date")||null,status:v("status") as ApiSoftwareInput["status"],next_action:v("next_action"),notes:v("notes"),phases});
  }}>
    <label>Nombre<input name="name" required maxLength={200}/></label>
    <label>Cliente<select name="client_id"><option value="">Sin cliente</option>{clients.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
    <label>Estado<select name="status">{Object.entries(statuses).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
    {([["owner","Responsable",160],["stack","Stack",2000],["repo_url","Repositorio",2048],["spec_url","Especificación",2048]] as const).map(([k,v,n])=><label key={k}>{v}<input name={k} maxLength={n}/></label>)}
    <label>Inicio<input name="start_date" type="date"/></label><label>Entrega<input name="target_date" type="date"/></label>
    {([["description","Descripción",20000],["next_action","Próxima acción",10000],["notes","Notas",10000]] as const).map(([k,v,n])=><label key={k}>{v}<textarea name={k} maxLength={n}/></label>)}
    <h3>Roadmap inicial</h3>
    {phases.map((p,i)=><div key={i} className="collab-client">
      <label>Fase {i+1}<input required maxLength={200} value={p.title} onChange={e=>patchPhase(i,{title:e.target.value})}/></label>
      <label>Descripción<textarea maxLength={10000} value={p.description} onChange={e=>patchPhase(i,{description:e.target.value})}/></label>
      <label>Estado<select value={p.status} onChange={e=>patchPhase(i,{status:e.target.value as ApiSoftwarePhaseInput["status"]})}>{["pending","active","review","blocked","done"].map(s=><option key={s}>{s}</option>)}</select></label>
      {p.milestones.map((m,j)=><div className="collab-client" key={j}><label>Milestone<input required maxLength={200} value={m.title} onChange={e=>patchMilestone(i,j,{title:e.target.value})}/></label>
        <label>Entregable<textarea maxLength={10000} value={m.deliverable} onChange={e=>patchMilestone(i,j,{deliverable:e.target.value})}/></label>
        <label>Fecha<input type="date" value={m.due_date||""} onChange={e=>patchMilestone(i,j,{due_date:e.target.value||null})}/></label>
        <button type="button" disabled={busy} onClick={()=>patchPhase(i,{milestones:p.milestones.filter((_,k)=>k!==j)})}>Quitar milestone</button>
      </div>)}
      <button type="button" disabled={busy||p.milestones.length>=200||phases.reduce((n,x)=>n+x.milestones.length,0)>=1500} onClick={()=>patchPhase(i,{milestones:[...p.milestones,newMilestone()]})}>Agregar milestone</button>
      <button type="button" disabled={busy} onClick={()=>setPhases(prev=>prev.filter((_,j)=>j!==i))}>Quitar fase</button>
    </div>)}
    <button type="button" disabled={busy||phases.length>=100} onClick={()=>setPhases(prev=>[...prev,newPhase()])}>Agregar fase</button>
    <button disabled={busy}>Crear producto y roadmap</button>
  </form>;
}
