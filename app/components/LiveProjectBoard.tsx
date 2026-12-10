"use client";

import { useMemo, useState } from "react";
import { CalendarDays, LayoutGrid, List, Search } from "lucide-react";
import type { ApiCompany, ApiProject } from "@/lib/api-client";

const STAGES: {key: ApiProject["stage"]; name: string; hint: string}[] = [
  {key:"idea",name:"Ideas",hint:"Por definir"},
  {key:"planning",name:"Planeación",hint:"Preparando"},
  {key:"active",name:"En curso",hint:"En ejecución"},
  {key:"waiting",name:"En espera",hint:"Con dependencias"},
  {key:"completed",name:"Finalizado",hint:"Entregado"},
];
const PRIORITY = {critical:"Crítica",high:"Alta",normal:"Normal",low:"Baja"};
const RANK = {critical:0,high:1,normal:2,low:3};
type Props = {
  projects: ApiProject[];
  companies: ApiCompany[];
  selectedId: string;
  disabled: boolean;
  onSelect: (id:string) => void;
  canMove: boolean;
  onMove: (id:string, stage: ApiProject["stage"]) => void;
};

/** Presentation only: server rows and callbacks, no local business storage. */
export function LiveProjectBoard({projects,companies,selectedId,disabled,onSelect,canMove,onMove}: Props) {
  const [dragged,setDragged] = useState<string | null>(null);
  const [mode,setMode] = useState<"board"|"list">("board");
  const [query,setQuery] = useState("");
  const [priority,setPriority] = useState<"all"|ApiProject["priority"]>("all");
  const companyName = (p: ApiProject) => companies.find(c=>c.id===p.company_id)?.name || "Proyecto compartido";
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return projects.filter(p => (priority==="all" || p.priority===priority) &&
      (p.name+" "+p.description+" "+(companies.find(c=>c.id===p.company_id)?.name || "")).toLowerCase().includes(q))
      .sort((a,b)=>RANK[a.priority]-RANK[b.priority] || (a.due_date || "9999").localeCompare(b.due_date || "9999") || a.id.localeCompare(b.id));
  },[projects,companies,query,priority]);
  function priorityBadge(p: ApiProject) {
    return <span className={"pm-heat pm-heat-"+p.priority}>{PRIORITY[p.priority]}</span>;
  }
  return <section className="live-project-board theme-dark" aria-label="Tablero de proyectos persistentes">
    <div className="pm-shell">
      <div className="pm-titlebar"><div><span className="pm-eyebrow">WORKSPACE / DATOS DEL SERVIDOR</span><h1>Proyectos</h1><p>Selecciona una tarjeta para administrar sus tareas y datos.</p></div></div>
      <div className="pm-metrics">
        <div><span>Activos</span><strong>{projects.filter(p=>!p.archived_at).length}</strong></div>
        <div><span>En curso</span><strong>{projects.filter(p=>!p.archived_at && p.stage==="active").length}</strong></div>
        <div><span>Alta o crítica</span><strong>{projects.filter(p=>!p.archived_at && ["high","critical"].includes(p.priority)).length}</strong></div>
        <div><span>Archivados visibles</span><strong>{projects.filter(p=>p.archived_at).length}</strong></div>
      </div>
      <div className="pm-toolbar">
        <div className="pm-view-options" role="group" aria-label="Vista de proyectos">
          <button type="button" aria-pressed={mode==="board"} className={mode==="board"?"active":""} onClick={()=>setMode("board")}><LayoutGrid size={16}/> Tablero</button>
          <button type="button" aria-pressed={mode==="list"} className={mode==="list"?"active":""} onClick={()=>setMode("list")}><List size={16}/> Lista</button>
        </div>
        <div className="pm-filters">
          <label className="pm-search"><Search size={15}/><input aria-label="Buscar proyectos" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Buscar proyecto o empresa"/></label>
          <label className="pm-filter"><select aria-label="Filtrar prioridad" value={priority} onChange={e=>setPriority(e.target.value as typeof priority)}>
            <option value="all">Todas las prioridades</option>
            {Object.entries(PRIORITY).map(([k,v])=><option key={k} value={k}>{v}</option>)}
          </select></label>
        </div>
      </div>
      {mode==="board" ? <div className="pm-board-wrap"><div className="pm-kanban">
        {STAGES.map(stage=>{
          const cards=filtered.filter(p=>p.stage===stage.key);
          return <div key={stage.key} className={"pm-column pm-column-"+stage.key}
            onDragOver={e=>{if(canMove && !disabled && dragged) e.preventDefault();}}
            onDrop={e=>{e.preventDefault(); const id=dragged; setDragged(null);
              if(!id || !canMove || disabled) return;
              const p=projects.find(row=>row.id===id);
              if(p && !p.archived_at && p.stage!==stage.key) onMove(id,stage.key);
            }}>
            <div className="pm-column-head"><div><span className={"pm-stage-indicator pm-stage-indicator-"+stage.key}/><strong>{stage.name}</strong><span className="pm-column-count">{cards.length}</span></div><small>{stage.hint}</small></div>
            <div className="pm-column-cards">{cards.map(p=><button key={p.id} type="button" disabled={disabled} aria-pressed={selectedId===p.id} className={"pm-board-card pm-priority-border-"+p.priority} draggable={canMove && !disabled && !p.archived_at} onDragStart={e=>{if(!canMove || disabled || p.archived_at){e.preventDefault();return;}e.dataTransfer.setData("text/plain",p.id);e.dataTransfer.effectAllowed="move";setDragged(p.id);}} onDragEnd={()=>setDragged(null)} onClick={()=>onSelect(p.id)}>
              <span className="pm-card-client">{companyName(p)}</span>
              <strong>{p.name}{p.archived_at?" · Archivado":""}</strong>
              <small className="pm-card-description">{p.description || "Sin descripción"}</small>
              <span className="pm-card-bottom">{priorityBadge(p)}</span>
              {p.due_date && <span className="pm-card-due"><CalendarDays size={12}/>{p.due_date}</span>}
            </button>)}{!cards.length && <div className="pm-column-empty">{canMove ? "Arrastra un proyecto aquí" : "Sin proyectos"}</div>}</div>
          </div>;
        })}
      </div></div> : <div className="pm-list">
        <div className="pm-list-head"><span>Proyecto</span><span>Etapa</span><span>Prioridad</span><span>Empresa</span></div>
        {filtered.map(p=><button type="button" key={p.id} disabled={disabled} aria-pressed={selectedId===p.id} className="pm-list-item" onClick={()=>onSelect(p.id)}>
          <div><strong>{p.name}{p.archived_at?" · Archivado":""}</strong><small>{p.description || "Sin descripción"}</small></div>
          <span>{STAGES.find(s=>s.key===p.stage)?.name}</span>{priorityBadge(p)}<span>{companyName(p)}</span>
        </button>)}
        {!filtered.length && <div className="pm-empty">Sin proyectos para los filtros seleccionados.</div>}
      </div>}
    </div>
  </section>;
}
