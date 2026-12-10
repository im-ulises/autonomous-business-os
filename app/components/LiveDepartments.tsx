"use client";
import {useEffect,useRef,useState} from "react";
import type {AutonomousApiClient,ApiCompany,ApiDepartment,ApiLesson} from "@/lib/api-client";
type Props={api:AutonomousApiClient;workspaceId:string;companies:ApiCompany[]};
const contextFields=[["purpose","Propósito"],["agentRole","Rol operativo"],["mission","Misión"],["successCriteria","Criterios de éxito"],["toneOfVoice","Tono"],["operatingProcedure","Procedimientos"],["constraints","Restricciones"]] as const;
const categories={worked:"Funcionó",failed:"Falló",insight:"Aprendizaje",decision:"Decisión"};
export function LiveDepartments(props:Props){
  const [company,setCompany]=useState("");
  const current=props.companies.find(c=>c.id===company);
  return <section className="collab-panel"><h2>Departamentos y conocimiento</h2>
    <label>Empresa<select value={current?.id||""} onChange={e=>setCompany(e.target.value)}>
      <option value="">Selecciona empresa</option>{props.companies.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
    </select></label>
    {current&&<DepartmentDirectory key={current.id} api={props.api} workspaceId={props.workspaceId} companyId={current.id}/>}
  </section>;
}
function DepartmentDirectory({api,workspaceId,companyId}:{api:AutonomousApiClient;workspaceId:string;companyId:string}){
  const [rows,setRows]=useState<ApiDepartment[]>([]);
  const [selected,setSelected]=useState("");
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const [ready,setReady]=useState(false);
  const [reload,setReload]=useState(0);
  const mounted=useRef(false), lock=useRef(false);
  useEffect(()=>{
    let current=true;mounted.current=true;setBusy(true);setReady(false);setError("");
    void api.listDepartments(workspaceId,companyId).then(r=>{if(current){setRows(r);setReady(true);}})
      .catch(e=>{if(current){setRows([]);setError(String(e));}})
      .finally(()=>{if(current)setBusy(false);});
    return()=>{current=false;mounted.current=false;};
  },[api,workspaceId,companyId,reload]);
  async function write(fn:()=>Promise<ApiDepartment>,after?:(row:ApiDepartment)=>void){
    if(lock.current||busy||!ready)return;
    lock.current=true;setBusy(true);setError("");
    try{const row=await fn();if(mounted.current){setRows(prev=>[...prev.filter(d=>d.id!==row.id),row]);after?.(row);}}
    catch(e){if(mounted.current)setError(String(e));}
    finally{lock.current=false;if(mounted.current)setBusy(false);}
  }
  const department=rows.find(d=>d.id===selected);
  return <>
    <button className="collab-ghost" disabled={busy} onClick={()=>{if(!ready||window.confirm("Actualizar puede descartar cambios sin guardar. ¿Continuar?"))setReload(x=>x+1);}}>Actualizar departamentos</button>
    {error&&<p role="alert" className="collab-error">{error}</p>}
    {!ready?<p className="collab-muted">{busy?"Cargando…":"No disponible. Actualiza para reintentar."}</p>:<>
      <form className="collab-inline" onSubmit={e=>{e.preventDefault();const form=e.currentTarget;const name=String(new FormData(form).get("name")||"").trim();if(name)void write(()=>api.createDepartment(workspaceId,{company_id:companyId,name,data:{}}),row=>{form.reset();setSelected(row.id);});}}>
        <input name="name" required maxLength={160} placeholder="Nuevo departamento"/><button disabled={busy}>Crear</button>
      </form>
      <label>Departamento<select value={department?.id||""} disabled={busy} onChange={e=>setSelected(e.target.value)}><option value="">Selecciona departamento</option>
        {rows.map(d=><option key={d.id} value={d.id}>{d.name}</option>)}
      </select></label>
      {department&&<>
        <form key={department.id+":"+department.revision+":"+reload} className="collab-form" onSubmit={e=>{
          e.preventDefault();const form=new FormData(e.currentTarget);const name=String(form.get("name")||"").trim();if(!name)return;
          const data={...department.context};
          for(const [key] of contextFields)data[key]=String(form.get(key)||"");
          void write(()=>api.updateDepartment(workspaceId,department.id,{revision:department.revision,name,data}));
        }}>
          <p className="collab-muted">Contexto operativo · Revisión {department.revision}</p>
          <label>Nombre<input name="name" defaultValue={department.name} required maxLength={160}/></label>
          {contextFields.map(([key,label])=><label key={key}>{label}<textarea name={key} rows={3} maxLength={10000} defaultValue={typeof department.context[key]==="string"?String(department.context[key]):""}/></label>)}
          <p className="collab-muted">Los objetivos y KPIs existentes se conservan; su editor estructurado está pendiente.</p>
          <button disabled={busy}>Guardar contexto</button>
        </form>
        <Lessons key={department.id} api={api} workspaceId={workspaceId} departmentId={department.id}/>
      </>}
    </>}
  </>;
}
function Lessons({api,workspaceId,departmentId}:{api:AutonomousApiClient;workspaceId:string;departmentId:string}){
  const [rows,setRows]=useState<ApiLesson[]>([]),[ready,setReady]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(""),[reload,setReload]=useState(0);
  const mounted=useRef(false),lock=useRef(false);
  useEffect(()=>{
    let current=true;mounted.current=true;setBusy(true);setReady(false);setError("");
    void api.listLessons(workspaceId,departmentId).then(r=>{if(current){setRows(r);setReady(true);}})
      .catch(e=>{if(current){setRows([]);setError(String(e));}})
      .finally(()=>{if(current)setBusy(false);});
    return()=>{current=false;mounted.current=false;};
  },[api,workspaceId,departmentId,reload]);
  async function write(fn:()=>Promise<ApiLesson>,after?:()=>void){
    if(lock.current||busy||!ready)return;lock.current=true;setBusy(true);setError("");
    try{const row=await fn();if(mounted.current){setRows(prev=>[row,...prev.filter(l=>l.id!==row.id)].slice(0,100));after?.();}}
    catch(e){if(mounted.current)setError(String(e));}
    finally{lock.current=false;if(mounted.current)setBusy(false);}
  }
  return <div className="collab-client"><h3>Aprendizajes y decisiones</h3>
    <button className="collab-ghost" disabled={busy} onClick={()=>setReload(x=>x+1)}>Actualizar lecciones</button>
    {error&&<p role="alert" className="collab-error">{error}</p>}
    {!ready?<p>{busy?"Cargando…":"No se pudieron consultar las lecciones."}</p>:<>
      <form className="collab-form" onSubmit={e=>{
        e.preventDefault();const form=e.currentTarget,d=new FormData(form),v=(key:string)=>String(d.get(key)||"");
        const title=v("title").trim();if(!title)return;
        void write(()=>api.createLesson(workspaceId,departmentId,{title,category:v("category") as ApiLesson["category"],situation:v("situation"),outcome:v("outcome"),learning:v("learning"),evidence_url:v("evidence_url")}),()=>form.reset());
      }}>
        <label>Título<input name="title" required maxLength={200}/></label>
        <label>Categoría<select name="category">{Object.entries(categories).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
        {([["situation","Situación"],["outcome","Resultado"],["learning","Aprendizaje"]] as const).map(([k,v])=><label key={k}>{v}<textarea name={k} maxLength={20000} rows={3}/></label>)}
        <label>Evidencia<input name="evidence_url" maxLength={2048} placeholder="https://…"/></label>
        <button disabled={busy}>Registrar borrador</button>
      </form>
      {rows.map(l=><article key={l.id+":"+l.status} className="collab-client">
        <strong>{l.title}</strong><p>{categories[l.category]} · {l.status==="approved"?"Aprobada":l.status==="rejected"?"Rechazada":"Borrador"}</p>
        <p>{l.situation}</p><p>{l.outcome}</p><p>{l.learning}</p>
        {l.reviewed_at&&<p className="collab-muted">Revisión registrada: {l.reviewed_at}</p>}
        {l.status==="draft"&&<form className="collab-form" onSubmit={e=>{
          e.preventDefault();const d=new FormData(e.currentTarget);const status=String(d.get("status")) as "approved"|"rejected",evidence_url=String(d.get("evidence_url")||"");
          if(status==="approved"&&!evidence_url.startsWith("https://")){setError("La aprobación requiere evidencia HTTPS.");return;}
          if(window.confirm("Esta revisión quedará registrada y no se puede cambiar. ¿Continuar?"))void write(()=>api.reviewLesson(workspaceId,l.id,{status,evidence_url}));
        }}>
          <label>Evidencia de revisión<input name="evidence_url" defaultValue={l.evidence_url} maxLength={2048}/></label>
          <label>Decisión<select name="status"><option value="approved">Aprobar</option><option value="rejected">Rechazar</option></select></label>
          <button disabled={busy}>Registrar revisión</button>
        </form>}
      </article>)}
      {rows.length===100&&<p className="collab-muted">Mostrando hasta 100 lecciones.</p>}
    </>}
  </div>;
}
