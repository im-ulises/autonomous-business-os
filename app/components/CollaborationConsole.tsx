"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { createClient, type Session } from "@supabase/supabase-js";
import { createBoundTokenProvider, sameScope, type RequestScope } from "@/lib/session-guard";
import { LiveProjectBoard } from "./LiveProjectBoard";
import { LiveBusinessLibrary } from "./LiveBusinessLibrary";
import { LiveDepartments } from "./LiveDepartments";
import { LiveQuotes } from "./LiveQuotes";
import { LiveSoftware } from "./LiveSoftware";
import {
  AutonomousApiClient, type ApiClient, type ApiClientPatch, type ApiCompany, type ApiProject, type ApiProjectMember,
  type ApiProjectDetails, type ApiProjectNotesPatch, type ApiProjectPatch, type ApiTaskPatch,
  type ApiTask, type ApiMyTask, type ApiWorkspaceMember,
} from "@/lib/api-client";

type Workspace = { id: string; name: string; role: "owner" | "editor" | "viewer" };
const SUPABASE_URL = process.env.NEXT_PUBLIC_SUPABASE_URL || "";
const SUPABASE_KEY = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY || "";
const API_URL = process.env.NEXT_PUBLIC_AUTONOMOUS_API_URL || "";
const DEMO_ENABLED = process.env.NEXT_PUBLIC_AUTONOMOUS_DEMO_ENABLED === "true";

