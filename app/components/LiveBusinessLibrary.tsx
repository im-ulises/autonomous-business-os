"use client";
import {useEffect,useRef,useState} from "react";
import type {AutonomousApiClient,ApiDocument,ApiBrandSheet,ApiCompany,ApiClient,ApiProject} from "@/lib/api-client";

type Props = {api:AutonomousApiClient; workspaceId:string; companies:ApiCompany[]; clients:ApiClient[]; projects:ApiProject[]};
const fields = [
  ["primaryFont","Tipografía principal"],["secondaryFont","Tipografía secundaria"],
  ["toneOfVoice","Tono de comunicación"],["dos","Usos permitidos"],["donts","Evitar"],
  ["notes","Notas"],["guidelineUrl","Referencia al manual"]
] as const;

export function LiveBusinessLibrary(props:Props) {
  const [company,setCompany]=useState("");
  const current=props.companies.find(c=>c.id===company);
  return <section className="collab-panel">
    <h2>Documentos y Brand Sheets</h2>
    <label>Empresa<select value={current?.id||""} onChange={e=>setCompany(e.target.value)}>
      <option value="">Selecciona empresa</option>
      {props.companies.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
    </select></label>
    {current && <CompanyLibrary key={current.id} {...props} company={current}/>}
  </section>;
}

function CompanyLibrary({api,workspaceId,company,clients,projects}:Props & {company:ApiCompany}) {
  const [docs,setDocs]=useState<ApiDocument[]>([]);
  const [brands,setBrands]=useState<ApiBrandSheet[]>([]);
  const [ready,setReady]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const mounted=useRef(false);
  const lock=useRef(false);
  const generation=useRef(0);
  const [reload,setReload]=useState(0);
  async function load() {
    const request=++generation.current;
    const rows=await Promise.all([api.listDocuments(workspaceId,company.id),api.listBrandSheets(workspaceId,company.id)]);
    if(mounted.current && request===generation.current){setDocs(rows[0]);setBrands(rows[1]);setReady(true);}
  }
  useEffect(()=>{
    mounted.current=true;
    setReady(false);setBusy(true);setError("");
    const request=generation.current+1;
    void load().catch(e=>{if(mounted.current&&request===generation.current){setError(String(e));setReady(false);}}).finally(()=>{
      if(mounted.current&&request===generation.current)setBusy(false);
    });
    return ()=>{mounted.current=false;generation.current++;};
  },[api,workspaceId,company.id,reload]);
  async function write(action:()=>Promise<unknown>,after?:()=>void) {
    if(lock.current||busy||!ready||!mounted.current)return;
    lock.current=true;setBusy(true);setError("");
    try {
      await action();
      if(!mounted.current)return;
      after?.();
      // A successful write followed by a failed read is not a failed write.
      // Hide stale editors until the user explicitly reloads.
      try{await load();}catch{if(mounted.current){setReady(false);setError("Cambio guardado; no se pudo actualizar la lista. Recarga desde servidor.");}}
    }catch(e){if(mounted.current)setError(String(e));}
    finally{lock.current=false;if(mounted.current)setBusy(false);}
  }
  return <>
    <button className="collab-ghost" disabled={busy} onClick={()=>{
      if(ready&&!window.confirm("Actualizar desde servidor puede descartar cambios sin guardar. ¿Continuar?"))return;
      setReload(v=>v+1);
    }}>Actualizar biblioteca</button>
    {error&&<p role="alert" className="collab-error">{error}</p>}
    {!ready ? <p className="collab-muted">{busy?"Cargando biblioteca…":"Biblioteca no disponible. Actualiza para intentar de nuevo."}</p> : <>
      <h3>Documentos</h3>
      <form className="collab-form" onSubmit={e=>{
        e.preventDefault();const form=e.currentTarget;const data=new FormData(form);
        const title=String(data.get("title")||"").trim();if(!title)return;
        void write(()=>api.createDocument(workspaceId,{company_id:company.id,title,
          markdown:String(data.get("markdown")||""),project_id:String(data.get("project_id")||"")||null}),()=>form.reset());
      }}>
        <label>Título<input name="title" required maxLength={200}/></label>
        <label>Proyecto opcional<select name="project_id"><option value="">Documento de empresa</option>
          {projects.filter(p=>p.company_id===company.id&&!p.archived_at).map(p=><option key={p.id} value={p.id}>{p.name}</option>)}
        </select></label>
        <label>Markdown<textarea name="markdown" rows={6} maxLength={250000}/></label>
        <button disabled={busy}>Crear documento</button>
      </form>
      {docs.map(d=><form className="collab-form collab-client" key={d.id+":"+d.revision+":"+reload} onSubmit={e=>{
        e.preventDefault();const data=new FormData(e.currentTarget);const title=String(data.get("title")||"").trim();
        if(!title)return;const markdown=String(data.get("markdown")||"");
        if(title===d.title&&markdown===d.markdown)return;
        void write(()=>api.updateDocument(workspaceId,d.id,{revision:d.revision,title,markdown}));
      }}>
        <p className="collab-muted">Revisión {d.revision} · {projects.find(p=>p.id===d.project_id)?.name||"Empresa / proyecto no visible"}</p>
        <label>Título<input name="title" required maxLength={200} defaultValue={d.title}/></label>
        <label>Markdown<textarea name="markdown" rows={7} maxLength={250000} defaultValue={d.markdown}/></label>
        <button disabled={busy}>Guardar documento</button>
      </form>)}
      <h3>Brand Sheets</h3>
      <p>Guías de identidad de empresa y clientes. Las aprobaciones oficiales y el editor visual de logos y colores aún no están conectados.</p>
      <form className="collab-form" onSubmit={e=>{
        e.preventDefault();const form=e.currentTarget;const data=new FormData(form);
        const name=String(data.get("name")||"").trim();if(!name)return;
        void write(()=>api.createBrandSheet(workspaceId,{company_id:company.id,client_id:String(data.get("client_id")||"")||null,name,data:{}}),()=>form.reset());
      }}>
        <label>Nombre<input name="name" required maxLength={160}/></label>
        <label>Identidad<select name="client_id"><option value="">Empresa</option>
          {clients.filter(c=>c.company_id===company.id).map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
        </select></label>
        <button disabled={busy}>Crear guía</button>
      </form>
      {brands.map(b=><form className="collab-form collab-client" key={b.id+":"+b.revision+":"+reload} onSubmit={e=>{
        e.preventDefault();const data=new FormData(e.currentTarget);const name=String(data.get("name")||"").trim();if(!name)return;
        const guide={...b.guide};
        for(const [key] of fields)guide[key]=String(data.get(key)||"");
        void write(()=>api.updateBrandSheet(workspaceId,b.id,{revision:b.revision,name,data:guide}));
      }}>
        <p className="collab-muted">Revisión {b.revision} · {b.client_id?clients.find(c=>c.id===b.client_id)?.name||"Cliente no visible":"Identidad de empresa"}</p>
        <label>Nombre<input name="name" required maxLength={160} defaultValue={b.title}/></label>
        {fields.map(([key,label])=><label key={key}>{label}<textarea name={key} rows={2} maxLength={10000} defaultValue={typeof b.guide[key]==="string"?String(b.guide[key]):""}/></label>)}
        <p className="collab-muted">{Array.isArray(b.guide.colors)?b.guide.colors.length:0} colores y {Array.isArray(b.guide.logos)?b.guide.logos.length:0} logos conservados en los datos existentes.</p>
        <button disabled={busy}>Guardar guía</button>
      </form>)}
    </>}
  </>;
}
