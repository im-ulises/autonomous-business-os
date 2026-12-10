"use client";
import {useEffect,useRef,useState} from "react";
import type {AutonomousApiClient,ApiCompany,ApiClient,ApiQuote,ApiQuoteInput,ApiQuoteTemplate,ApiQuoteLine} from "@/lib/api-client";
type Props={api:AutonomousApiClient;workspaceId:string;companies:ApiCompany[];clients:ApiClient[]};
const emptyLine=():ApiQuoteLine=>({description:"",details:"",quantity:"1",unit:"",unit_price:"0"});
const contentFields=[["introduction","Introducción"],["scope","Alcance"],["deliverables","Entregables"],["timeline","Calendario"],["terms","Condiciones"],["exclusions","Exclusiones"],["notes","Notas"]] as const;
export function LiveQuotes(props:Props){
  const [company,setCompany]=useState("");
  const selected=props.companies.find(c=>c.id===company);
  return <section className="collab-panel"><h2>Cotizador</h2>
    <label>Empresa<select value={selected?.id||""} onChange={e=>setCompany(e.target.value)}><option value="">Selecciona empresa</option>{props.companies.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
    {selected&&<Quotes key={selected.id} {...props} companyId={selected.id}/>}
  </section>;
}
function Quotes({api,workspaceId,companyId,clients}:Props&{companyId:string}){
  const [rows,setRows]=useState<ApiQuote[]>([]),[templates,setTemplates]=useState<ApiQuoteTemplate[]>([]);
  const [ready,setReady]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(""),[reload,setReload]=useState(0);
  const [selected,setSelected]=useState("");
  const mounted=useRef(false),lock=useRef(false);
  useEffect(()=>{
    let active=true;mounted.current=true;setReady(false);setBusy(true);setError("");
    void Promise.all([api.listQuotes(workspaceId,companyId),api.listQuoteTemplates(workspaceId,companyId)])
      .then(([q,t])=>{if(active){setRows(q);setTemplates(t);setReady(true);}})
      .catch(e=>{if(active)setError(String(e));}).finally(()=>{if(active)setBusy(false);});
    return()=>{active=false;mounted.current=false;};
  },[api,workspaceId,companyId,reload]);
  async function write<T>(fn:()=>Promise<T>,after:(result:T)=>void){
    if(lock.current||busy||!ready)return;lock.current=true;setBusy(true);setError("");
    try{const value=await fn();if(mounted.current)after(value);}
    catch(e){if(mounted.current)setError(String(e));}
    finally{lock.current=false;if(mounted.current)setBusy(false);}
  }
  const quote=rows.find(q=>q.id===selected);
  const saved=(row:ApiQuote)=>{setRows(prev=>[row,...prev.filter(q=>q.id!==row.id)].slice(0,50));setSelected(row.id);};
  return <>
    <button disabled={busy} className="collab-ghost" onClick={()=>{if(!ready||window.confirm("Actualizar descarta cambios sin guardar. ¿Continuar?"))setReload(n=>n+1);}}>Actualizar cotizaciones</button>
    {error&&<p role="alert" className="collab-error">{error}</p>}
    {!ready?<p>{busy?"Cargando…":"No disponible. Actualiza para reintentar."}</p>:<>
      <details><summary>Crear plantilla</summary>
        <form className="collab-form" onSubmit={e=>{e.preventDefault();const form=e.currentTarget,d=new FormData(form);
          void write(()=>api.createQuoteTemplate(workspaceId,{company_id:companyId,name:String(d.get("name")||"").trim(),layout:String(d.get("layout")) as "editorial"|"classic",default_currency:String(d.get("currency")) as "MXN"|"USD",default_tax_percent:String(d.get("tax")),default_deposit_percent:String(d.get("deposit"))}),t=>{setTemplates(prev=>[t,...prev].slice(0,100));form.reset();});
        }}>
          <label>Nombre<input name="name" required maxLength={160}/></label>
          <label>Estilo<select name="layout"><option value="editorial">Editorial</option><option value="classic">Clásico</option></select></label>
          <label>Moneda<select name="currency"><option>MXN</option><option>USD</option></select></label>
          <label>Impuesto %<input name="tax" type="number" min="0" max="100" step=".001" defaultValue="0" required/></label>
          <label>Anticipo %<input name="deposit" type="number" min="0" max="100" step=".001" defaultValue="0" required/></label>
          <button disabled={busy}>Guardar plantilla</button>
        </form>
      </details>
      <label>Cotización<select value={selected} disabled={busy} onChange={e=>setSelected(e.target.value)}><option value="">Nueva cotización</option>{rows.map(q=><option key={q.id} value={q.id}>{q.quote_number||"Sin folio"} · {q.title} · {q.status}</option>)}</select></label>
      {rows.length===50&&<p>Mostrando las 50 cotizaciones más recientes.</p>}
      {quote&&<div><p>Revisión {quote.revision} · {quote.status}</p>
        <p>Subtotal: {quote.subtotal} {quote.currency} · Impuestos: {quote.tax_amount} · Total: <strong>{quote.total} {quote.currency}</strong></p>
      </div>}
      {(!quote||quote.status==="draft")&&<QuoteForm key={(quote?.id||"new")+":"+(quote?.revision||0)+":"+reload} quote={quote} companyId={companyId} clients={clients.filter(c=>c.company_id===companyId)} templates={templates} busy={busy} onSave={payload=>void write(()=>quote?api.updateQuote(workspaceId,quote.id,{...payload,revision:quote.revision}):api.createQuote(workspaceId,payload),saved)}/>}
      {quote?.status==="draft"&&quote.items.length>0&&<form className="collab-form collab-client" onSubmit={e=>{
        e.preventDefault();const d=new FormData(e.currentTarget);
        if(window.confirm("¿Aprobar la revisión guardada? No se enviará al cliente y no podrá editarse después. Los cambios sin guardar no se incluyen."))
          void write(()=>api.approveQuote(workspaceId,quote.id,{revision:quote.revision,evidence_url:String(d.get("evidence")||""),summary:String(d.get("summary")||"")}),()=>setReload(n=>n+1));
      }}><h3>Aprobación interna</h3><label>Evidencia HTTPS<input name="evidence" required type="url" maxLength={2048}/></label><label>Resumen<textarea name="summary" required maxLength={20000}/></label><button disabled={busy}>Aprobar revisión guardada</button></form>}
      {quote&&quote.status!=="draft"&&<><p>Cotización no editable.</p>{quote.items.map(i=><p key={i.id}>{i.description} · {i.quantity} × {i.unit_price} {quote.currency}</p>)}</>}
      <p className="collab-muted">Aprobación interna, no firma ni envío al cliente. Exportación PDF y editor de diseño pendientes.</p>
    </>}
  </>;
}
function QuoteForm({quote,companyId,clients,templates,busy,onSave}:{quote?:ApiQuote;companyId:string;clients:ApiClient[];templates:ApiQuoteTemplate[];busy:boolean;onSave:(value:ApiQuoteInput)=>void}){
  const [items,setItems]=useState<ApiQuoteLine[]>(()=>quote?.items.length?quote.items.map(i=>({description:i.description,details:i.details,quantity:String(i.quantity),unit:i.unit,unit_price:String(i.unit_price)})):[emptyLine()]);
  const [template,setTemplate]=useState(quote?.template_id||"");
  const [currency,setCurrency]=useState<"MXN"|"USD">(quote?.currency||"MXN");
  const [tax,setTax]=useState(String(quote?.tax_percent??0)),[deposit,setDeposit]=useState(String(quote?.deposit_percent??0));
  return <form className="collab-form" onSubmit={e=>{
    e.preventDefault();const d=new FormData(e.currentTarget),v=(k:string)=>String(d.get(k)||"");
    const client_id=v("client_id")||null,client=clients.find(c=>c.id===client_id);
    onSave({company_id:companyId,client_id,template_id:template||null,quote_number:v("quote_number").trim(),title:v("title").trim(),
      client_name:client?.name||v("client_name"),client_contact:client?.contact_name||v("client_contact"),
      issue_date:v("issue_date")||null,valid_until:v("valid_until")||null,currency,tax_percent:tax,deposit_percent:deposit,items,
      introduction:v("introduction"),scope:v("scope"),deliverables:v("deliverables"),timeline:v("timeline"),terms:v("terms"),exclusions:v("exclusions"),notes:v("notes")});
  }}>
    <label>Plantilla<select value={template} disabled={!!quote||busy} onChange={e=>{setTemplate(e.target.value);const t=templates.find(x=>x.id===e.target.value);if(t){setCurrency(t.default_currency);setTax(String(t.default_tax_percent));setDeposit(String(t.default_deposit_percent));}}}>
      <option value="">Sin plantilla</option>{template&&!templates.some(t=>t.id===template)&&<option value={template}>Plantilla guardada</option>}{templates.map(t=><option key={t.id} value={t.id}>{t.name}</option>)}
    </select></label>
    <label>Folio<input name="quote_number" required maxLength={100} defaultValue={quote?.quote_number||""}/></label>
    <label>Título<input name="title" required maxLength={200} defaultValue={quote?.title||""}/></label>
    <label>Cliente<select name="client_id" defaultValue={quote?.client_id||""}><option value="">Sin vínculo</option>{clients.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
    <label>Nombre de cliente (sin vínculo)<input name="client_name" defaultValue={quote?.client_name||""} maxLength={200}/></label>
    <label>Contacto<input name="client_contact" defaultValue={quote?.client_contact||""} maxLength={200}/></label>
    <label>Emisión<input name="issue_date" type="date" defaultValue={quote?.issue_date||""}/></label>
    <label>Vigencia<input name="valid_until" type="date" defaultValue={quote?.valid_until||""}/></label>
    <label>Moneda<select value={currency} onChange={e=>setCurrency(e.target.value as "MXN"|"USD")}><option>MXN</option><option>USD</option></select></label>
    <label>Impuesto %<input type="number" min="0" max="100" step=".001" required value={tax} onChange={e=>setTax(e.target.value)}/></label>
    <label>Anticipo %<input type="number" min="0" max="100" step=".001" required value={deposit} onChange={e=>setDeposit(e.target.value)}/></label>
    <h3>Partidas</h3>{items.map((item,index)=><div className="collab-client" key={index}>
      {([["description","Concepto"],["details","Detalles"],["unit","Unidad"],["quantity","Cantidad"],["unit_price","Precio unitario"]] as const).map(([key,label])=><label key={key}>{label}<input value={item[key]} required={["description","quantity","unit_price"].includes(key)} type={key==="quantity"||key==="unit_price"?"number":"text"} min={key==="quantity"?"0.0001":key==="unit_price"?"0":undefined} step={key==="quantity"||key==="unit_price"?"0.0001":undefined} onChange={e=>setItems(prev=>prev.map((x,i)=>i===index?{...x,[key]:e.target.value}:x))}/></label>)}
      <button type="button" disabled={busy||items.length===1} onClick={()=>setItems(prev=>prev.filter((_,i)=>i!==index))}>Quitar partida</button>
    </div>)}
    <button type="button" disabled={busy||items.length===100} onClick={()=>setItems(prev=>[...prev,emptyLine()])}>Agregar partida</button>
    {contentFields.map(([k,label])=><label key={k}>{label}<textarea name={k} defaultValue={quote?.[k]||""} maxLength={20000} rows={2}/></label>)}
    <button disabled={busy}>{quote?"Guardar borrador":"Crear cotización"}</button>
  </form>;
}