export function CollaborationConsole() {
  const supabase = useMemo(
    () => SUPABASE_URL && SUPABASE_KEY
      ? createClient(SUPABASE_URL, SUPABASE_KEY, {
          auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true },
        })
      : null, [],
  );

  const [session, setSession] = useState<Session | null>(null);
  const [authReady, setAuthReady] = useState(false);
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const [companies, setCompanies] = useState<ApiCompany[]>([]);
  const [clients, setClients] = useState<ApiClient[]>([]);
  const [directoryCompany, setDirectoryCompany] = useState("");
  const [projects, setProjects] = useState<ApiProject[]>([]);
  const [showArchived, setShowArchived] = useState(false);
  const [members, setMembers] = useState<ApiWorkspaceMember[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [shares, setShares] = useState<ApiProjectMember[]>([]);
  const [tasks, setTasks] = useState<ApiTask[]>([]);
  const [myTasks, setMyTasks] = useState<ApiMyTask[]>([]);
  const [myTasksLoading, setMyTasksLoading] = useState(false);
  const [myTasksError, setMyTasksError] = useState("");
  const [assignees, setAssignees] = useState<ApiWorkspaceMember[]>([]);
  const [projectDetails, setProjectDetails] = useState<ApiProjectDetails | null>(null);
  const [companyName, setCompanyName] = useState("");
  const [projectName, setProjectName] = useState("");
  const [companyId, setCompanyId] = useState("");
  const [taskName, setTaskName] = useState("");
  const [newMemberId, setNewMemberId] = useState("");
  const [newMemberRole, setNewMemberRole] = useState<"editor" | "viewer">("editor");
  const [shareSubject, setShareSubject] = useState("");
  const [shareRole, setShareRole] = useState<"editor" | "viewer">("editor");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  // Scope all asynchronous responses to the identity and selection that issued
  // them. A previous account or project must never populate the current UI.
  const scope = useRef<RequestScope>({ subject: "", workspace: "", project: "", epoch: 0 });
  const [identityEpoch, setIdentityEpoch] = useState(0);
  const operation = useRef(0);
  const workspaceRequest = useRef(0);
  const projectRequest = useRef(0);
  const taskRequest = useRef(0);
  const myTaskRequest = useRef(0);
  const subject = session?.user.id || "";
  // Bind the API client to the identity that created it. A callback from
  // an older render must not borrow a newly signed-in account's token.
  const api = useMemo(() => supabase && API_URL
    ? new AutonomousApiClient(API_URL, createBoundTokenProvider(
        subject, identityEpoch, () => scope.current,
        () => supabase.auth.getSession(),
      ))
    : null, [supabase, subject, identityEpoch]);
  const activeWorkspace = workspaces.find(w => w.id === workspaceId);
  const isOwner = activeWorkspace?.role === "owner";
  // The API remains authoritative: a workspace editor may have a project-only
  // viewer grant. Any denied write is displayed as an error, never saved locally.
  const mayRequestWrite = isOwner || activeWorkspace?.role === "editor";
  const visibleProjects = projects.filter(p => showArchived || !p.archived_at);
  const visibleTasks = tasks.filter(t => showArchived || !t.archived_at);
  const selected = projects.find(p => p.id === selectedProjectId);
  const selectedDetails = selected && projectDetails?.project_id === selected.id ? projectDetails : null;

  useEffect(() => {
    if (!supabase) { setAuthReady(true); return; }
    let mounted = true;
    let authEventSeen = false;
    function applySession(next: Session | null) {
      if (!mounted) return;
      const nextSubject = next?.user.id || "";
      if (scope.current.subject !== nextSubject) {
        scope.current = {subject: nextSubject, workspace: "", project: "", epoch: scope.current.epoch + 1};
        setIdentityEpoch(scope.current.epoch);
        workspaceRequest.current++; operation.current++;
        setBusy(false); setSent(false);
        projectRequest.current++; taskRequest.current++; myTaskRequest.current++;
        setMyTasks([]); setMyTasksLoading(false); setMyTasksError("");
        setWorkspaces([]); setWorkspaceId(""); setCompanies([]); setClients([]); setDirectoryCompany(""); setProjects([]);
        setMembers([]); setSelectedProjectId(""); setTasks([]); setAssignees([]); setShares([]); setProjectDetails(null);
        setCompanyId(""); setCompanyName(""); setProjectName(""); setTaskName("");
        setNewMemberId(""); setShareSubject(""); setError(""); setLoading(false);
      }
      setSession(next);
      setAuthReady(true);
    }
    supabase.auth.getSession().then(({ data, error: authError }) => {
      if (!mounted || authEventSeen) return;
      if (authError) setError(authError.message);
      applySession(data.session);
    }).catch(() => { if (mounted && !authEventSeen) applySession(null); });
    const { data: { subscription } } = supabase.auth.onAuthStateChange(
      (_event, next) => { authEventSeen = true; applySession(next); },
    );
    return () => { mounted = false; subscription.unsubscribe(); };
  }, [supabase]);

  const refreshWorkspaces = useCallback(async () => {
    const matches = () => scope.current.subject === subject && scope.current.epoch === identityEpoch;
    if (!api || !subject || !matches()) return;
    const request = ++workspaceRequest.current;
    const current = () => matches() && request === workspaceRequest.current;
    let next: Workspace[];
    try {
      next = await api.listWorkspaces() as Workspace[];
    } catch (e) {
      if (current()) { setError(String(e)); throw e; }
      return;
    }
    if (!current()) return;
    const workspace = next.some(w => w.id === scope.current.workspace)
      ? scope.current.workspace : next[0]?.id || "";
    if (scope.current.workspace !== workspace) {
      scope.current = {...scope.current, subject, workspace, project: ""};
      projectRequest.current++; taskRequest.current++; myTaskRequest.current++;
        setMyTasks([]); setMyTasksLoading(false); setMyTasksError("");
      setCompanies([]); setClients([]); setDirectoryCompany(""); setProjects([]); setMembers([]); setTasks([]); setAssignees([]); setShares([]); setProjectDetails(null);
      setSelectedProjectId(""); setCompanyId("");
    }
    setWorkspaces(next);
    setWorkspaceId(workspace);
  }, [api, subject, identityEpoch]);

  useEffect(() => {
    if (!session || !api) {
      setWorkspaces([]); setWorkspaceId(""); setProjects([]); setMembers([]); return;
    }
    void refreshWorkspaces().catch(() => { /* current errors are handled in refreshWorkspaces */ });
  }, [session?.user.id, api, refreshWorkspaces]);

  const refreshProjects = useCallback(async () => {
    const matches = () => scope.current.epoch === identityEpoch && scope.current.subject === subject && scope.current.workspace === workspaceId;
    if (!api || !workspaceId || !matches()) return;
    const request = ++projectRequest.current;
    const current = () => matches() && request === projectRequest.current;
    setLoading(true);
    try {
      const [companyRows, sharedRows] = await Promise.all([
        api.listCompanies(workspaceId),
        api.listSharedProjects(workspaceId, true),
      ]);
      const byCompany = await Promise.all(companyRows.map(c => api.listProjects(workspaceId, c.id, true)));
      const memberRows = isOwner ? await api.listWorkspaceMembers(workspaceId) : [];
      const clientRows = isOwner ? (await Promise.all(companyRows.map(c => api.listClients(workspaceId,c.id)))).flat() : [];
      if (!current()) return;
      const merged = new Map<string, ApiProject>();
      [...byCompany.flat(), ...sharedRows].forEach(p => merged.set(p.id, p));
      setCompanies(companyRows); setClients(clientRows);
      setProjects([...merged.values()].sort((a, b) => b.created_at.localeCompare(a.created_at)));
      setMembers(memberRows);
      if (!merged.has(scope.current.project)) {
        scope.current.project = ""; taskRequest.current++;
        setSelectedProjectId(""); setTasks([]); setAssignees([]); setShares([]); setProjectDetails(null);
      }
    } catch (e) {
      if (current()) { setCompanies([]); setClients([]); setDirectoryCompany(""); setProjects([]); setMembers([]);
        scope.current.project = ""; taskRequest.current++;
        setSelectedProjectId(""); setTasks([]); setAssignees([]); setShares([]); setProjectDetails(null); setError(String(e)); throw e; }
    } finally {
      if (current()) setLoading(false);
    }
  }, [api, workspaceId, isOwner, subject, identityEpoch]);

  useEffect(() => {
    if (!workspaceId) { setCompanies([]); setClients([]); setDirectoryCompany(""); setProjects([]); setMembers([]); return; }
    void refreshProjects().catch(() => { /* current errors are handled in refreshProjects */ });
  }, [refreshProjects, workspaceId]);

  const refreshSelected = useCallback(async () => {
    const matches = () => scope.current.epoch === identityEpoch && scope.current.subject === subject &&
      scope.current.workspace === workspaceId && scope.current.project === selectedProjectId;
    if (!api || !workspaceId || !selectedProjectId || !matches()) return;
    const request = ++taskRequest.current;
    const current = () => matches() && request === taskRequest.current;
    try {
      const [rows, grants, details, eligible] = await Promise.all([
        api.listTasks(workspaceId, selectedProjectId, true),
        isOwner ? api.listProjectMembers(workspaceId, selectedProjectId) : Promise.resolve([]),
        api.getProjectDetails(workspaceId, selectedProjectId),
        isOwner ? api.listTaskAssignees(workspaceId, selectedProjectId) : Promise.resolve([]),
      ]);
      if (current()) { setTasks(rows); setShares(grants); setProjectDetails(details); setAssignees(eligible); }
    } catch (e) {
      if (current()) { setTasks([]); setAssignees([]); setShares([]); setProjectDetails(null); setError(String(e)); throw e; }
    }
  }, [api, workspaceId, selectedProjectId, isOwner, subject, identityEpoch]);

  useEffect(() => {
    if (!selectedProjectId) { setTasks([]); setAssignees([]); setShares([]); setProjectDetails(null); return; }
    void refreshSelected().catch(() => { /* current errors are handled in refreshSelected */ });
  }, [refreshSelected]);

  const refreshMine = useCallback(async () => {
    const matches = () => scope.current.epoch === identityEpoch &&
      scope.current.subject === subject && scope.current.workspace === workspaceId;
    if (!api || !subject || !workspaceId || !matches()) return;
    const request = ++myTaskRequest.current;
    const current = () => matches() && request === myTaskRequest.current;
    setMyTasksLoading(true); setMyTasksError("");
    try {
      const rows = await api.listMyTasks(workspaceId);
      if (current()) setMyTasks(rows);
    } catch (e) {
      if (current()) { setMyTasks([]); setMyTasksError(String(e)); }
    } finally {
      if (current()) setMyTasksLoading(false);
    }
  }, [api, subject, workspaceId, identityEpoch]);

  useEffect(() => { void refreshMine(); }, [refreshMine]);

  async function perform(fn: () => Promise<unknown>, after?: () => void) {
    const captured = {...scope.current};
    const request = ++operation.current;
    const current = () => request === operation.current && sameScope(captured, scope.current);
    setBusy(true); setError("");
    try { await fn(); if (current()) { after?.(); await refreshMine(); } }
    catch (e) { if (current()) setError(e instanceof Error ? e.message : String(e)); }
    finally {
      if (request === operation.current && captured.epoch === scope.current.epoch) setBusy(false);
    }
  }

  function emailLogin(event: FormEvent) {
    event.preventDefault();
    if (!supabase) return;
    void perform(async () => {
      const { error: authError } = await supabase.auth.signInWithOtp({
        email: email.trim(),
        options: {
          emailRedirectTo: window.location.origin + "/collaboration",
          shouldCreateUser: false,
        },
      });
      if (authError) throw authError;
    }, () => setSent(true));
  }

  function selectProject(id: string) {
    if (busy || loading || !visibleProjects.some(p => p.id === id) || selectedProjectId === id) return;
    scope.current.project = id; taskRequest.current++;
    setTasks([]); setAssignees([]); setShares([]); setProjectDetails(null); setTaskName(""); setSelectedProjectId(id);
  }

  const configured = Boolean(supabase && api);
  if (!configured) return (
    <main className="collab-app"><div className="collab-center">
      <span className="collab-eyebrow">AUTONOMOUS OS · STAGING</span>
      <h1>El acceso multiusuario todavía no está conectado.</h1>
      <p>Faltan NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY y NEXT_PUBLIC_AUTONOMOUS_API_URL en el entorno de staging.</p>
      {DEMO_ENABLED && <a href="/demo">Abrir demo local (no sincronizada)</a>}
    </div></main>
  );

  if (!authReady) return <main className="collab-app"><div className="collab-center">Verificando sesión…</div></main>;

  if (!session) return (
    <main className="collab-app"><div className="collab-center collab-login">
      <span className="collab-eyebrow">AUTONOMOUS OS · EQUIPO</span>
      <h1>Tu espacio de trabajo</h1>
      <p>Inicia sesión con el correo que fue invitado a Autonomous OS. Cada persona tiene su propia cuenta.</p>
      <form onSubmit={emailLogin} className="collab-form">
        <label htmlFor="collab-email">Correo electrónico</label>
        <input id="collab-email" type="email" autoComplete="email" required
          value={email} onChange={e => setEmail(e.target.value)}
          placeholder="tucorreo@ejemplo.com"/>
        <button disabled={busy} type="submit">Enviar enlace de acceso</button>
      </form>
      {sent && <p role="status">Revisa tu correo para abrir el enlace de inicio de sesión.</p>}
      {error && <p role="alert" className="collab-error">{error}</p>}
      {DEMO_ENABLED && <a href="/demo">Abrir demo local (no sincronizada)</a>}
    </div></main>
  );

  const liveApi = api as AutonomousApiClient;
  const liveSupabase = supabase!;
  return (
    <main className="collab-app">
      <header className="collab-header">
        <div><span className="collab-eyebrow">AUTONOMOUS OS</span><h1>Proyectos del equipo</h1></div>
        <div className="collab-user">
          <span>{session.user.email || "Cuenta autenticada"}</span>
          <button className="collab-ghost" onClick={() => void perform(async () => {
            const { error: authError } = await liveSupabase.auth.signOut();
            if (authError) throw authError;
          })}>Salir</button>
        </div>
      </header>

      <div className="collab-layout">
        <aside className="collab-aside">
          <label htmlFor="collab-workspace">Espacio de trabajo</label>
          <select id="collab-workspace" value={workspaceId} disabled={busy || loading}
            onChange={e => {
              scope.current = {...scope.current, subject, workspace: e.target.value, project: ""};
              projectRequest.current++; taskRequest.current++; myTaskRequest.current++;
        setMyTasks([]); setMyTasksLoading(false); setMyTasksError("");
              setCompanies([]); setClients([]); setDirectoryCompany(""); setProjects([]); setMembers([]); setTasks([]); setAssignees([]); setShares([]); setProjectDetails(null);
              setCompanyId(""); setSelectedProjectId(""); setWorkspaceId(e.target.value);
            }}>
            {workspaces.map(w => <option key={w.id} value={w.id}>{w.name} · {w.role}</option>)}
          </select>
          <div className="collab-section-title">Tus proyectos <span>{visibleProjects.length}</span></div>
          <label><input type="checkbox" checked={showArchived} onChange={e => setShowArchived(e.target.checked)}/> Mostrar archivados</label>
          {loading && <p className="collab-muted">Sincronizando…</p>}
          {visibleProjects.map(p => (
            <button key={p.id} className={"collab-project" + (selectedProjectId === p.id ? " active" : "")}
              disabled={busy || loading || selectedProjectId === p.id} onClick={() => selectProject(p.id)}>
              <strong>{p.name}{p.archived_at ? " · Archivado" : ""}</strong><small>{companies.find(c => c.id === p.company_id)?.name || "Proyecto compartido"}</small>
            </button>
          ))}
          {!visibleProjects.length && !loading && <p className="collab-muted">Todavía no tienes proyectos asignados.</p>}
        </aside>

        <section className="collab-main">
          {!workspaceId ? (
            <div className="collab-panel">
              <h2>Cuenta autenticada</h2>
              <p>Todavía no tienes un espacio asignado. El administrador debe agregar tu ID de usuario a su equipo.</p>
              <label>Tu ID de usuario (para compartir con el administrador)</label>
              <code className="collab-code">{session.user.id}</code>
              <button className="collab-ghost" onClick={() => navigator.clipboard.writeText(session.user.id)}>Copiar ID</button>
            </div>
          ) : (
            <>
              <div className="collab-summary">
                <div><span>Espacio</span><strong>{activeWorkspace?.name}</strong></div>
                <div><span>Tu permiso</span><strong>{activeWorkspace?.role === "owner" ? "Administrador" : activeWorkspace?.role === "editor" ? "Editor" : "Lector"}</strong></div>
                <div><span>Proyectos visibles</span><strong>{visibleProjects.length}</strong></div>
              </div>
              {error && <p role="alert" className="collab-error">{error}</p>}
              <LiveProjectBoard key={subject + ":" + identityEpoch + ":" + workspaceId} projects={visibleProjects} companies={companies}
                selectedId={selectedProjectId} disabled={busy || loading} onSelect={selectProject} canMove={mayRequestWrite}
                onMove={(id,stage)=>void perform(async()=>{await liveApi.updateProject(workspaceId,id,{stage}); await refreshProjects();})}/>
              <div className="collab-panel">
                <p>Espacio conectado a la API. La ejecución de agentes de la consola anterior no está habilitada. Los módulos persistentes se encuentran en validación.</p>
              </div>
              <div className="collab-panel">
                <div className="collab-section-title">Mis tareas pendientes <span>{myTasks.length}</span></div>
                <button className="collab-ghost" disabled={busy || myTasksLoading} onClick={() => void refreshMine()}>Actualizar mis tareas</button>
                {myTasksError ? <p role="alert" className="collab-error">{myTasksError}</p> :
                  myTasksLoading ? <p className="collab-muted">Sincronizando…</p> :
                  !myTasks.length ? <p className="collab-muted">No tienes tareas pendientes asignadas con acceso vigente.</p> :
                  myTasks.map(t => <div className="collab-task" key={t.id}>
                    <span>{t.title} · {t.project_name}</span>
                    <span>{t.priority} · {t.due_date || "Sin fecha"}</span>
                  </div>)}
                {myTasks.length === 100 && <p className="collab-muted">Mostrando las primeras 100 tareas por prioridad y fecha.</p>}
              </div>
              {isOwner && <div className="collab-panel">
                <h2>Administración</h2>
                <div className="collab-form-row">
                  <form onSubmit={e => {e.preventDefault();void perform(async () => {
                    await liveApi.createCompany(workspaceId,companyName.trim());
                    await refreshProjects();
                  }, () => setCompanyName(""));}}>
                    <label>Crear empresa</label><input required value={companyName} onChange={e => setCompanyName(e.target.value)} placeholder="Nombre"/>
                    <button disabled={busy}>Crear</button>
                  </form>
                  <form onSubmit={e => {e.preventDefault();void perform(async () => {
                    await liveApi.createProject(workspaceId,companyId,projectName.trim());
                    await refreshProjects();
                  }, () => setProjectName(""));}}>
                    <label>Crear proyecto</label>
                    <select required value={companyId} onChange={e => setCompanyId(e.target.value)}>
                      <option value="">Seleccionar empresa</option>
                      {companies.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
                    </select>
                    <input required value={projectName} onChange={e => setProjectName(e.target.value)} placeholder="Nombre del proyecto"/>
                    <button disabled={busy}>Crear</button>
                  </form>
                </div>
              </div>}
              {isOwner && <div className="collab-panel">
                <h2>Clientes</h2>
                <label>Empresa<select value={directoryCompany} disabled={busy || loading} onChange={e=>setDirectoryCompany(e.target.value)}>
                  <option value="">Selecciona empresa</option>{companies.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
                </select></label>
                {directoryCompany && <>
                  <form key={directoryCompany} className="collab-form" onSubmit={e=>{
                    e.preventDefault();const form=e.currentTarget;const data=new FormData(form);
                    const name=String(data.get("name")||"").trim();
                    if(!name){setError("El nombre es obligatorio.");return;}
                    void perform(async()=>{await liveApi.createClient(workspaceId,{company_id:directoryCompany,name});await refreshProjects();},()=>form.reset());
                  }}>
                    <label>Nuevo cliente<input name="name" required maxLength={160}/></label><button disabled={busy || loading}>Crear cliente</button>
                  </form>
                  {clients.filter(c=>c.company_id===directoryCompany).map(c=><form key={JSON.stringify(c)} className="collab-form collab-client" onSubmit={e=>{
                    e.preventDefault();const data=new FormData(e.currentTarget);const patch:ApiClientPatch={};
                    for(const field of ["name","description","industry","website","contact_name","contact_email","contact_phone","notes"] as const){
                      const value=String(data.get(field)||"");if(value!==c[field])patch[field]=value;
                    }
                    if(!Object.keys(patch).length)return;
                    void perform(async()=>{await liveApi.updateClient(workspaceId,c.id,patch);await refreshProjects();});
                  }}>
                    <label>Nombre<input name="name" defaultValue={c.name} required maxLength={160}/></label>
                    <label>Descripción<textarea name="description" defaultValue={c.description} maxLength={50000}/></label>
                    <label>Industria<input name="industry" defaultValue={c.industry} maxLength={160}/></label>
                    <label>Sitio web<input name="website" defaultValue={c.website} maxLength={2048}/></label>
                    <label>Contacto<input name="contact_name" defaultValue={c.contact_name} maxLength={160}/></label>
                    <label>Correo<input name="contact_email" defaultValue={c.contact_email} maxLength={320}/></label>
                    <label>Teléfono<input name="contact_phone" defaultValue={c.contact_phone} maxLength={80}/></label>
                    <label>Notas<textarea name="notes" defaultValue={c.notes} maxLength={10000}/></label>
                    <button disabled={busy || loading}>Guardar cliente</button>
                  </form>)}
                </>}
              </div>}
              {isOwner && <LiveSoftware key={"software:"+subject+":"+identityEpoch+":"+workspaceId} api={liveApi} workspaceId={workspaceId} companies={companies} clients={clients}/>}
              {isOwner && <LiveQuotes key={"quotes:"+subject+":"+identityEpoch+":"+workspaceId} api={liveApi} workspaceId={workspaceId} companies={companies} clients={clients}/>}
              {isOwner && <LiveDepartments key={"departments:"+subject+":"+identityEpoch+":"+workspaceId} api={liveApi} workspaceId={workspaceId} companies={companies}/>}
              {isOwner && <LiveBusinessLibrary key={subject+":"+identityEpoch+":"+workspaceId} api={liveApi} workspaceId={workspaceId}
                companies={companies} clients={clients} projects={projects}/>}
              {isOwner && <div className="collab-panel">
                <h2>Miembros del equipo</h2>
                <p>Invita al otro usuario desde Supabase Auth y pídele su ID. No compartas contraseñas ni uses una cuenta común.</p>
                <div className="collab-member-list">
                  {members.map(m => <span key={m.subject}>{m.subject === session.user.id ? "Tu cuenta" : m.subject.slice(0, 8) + "…"} · {m.role}</span>)}
                </div>
                <form className="collab-inline" onSubmit={e => {e.preventDefault();void perform(async () => {
                  await liveApi.addWorkspaceMember(workspaceId,newMemberId.trim(),newMemberRole);
                  await refreshProjects();
                }, () => setNewMemberId(""));}}>
                  <input required value={newMemberId} onChange={e => setNewMemberId(e.target.value)} placeholder="ID verificado del segundo usuario"/>
                  <select value={newMemberRole} onChange={e => setNewMemberRole(e.target.value as "editor" | "viewer")}>
                    <option value="editor">Editor</option><option value="viewer">Lector</option>
                  </select>
                  <button disabled={busy}>Agregar al equipo</button>
                </form>
              </div>}
              {selected && <div className="collab-panel">
                <span className="collab-eyebrow">PROYECTO</span><h2>{selected.name}</h2>
                <p>{selected.description || "Sin descripción."}</p>
                {selected.archived_at && <p role="status">Proyecto archivado. Se conserva su información.</p>}
                {isOwner && <button className="collab-ghost" disabled={busy || loading} onClick={() => void perform(async () => {
                  await liveApi.archiveProject(workspaceId, selected.id, !selected.archived_at);
                  await refreshProjects();
                })}>{selected.archived_at ? "Restaurar proyecto" : "Archivar proyecto"}</button>}
                <p>Etapa: {selected.stage} · Prioridad: {selected.priority} · Entrega: {selected.due_date || "Sin fecha"}</p>
                <button className="collab-ghost" disabled={busy || loading} onClick={() => void perform(async () => {
                  await refreshProjects(); await refreshSelected();
                })}>Actualizar desde servidor</button>
                {mayRequestWrite && <form key={selected.id + ":" + selected.updated_at} className="collab-form" onSubmit={e => {
                  e.preventDefault();
                  const data = new FormData(e.currentTarget);
                  const name = String(data.get("name") || "").trim();
                  if (!name) { setError("El nombre es obligatorio."); return; }
                  const description = String(data.get("description") || "");
                  const stage = String(data.get("stage")) as ApiProject["stage"];
                  const priority = String(data.get("priority")) as ApiProject["priority"];
                  const due_date = String(data.get("due_date") || "") || null;
                  const patch: ApiProjectPatch = {};
                  if (name !== selected.name) patch.name = name;
                  if (description !== selected.description) patch.description = description;
                  if (stage !== selected.stage) patch.stage = stage;
                  if (priority !== selected.priority) patch.priority = priority;
                  if (due_date !== (selected.due_date || null)) patch.due_date = due_date;
                  if(isOwner){const clientId=String(data.get("client_id")||"")||null;if(clientId!==(selected.client_id||null))patch.client_id=clientId;}
                  if (!Object.keys(patch).length) return;
                  void perform(async () => {
                    await liveApi.updateProject(workspaceId, selected.id, patch);
                    await refreshProjects();
                  });
                }}>
                  <label>Nombre del proyecto<input name="name" required maxLength={200} defaultValue={selected.name}/></label>
                  <label>Descripción<textarea name="description" maxLength={50000} defaultValue={selected.description}/></label>
                  <label>Etapa<select name="stage" defaultValue={selected.stage}>
                    <option value="idea">Idea</option><option value="planning">Planeación</option>
                    <option value="active">En curso</option><option value="waiting">En espera</option>
                    <option value="completed">Finalizado</option>
                  </select></label>
                  <label>Prioridad<select name="priority" defaultValue={selected.priority}>
                    <option value="low">Baja</option><option value="normal">Normal</option>
                    <option value="high">Alta</option><option value="critical">Crítica</option>
                  </select></label>
                  <label>Fecha de entrega<input name="due_date" type="date" defaultValue={selected.due_date || ""}/></label>
                  {isOwner && <label>Cliente<select name="client_id" defaultValue={selected.client_id || ""}>
                    <option value="">Sin cliente</option>{clients.filter(c=>c.company_id===selected.company_id).map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
                  </select></label>}
                  <button disabled={busy || loading}>Guardar proyecto</button>
                </form>}
                {selectedDetails && <div>
                  <div className="collab-section-title">Brief y notas</div>
                  {mayRequestWrite ? <form className="collab-form" key={selectedDetails.project_id + ":" + selectedDetails.updated_at} onSubmit={e => {
                    e.preventDefault();
                    const data = new FormData(e.currentTarget);
                    const brief = String(data.get("brief") || "");
                    const notes = String(data.get("notes") || "");
                    const patch: ApiProjectNotesPatch = {};
                    if (brief !== selectedDetails.brief) patch.brief = brief;
                    if (notes !== selectedDetails.notes) patch.notes = notes;
                    if (!Object.keys(patch).length) return;
                    void perform(async () => {
                      await liveApi.updateProjectNotes(workspaceId, selected.id, patch);
                      await refreshSelected();
                    });
                  }}>
                    <label>Brief<textarea name="brief" maxLength={50000} defaultValue={selectedDetails.brief}/></label>
                    <label>Notas<textarea name="notes" maxLength={50000} defaultValue={selectedDetails.notes}/></label>
                    <button disabled={busy || loading}>Guardar brief y notas</button>
                  </form> : <><p>{selectedDetails.brief || "Sin brief"}</p><p>{selectedDetails.notes || "Sin notas"}</p></>}
                </div>}
                <div className="collab-section-title">Tareas <span>{visibleTasks.length}</span></div>
                {isOwner && visibleTasks.map(t => <div className="collab-task" key={"archive:" + t.id}><span>{t.title}{t.archived_at ? " · Archivada" : ""}</span><button className="collab-ghost" disabled={busy || loading} onClick={() => void perform(async () => { await liveApi.archiveTask(workspaceId,t.id,!t.archived_at); await refreshSelected(); })}>{t.archived_at ? "Restaurar" : "Archivar"}</button></div>)}
                {visibleTasks.map(t => mayRequestWrite ? <form className="collab-form" key={t.id + ":" + t.updated_at} onSubmit={e => {
                  e.preventDefault();
                  const data = new FormData(e.currentTarget);
                  const title = String(data.get("title") || "").trim();
                  if (!title) { setError("El título es obligatorio."); return; }
                  const status = String(data.get("status")) as ApiTask["status"];
                  const due_date = String(data.get("due_date") || "") || null;
                  const patch: ApiTaskPatch = {};
                  if (isOwner) {
                    const assignee = String(data.get("assignee_subject") || "") || null;
                    if (assignee !== t.assignee_subject) patch.assignee_subject = assignee;
                  }
                  if (title !== t.title) patch.title = title;
                  if (status !== t.status) patch.status = status;
                  const priority = String(data.get("priority")) as ApiTask["priority"];
                  if (priority !== t.priority) patch.priority = priority;
                  if (due_date !== (t.due_date || null)) patch.due_date = due_date;
                  if (!Object.keys(patch).length) return;
                  void perform(async () => {
                    await liveApi.updateTaskDetails(workspaceId, t.id, patch);
                    await refreshSelected();
                  });
                }}>
                  <label>Tarea<input name="title" required maxLength={240} defaultValue={t.title}/></label>
                  <label>Estado<select name="status" defaultValue={t.status}>
                    <option value="todo">Pendiente</option><option value="doing">En curso</option>
                    <option value="blocked">Bloqueada</option><option value="done">Terminada</option>
                  </select></label>
                  <label>Prioridad<select name="priority" defaultValue={t.priority}>
                    <option value="low">Baja</option><option value="normal">Normal</option>
                    <option value="high">Alta</option><option value="critical">Crítica</option>
                  </select></label>
                  <label>Fecha de entrega<input name="due_date" type="date" defaultValue={t.due_date || ""}/></label>
                  {isOwner ? <label>Responsable<select name="assignee_subject" defaultValue={t.assignee_subject || ""}>
                    <option value="">Sin asignar</option>
                    {t.assignee_subject && !assignees.some(m => m.subject === t.assignee_subject) &&
                      <option value={t.assignee_subject}>Responsable sin acceso vigente</option>}
                    {assignees.map(m => <option key={m.subject} value={m.subject}>{m.subject === subject ? "Yo" : m.subject.slice(0,8) + "…"}</option>)}
                  </select></label> : <span>Responsable: {t.assignee_subject === subject ? "Yo" : t.assignee_subject ? "Otro miembro" : "Sin asignar"}</span>}
                  <button disabled={busy || loading}>Guardar tarea</button>
                </form> : <div className="collab-task" key={t.id}>
                  <span>{t.title}</span><span>{t.status} · {t.priority} · {t.due_date || "Sin fecha"} · {t.assignee_subject === subject ? "Yo" : t.assignee_subject ? "Otro miembro" : "Sin asignar"}</span>
                </div>)}
                {mayRequestWrite && <form className="collab-inline" onSubmit={e => {
                  e.preventDefault();
                  const data = new FormData(e.currentTarget);
                  const title = taskName.trim();
                  if (!title) { setError("El título es obligatorio."); return; }
                  const due_date = String(data.get("due_date") || "") || null;
                  void perform(async () => {
                    await liveApi.createTaskWithDetails(workspaceId,{project_id:selected.id,title,due_date,
                      priority: String(data.get("priority")) as ApiTask["priority"],
                      ...(isOwner ? {assignee_subject: String(data.get("assignee_subject") || "") || null} : {})});
                    await refreshSelected();
                  }, () => setTaskName(""));
                }}>
                  <input required maxLength={240} value={taskName} onChange={e => setTaskName(e.target.value)} placeholder="Nueva tarea"/>
                  <input name="due_date" type="date" aria-label="Fecha de entrega de nueva tarea"/>
                  <select name="priority" defaultValue="normal" aria-label="Prioridad de nueva tarea">
                    <option value="low">Baja</option><option value="normal">Normal</option>
                    <option value="high">Alta</option><option value="critical">Crítica</option>
                  </select>
                  {isOwner && <select name="assignee_subject" aria-label="Responsable de nueva tarea">
                    <option value="">Sin asignar</option>
                    {assignees.map(m => <option key={m.subject} value={m.subject}>{m.subject === subject ? "Yo" : m.subject.slice(0,8) + "…"}</option>)}
                  </select>}
                  <button disabled={busy || loading}>Agregar tarea</button>
                </form>}
              </div>}
              {isOwner && selected && <div className="collab-panel">
                <h2>Compartir este proyecto</h2>
                <p>Dar acceso a este proyecto no comparte otras empresas, proyectos ni cotizaciones.</p>
                {shares.map(s => <div className="collab-task" key={s.subject}>
                  <span>{members.find(m => m.subject === s.subject)?.subject.slice(0,8) || s.subject.slice(0,8)}… · {s.role}</span>
                  <button className="collab-ghost" disabled={busy} onClick={() => void perform(async () => {
                    await liveApi.unshareProject(workspaceId,selected.id,s.subject);await refreshSelected();
                  })}>Quitar acceso</button>
                </div>)}
                <form className="collab-inline" onSubmit={e => {e.preventDefault();void perform(async () => {
                  await liveApi.shareProject(workspaceId,selected.id,shareSubject,shareRole);
                  await refreshSelected();
                }, () => setShareSubject(""));}}>
                  <select required value={shareSubject} onChange={e => setShareSubject(e.target.value)}>
                    <option value="">Seleccionar miembro</option>
                    {members.filter(m => m.role !== "owner" && !shares.some(s => s.subject === m.subject))
                      .map(m => <option key={m.subject} value={m.subject}>{m.subject.slice(0,8)}… · {m.role}</option>)}
                  </select>
                  <select value={shareRole} onChange={e => setShareRole(e.target.value as "editor" | "viewer")}>
                    <option value="editor">Puede editar</option><option value="viewer">Solo lectura</option>
                  </select>
                  <button disabled={busy}>Compartir</button>
                </form>
              </div>}
              {!selected && <div className="collab-panel collab-empty"><h2>Selecciona un proyecto</h2>
                <p>Abre un proyecto a la izquierda para administrar tareas y permisos.</p></div>}
            </>
          )}
        </section>
      </div>
    </main>
  );
}
