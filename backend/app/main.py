"""Autonomous Business OS HTTP API. No agent can self-declare completed work."""
import os
import asyncio
from uuid import UUID
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text, or_, delete, case
from sqlalchemy.orm import Session

from app.db import get_db, get_health_db
from app.models import AuditEvent, Client, Company, CompanyMembership, Membership, Mission, Project, ProjectMembership, Task, Workspace
from app.schemas import (
    ArchiveIn, AuditOut, ClientIn, ClientOut, ClientPatch, CompanyIn, CompanyOut, MissionIn, MissionOut,
    ProjectIn, ProjectOut, ProjectPatch, TaskIn, TaskOut, TaskPatch, MyTaskOut, WorkspaceOut, CompanyGrantIn, CompanyGrantOut,
    WorkspaceMemberIn, WorkspaceMemberOut, ProjectGrantIn, ProjectGrantOut,
)
from app.security import Principal, authorize, authorize_company, authorize_project, authorize_task, get_principal

app = FastAPI(title="Autonomous Business OS API", version="0.1.1",
    docs_url="/docs" if os.getenv("APP_ENV") == "development" else None,
    redoc_url=None,
    openapi_url="/openapi.json" if os.getenv("APP_ENV") == "development" else None)

origins = [item.strip() for item in os.getenv("CORS_ORIGINS", "").split(",") if item.strip()]
if origins:
    app.add_middleware(
        CORSMiddleware, allow_origins=origins, allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"], allow_headers=["Authorization", "Content-Type"],
    )


# Cloudflare exposes secrets/HYPERDRIVE in request.scope["env"].
# Cloudflare documents serializing sync SQLAlchemy work within one isolate.
_worker_db_lock = asyncio.Lock()


@app.middleware("http")
async def worker_runtime_middleware(request: Request, call_next):
    env = request.scope.get("env")
    if env is None:
        response = await call_next(request)  # Native CPython's CORSMiddleware still applies.
        if request.url.path.startswith("/v1/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    origin = request.headers.get("origin", "")
    origins = [item.strip() for item in str(getattr(env, "CORS_ORIGINS", "") or "").split(",")
               if item.strip()]
    allowed = bool(origin and origin in origins)
    path = request.url.path

    if request.method == "OPTIONS" and request.headers.get("access-control-request-method"):
        if not allowed:
            return Response(status_code=403)
        requested = request.headers["access-control-request-method"].upper()
        if requested not in ("GET", "POST", "PATCH", "PUT", "DELETE"):
            return Response(status_code=405)
        return Response(status_code=204, headers={
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Methods": "GET, POST, PATCH, PUT, DELETE",
            "Access-Control-Allow-Headers": "Authorization, Content-Type",
            "Access-Control-Max-Age": "600",
            "Vary": "Origin",
        })

    if path.startswith("/v1/") or path == "/readyz":
        async with _worker_db_lock:
            response = await call_next(request)
    else:
        response = await call_next(request)
    if allowed:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Vary"] = "Origin"
    if path.startswith("/v1/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/healthz")
def healthz():
    return {"status": "up", "service": "autonomous-os-api"}


@app.get("/readyz", include_in_schema=False)
def readyz(db: Session = Depends(get_health_db)):
    try:
        tables = db.scalar(text("""
            SELECT count(*) FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname='public'
              AND c.relname IN (
                'evo_workspaces','evo_memberships','evo_companies','evo_clients',
                'evo_projects','evo_tasks','evo_missions','evo_audit_events',
                'evo_departments','evo_brand_sheets','evo_proposals','evo_documents',
                'evo_deliverables','evo_software_roadmaps','evo_company_memberships',
                'evo_project_details','evo_software_products','evo_software_phases',
                'evo_software_milestones','evo_software_acceptances','evo_department_lessons',
                'evo_proposal_templates','evo_proposal_line_items','evo_proposal_approval_snapshots',
                'evo_legacy_import_ids','evo_project_memberships')
              AND c.relkind='r' AND c.relrowsecurity AND c.relforcerowsecurity
        """))
        columns = db.scalar(text("""
            SELECT count(*) FROM information_schema.columns
            WHERE table_schema='public' AND (
              (table_name='evo_tasks' AND column_name IN ('assignee_subject','priority','archived_at'))
              OR (table_name='evo_projects' AND column_name='archived_at'))
        """))
        guards = db.scalar(text("""
            SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='public' AND NOT t.tgisinternal AND t.tgenabled IN ('O','A')
              AND (c.relname,t.tgname) IN (
                ('evo_projects','evo_guard_project_relationship'),
                ('evo_tasks','evo_guard_task_relationship'),
                ('evo_tasks','evo_validate_task_assignment'),
                ('evo_projects','evo_validate_project_archive'),
                ('evo_tasks','evo_validate_task_archive'),
                ('evo_department_lessons','evo_validate_lesson_review'),
                ('evo_proposals','evo_guard_quote'),
                ('evo_proposal_line_items','evo_guard_quote_line'),
                ('evo_proposal_approval_snapshots','evo_guard_quote_snapshot'),
                ('evo_proposals','evo_require_quote_snapshot'))
        """))
        if tables != 26 or columns != 4 or guards != 10:
            raise RuntimeError("Required migrations or FORCE RLS missing")
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database schema or RLS is not ready") from exc
    return {"status": "ready"}


def audit(db: Session, workspace_id: UUID, principal: Principal, action: str, entity_type: str, entity_id: UUID):
    db.add(AuditEvent(
        workspace_id=workspace_id, actor_subject=principal.subject,
        action=action, entity_type=entity_type, entity_id=entity_id, details={},
    ))


def company_for(db: Session, workspace_id: UUID, company_id: UUID, actor: Principal, *, write: bool = False) -> Company:
    return authorize_company(db, workspace_id, company_id, actor, write=write)


def project_for(db: Session, workspace_id: UUID, project_id: UUID, actor: Principal, *, write: bool = False) -> Project:
    return authorize_project(db, workspace_id, project_id, actor, write=write)


def task_for(db: Session, workspace_id: UUID, task_id: UUID, actor: Principal, *, write: bool = False) -> Task:
    return authorize_task(db, workspace_id, task_id, actor, write=write)


def client_for_company(db: Session, company_id: UUID, client_id: UUID) -> Client:
    client = db.scalar(select(Client).where(Client.id == client_id, Client.company_id == company_id))
    if client is None:
        raise HTTPException(status_code=422, detail="Client must belong to the project's company")
    return client


@app.get("/v1/workspaces", response_model=list[WorkspaceOut])
def workspaces(db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    rows = db.execute(
        select(Workspace, Membership.role).join(Membership, Workspace.id == Membership.workspace_id)
        .where(Membership.subject == actor.subject).order_by(Workspace.name)
    ).all()
    return [WorkspaceOut(id=ws.id, name=ws.name, role=role) for ws, role in rows]


@app.get("/v1/workspaces/{workspace_id}/companies", response_model=list[CompanyOut])
def companies(workspace_id: UUID, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    member = authorize(db, workspace_id, actor)
    query = select(Company).where(Company.workspace_id == workspace_id)
    if member.role != "owner":
        query = query.join(CompanyMembership, CompanyMembership.company_id == Company.id).where(
            CompanyMembership.subject == actor.subject
        )
    return db.scalars(query.order_by(Company.name)).all()


@app.post("/v1/workspaces/{workspace_id}/companies", response_model=CompanyOut, status_code=201)
def create_company(workspace_id: UUID, payload: CompanyIn, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, owner=True)
    company = Company(workspace_id=workspace_id, **payload.model_dump())
    db.add(company)
    db.flush()
    audit(db, workspace_id, actor, "create", "company", company.id)
    db.commit()
    return company


@app.get("/v1/workspaces/{workspace_id}/clients", response_model=list[ClientOut])
def clients(workspace_id: UUID, company_id: UUID, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor)
    company_for(db, workspace_id, company_id, actor)
    return db.scalars(select(Client).where(Client.company_id == company_id).order_by(Client.name)).all()


@app.post("/v1/workspaces/{workspace_id}/clients", response_model=ClientOut, status_code=201)
def create_client(workspace_id: UUID, payload: ClientIn, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, write=True)
    company_for(db, workspace_id, payload.company_id, actor, write=True)
    client = Client(**payload.model_dump())
    db.add(client)
    db.flush()
    audit(db, workspace_id, actor, "create", "client", client.id)
    db.commit()
    return client


@app.patch("/v1/workspaces/{workspace_id}/clients/{client_id}", response_model=ClientOut)
def edit_client(workspace_id: UUID, client_id: UUID, payload: ClientPatch,
                db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, write=True)
    client = db.scalar(select(Client).join(Company, Company.id == Client.company_id).where(
        Client.id == client_id, Company.workspace_id == workspace_id))
    if client is None:
        raise HTTPException(status_code=404, detail="Client not found")
    company_for(db, workspace_id, client.company_id, actor, write=True)
    changes = payload.model_dump(exclude_unset=True)
    if not changes or any(value is None for value in changes.values()):
        raise HTTPException(status_code=422, detail="Provide non-null client fields")
    if "name" in changes:
        changes["name"] = changes["name"].strip()
        if not changes["name"]:
            raise HTTPException(status_code=422, detail="Client name is required")
    for key, value in changes.items():
        setattr(client, key, value)
    audit(db, workspace_id, actor, "update", "client", client.id)
    db.commit()
    return client


@app.get("/v1/workspaces/{workspace_id}/projects", response_model=list[ProjectOut])
def projects(workspace_id: UUID, company_id: UUID, include_archived: bool = False, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    member = authorize(db, workspace_id, actor)
    # Project shares do not require access to the full company.
    # DB FORCE RLS enforces the same filter, including direct SQL calls.
    query = select(Project).where(Project.company_id == company_id)
    if member.role != "owner":
        query = query.where(or_(
            Project.id.in_(select(ProjectMembership.project_id).where(
                ProjectMembership.subject == actor.subject)),
            Project.company_id.in_(select(CompanyMembership.company_id).where(
                CompanyMembership.subject == actor.subject)),
        ))
    if db.get_bind().dialect.name != "postgresql":
        company = db.get(Company, company_id)
        if company is None or company.workspace_id != workspace_id:
            raise HTTPException(status_code=404, detail="Company not found in workspace")
    if not include_archived:
        query = query.where(Project.archived_at.is_(None))
    return db.scalars(query.order_by(Project.created_at.desc())).all()


@app.post("/v1/workspaces/{workspace_id}/projects", response_model=ProjectOut, status_code=201)
def create_project(workspace_id: UUID, payload: ProjectIn, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, write=True)
    company_for(db, workspace_id, payload.company_id, actor, write=True)
    if payload.client_id:
        client_for_company(db, payload.company_id, payload.client_id)
    project = Project(**payload.model_dump())
    db.add(project)
    db.flush()
    audit(db, workspace_id, actor, "create", "project", project.id)
    db.commit()
    return project


@app.get("/v1/workspaces/{workspace_id}/projects/{project_id}", response_model=ProjectOut)
def get_project(workspace_id: UUID, project_id: UUID, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    return project_for(db, workspace_id, project_id, actor)


@app.patch("/v1/workspaces/{workspace_id}/projects/{project_id}", response_model=ProjectOut)
def edit_project(workspace_id: UUID, project_id: UUID, payload: ProjectPatch, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, write=True)
    project = project_for(db, workspace_id, project_id, actor, write=True)
    changes = payload.model_dump(exclude_unset=True)
    if "client_id" in changes and changes["client_id"] != project.client_id:
        company_for(db, workspace_id, project.company_id, actor, write=True)
        if changes["client_id"] is not None:
            client_for_company(db, project.company_id, changes["client_id"])
    for key, value in changes.items():
        if key not in ("due_date", "client_id") and value is None:
            raise HTTPException(status_code=422, detail=f"{key} cannot be null")
        setattr(project, key, value)
    audit(db, workspace_id, actor, "update", "project", project.id)
    db.commit()
    return project


@app.put("/v1/workspaces/{workspace_id}/projects/{project_id}/archive", response_model=ProjectOut)
def archive_project(workspace_id: UUID, project_id: UUID, payload: ArchiveIn,
                    db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, owner=True)
    project = project_for(db, workspace_id, project_id, actor, write=True)
    if (project.archived_at is not None) != payload.archived:
        project.archived_at = datetime.now(timezone.utc) if payload.archived else None
        audit(db, workspace_id, actor, "archive" if payload.archived else "restore", "project", project.id)
        db.commit()
    return project


def eligible_task_assignees(db: Session, workspace_id: UUID, project: Project):
    """Only workspace members with current write access to this project."""
    company_editors = select(CompanyMembership.subject).where(
        CompanyMembership.company_id == project.company_id, CompanyMembership.role == "editor")
    project_editors = select(ProjectMembership.subject).where(
        ProjectMembership.project_id == project.id, ProjectMembership.role == "editor")
    return db.scalars(select(Membership).where(
        Membership.workspace_id == workspace_id,
        or_(Membership.role == "owner",
            (Membership.role == "editor") & or_(
                Membership.subject.in_(company_editors), Membership.subject.in_(project_editors)))
    ).order_by(Membership.subject)).all()


def validate_assignment(db: Session, workspace_id: UUID, project: Project,
                        actor: Principal, subject: str | None):
    authorize(db, workspace_id, actor, owner=True)
    if subject is not None and not any(m.subject == subject for m in eligible_task_assignees(db, workspace_id, project)):
        raise HTTPException(status_code=422, detail="Assignee must have project write access")


@app.get("/v1/workspaces/{workspace_id}/projects/{project_id}/task-assignees",
         response_model=list[WorkspaceMemberOut])
def task_assignees(workspace_id: UUID, project_id: UUID,
                   db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, owner=True)
    project = project_for(db, workspace_id, project_id, actor)
    return eligible_task_assignees(db, workspace_id, project)


@app.get("/v1/workspaces/{workspace_id}/my-tasks", response_model=list[MyTaskOut])
def my_tasks(workspace_id: UUID, limit: int = Query(100, ge=1, le=100),
             offset: int = Query(0, ge=0), db: Session = Depends(get_db),
             actor: Principal = Depends(get_principal)):
    """Open tasks assigned to the caller, with current project write access.

    PostgreSQL FORCE RLS scopes both tasks and projects; joining companies
    there would hide project-only guests. The SQLite contract-test adapter
    enforces the equivalent workspace condition explicitly.
    """
    member = authorize(db, workspace_id, actor)
    if member.role not in ("owner", "editor"):
        return []
    query = select(Task, Project.name).join(Project, Project.id == Task.project_id).where(
        Task.assignee_subject == actor.subject, Task.status != "done",
        Task.archived_at.is_(None), Project.archived_at.is_(None))
    if db.get_bind().dialect.name != "postgresql":
        query = query.join(Company, Company.id == Project.company_id).where(
            Company.workspace_id == workspace_id)
    if member.role == "editor":
        company_grants = select(CompanyMembership.company_id).where(
            CompanyMembership.subject == actor.subject, CompanyMembership.role == "editor")
        project_grants = select(ProjectMembership.project_id).where(
            ProjectMembership.subject == actor.subject, ProjectMembership.role == "editor")
        query = query.where(or_(Project.company_id.in_(company_grants), Project.id.in_(project_grants)))
    order = case((Task.priority == "critical", 0), (Task.priority == "high", 1),
                 (Task.priority == "normal", 2), else_=3)
    rows = db.execute(query.order_by(order, Task.due_date.asc().nulls_last(),
                                     Task.created_at, Task.id).offset(offset).limit(limit)).all()
    return [MyTaskOut(**TaskOut.model_validate(task).model_dump(), project_name=name)
            for task, name in rows]


@app.get("/v1/workspaces/{workspace_id}/tasks", response_model=list[TaskOut])
def tasks(workspace_id: UUID, project_id: UUID, include_archived: bool = False, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor)
    project_for(db, workspace_id, project_id, actor)
    query = select(Task).where(Task.project_id == project_id)
    if not include_archived:
        query = query.where(Task.archived_at.is_(None))
    return db.scalars(query.order_by(Task.created_at)).all()


@app.post("/v1/workspaces/{workspace_id}/tasks", response_model=TaskOut, status_code=201)
def create_task(workspace_id: UUID, payload: TaskIn, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, write=True)
    project = project_for(db, workspace_id, payload.project_id, actor, write=True)
    if payload.assignee_subject is not None:
        validate_assignment(db, workspace_id, project, actor, payload.assignee_subject)
    task = Task(**payload.model_dump())
    db.add(task)
    db.flush()
    audit(db, workspace_id, actor, "create", "task", task.id)
    db.commit()
    return task


@app.get("/v1/workspaces/{workspace_id}/tasks/{task_id}", response_model=TaskOut)
def get_task(workspace_id: UUID, task_id: UUID, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    return task_for(db, workspace_id, task_id, actor)


@app.patch("/v1/workspaces/{workspace_id}/tasks/{task_id}", response_model=TaskOut)
def edit_task(workspace_id: UUID, task_id: UUID, payload: TaskPatch, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, write=True)
    task = task_for(db, workspace_id, task_id, actor, write=True)
    changes = payload.model_dump(exclude_unset=True)
    if "assignee_subject" in changes and changes["assignee_subject"] != task.assignee_subject:
        project = project_for(db, workspace_id, task.project_id, actor, write=True)
        validate_assignment(db, workspace_id, project, actor, changes["assignee_subject"])
    for key, value in changes.items():
        if key in ("title", "status", "priority") and value is None:
            raise HTTPException(status_code=422, detail=f"{key} cannot be null")
        setattr(task, key, value)
    audit(db, workspace_id, actor, "update", "task", task.id)
    db.commit()
    return task


@app.put("/v1/workspaces/{workspace_id}/tasks/{task_id}/archive", response_model=TaskOut)
def archive_task(workspace_id: UUID, task_id: UUID, payload: ArchiveIn,
                 db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, owner=True)
    task = task_for(db, workspace_id, task_id, actor, write=True)
    if (task.archived_at is not None) != payload.archived:
        task.archived_at = datetime.now(timezone.utc) if payload.archived else None
        audit(db, workspace_id, actor, "archive" if payload.archived else "restore", "task", task.id)
        db.commit()
    return task


@app.get("/v1/workspaces/{workspace_id}/missions", response_model=list[MissionOut])
def missions(workspace_id: UUID, company_id: UUID, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor)
    company_for(db, workspace_id, company_id, actor)
    return db.scalars(select(Mission).where(Mission.company_id == company_id).order_by(Mission.created_at.desc())).all()


@app.post("/v1/workspaces/{workspace_id}/missions", response_model=MissionOut, status_code=201)
def prepare_mission(workspace_id: UUID, payload: MissionIn, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, write=True)
    company_for(db, workspace_id, payload.company_id, actor, write=True)
    if payload.project_id:
        project = project_for(db, workspace_id, payload.project_id, actor, write=True)
        if project.company_id != payload.company_id:
            raise HTTPException(status_code=422, detail="Project and mission must belong to same company")
    mission = Mission(**payload.model_dump(), status="draft")
    db.add(mission)
    db.flush()
    audit(db, workspace_id, actor, "prepare", "mission", mission.id)
    db.commit()
    return mission


@app.get("/v1/workspaces/{workspace_id}/audit-events", response_model=list[AuditOut])
def audit_events(workspace_id: UUID, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, owner=True)
    return db.scalars(
        select(AuditEvent).where(AuditEvent.workspace_id == workspace_id)
        .order_by(AuditEvent.occurred_at.desc()).limit(100)
    ).all()


@app.get("/v1/workspaces/{workspace_id}/company-memberships", response_model=list[CompanyGrantOut])
def company_grants(workspace_id: UUID, company_id: UUID, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, owner=True)
    authorize_company(db, workspace_id, company_id, actor)
    return db.scalars(select(CompanyMembership).where(CompanyMembership.company_id == company_id)).all()


@app.post("/v1/workspaces/{workspace_id}/company-memberships", response_model=CompanyGrantOut, status_code=201)
def grant_company(workspace_id: UUID, payload: CompanyGrantIn, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, owner=True)
    authorize_company(db, workspace_id, payload.company_id, actor)
    if db.get(Membership, (workspace_id, payload.subject)) is None:
        raise HTTPException(status_code=422, detail="Subject must first belong to this workspace")
    if db.get(CompanyMembership, (payload.company_id, payload.subject)) is not None:
        raise HTTPException(status_code=409, detail="Company membership already exists")
    grant = CompanyMembership(**payload.model_dump())
    db.add(grant); db.flush()
    audit(db, workspace_id, actor, "grant", "company_membership", payload.company_id)
    db.commit()
    return grant


@app.delete("/v1/workspaces/{workspace_id}/company-memberships", status_code=204)
def revoke_company(workspace_id: UUID, company_id: UUID, subject: str, db: Session = Depends(get_db), actor: Principal = Depends(get_principal)):
    authorize(db, workspace_id, actor, owner=True)
    authorize_company(db, workspace_id, company_id, actor)
    grant = db.get(CompanyMembership, (company_id, subject))
    if grant is None:
        raise HTTPException(status_code=404, detail="Company membership not found")
    db.delete(grant)
    audit(db, workspace_id, actor, "revoke", "company_membership", company_id)
    db.commit()
    return None



@app.get("/v1/workspaces/{workspace_id}/members", response_model=list[WorkspaceMemberOut])
def workspace_members(
    workspace_id: UUID, db: Session = Depends(get_db),
    actor: Principal = Depends(get_principal),
):
    authorize(db, workspace_id, actor, owner=True)
    return db.scalars(
        select(Membership).where(Membership.workspace_id == workspace_id)
        .order_by(Membership.role, Membership.subject)
    ).all()


@app.post("/v1/workspaces/{workspace_id}/members", response_model=WorkspaceMemberOut, status_code=201)
def add_workspace_member(
    workspace_id: UUID, payload: WorkspaceMemberIn,
    db: Session = Depends(get_db), actor: Principal = Depends(get_principal),
):
    authorize(db, workspace_id, actor, owner=True)
    subject = str(payload.subject)
    if subject == actor.subject:
        raise HTTPException(status_code=422, detail="Owner cannot self-demote")
    if db.get(Membership, (workspace_id, subject)) is not None:
        raise HTTPException(status_code=409, detail="Workspace member already exists")
    # Only use subject UUIDs obtained from verified Supabase Auth sessions.
    member = Membership(workspace_id=workspace_id, subject=subject, role=payload.role)
    db.add(member)
    db.flush()
    audit(db, workspace_id, actor, "grant", "workspace_membership", workspace_id)
    db.commit()
    return member


@app.delete("/v1/workspaces/{workspace_id}/members/{subject}", status_code=204)
def remove_workspace_member(
    workspace_id: UUID, subject: str, db: Session = Depends(get_db),
    actor: Principal = Depends(get_principal),
):
    authorize(db, workspace_id, actor, owner=True)
    member = db.get(Membership, (workspace_id, subject))
    if member is None:
        raise HTTPException(status_code=404, detail="Workspace member not found")
    if member.role == "owner":
        raise HTTPException(status_code=403, detail="Cannot remove workspace owner")
    company_ids = select(Company.id).where(Company.workspace_id == workspace_id)
    project_ids = select(Project.id).where(Project.company_id.in_(company_ids))
    # Explicitly revoke shares first, so re-inviting doesn't restore old access.
    db.execute(delete(ProjectMembership).where(
        ProjectMembership.subject == subject,
        ProjectMembership.project_id.in_(project_ids),
    ))
    db.execute(delete(CompanyMembership).where(
        CompanyMembership.subject == subject,
        CompanyMembership.company_id.in_(company_ids),
    ))
    db.delete(member)
    audit(db, workspace_id, actor, "revoke", "workspace_membership", workspace_id)
    db.commit()
    return None


@app.get("/v1/workspaces/{workspace_id}/shared-projects", response_model=list[ProjectOut])
def shared_projects(
    workspace_id: UUID, include_archived: bool = False, db: Session = Depends(get_db),
    actor: Principal = Depends(get_principal),
):
    authorize(db, workspace_id, actor)
    query = select(Project).join(ProjectMembership, ProjectMembership.project_id == Project.id).where(
        ProjectMembership.subject == actor.subject)
    if not include_archived:
        query = query.where(Project.archived_at.is_(None))
    projects = db.scalars(query.order_by(Project.created_at.desc())).all()
    if db.get_bind().dialect.name != "postgresql":
        projects = [p for p in projects
                    if db.get(Company, p.company_id).workspace_id == workspace_id]
    return projects


@app.get("/v1/workspaces/{workspace_id}/projects/{project_id}/members",
         response_model=list[ProjectGrantOut])
def project_shares(
    workspace_id: UUID, project_id: UUID, db: Session = Depends(get_db),
    actor: Principal = Depends(get_principal),
):
    authorize(db, workspace_id, actor, owner=True)
    project_for(db, workspace_id, project_id, actor)
    return db.scalars(
        select(ProjectMembership).where(ProjectMembership.project_id == project_id)
        .order_by(ProjectMembership.created_at)
    ).all()


@app.post("/v1/workspaces/{workspace_id}/projects/{project_id}/members",
          response_model=ProjectGrantOut, status_code=201)
def grant_project_share(
    workspace_id: UUID, project_id: UUID, payload: ProjectGrantIn,
    db: Session = Depends(get_db), actor: Principal = Depends(get_principal),
):
    authorize(db, workspace_id, actor, owner=True)
    project_for(db, workspace_id, project_id, actor)
    subject = str(payload.subject)
    member = db.get(Membership, (workspace_id, subject))
    if member is None:
        raise HTTPException(status_code=422, detail="Subject must join workspace first")
    if member.role == "viewer" and payload.role == "editor":
        raise HTTPException(status_code=422, detail="Workspace viewer cannot edit projects")
    if db.get(ProjectMembership, (project_id, subject)) is not None:
        raise HTTPException(status_code=409, detail="Project membership already exists")
    grant = ProjectMembership(project_id=project_id, subject=subject,
                              role=payload.role, granted_by=actor.subject)
    db.add(grant)
    db.flush()
    audit(db, workspace_id, actor, "grant", "project_membership", project_id)
    db.commit()
    return grant


@app.delete("/v1/workspaces/{workspace_id}/projects/{project_id}/members/{subject}",
            status_code=204)
def revoke_project_share(
    workspace_id: UUID, project_id: UUID, subject: str,
    db: Session = Depends(get_db), actor: Principal = Depends(get_principal),
):
    authorize(db, workspace_id, actor, owner=True)
    project_for(db, workspace_id, project_id, actor)
    grant = db.get(ProjectMembership, (project_id, subject))
    if grant is None:
        raise HTTPException(status_code=404, detail="Project membership not found")
    db.delete(grant)
    audit(db, workspace_id, actor, "revoke", "project_membership", project_id)
    db.commit()
    return None

# Business modules are kept outside the core CRUD service for independent evolution.
from app.business_api import router as business_router
app.include_router(business_router)


# Typed software/quote/lesson modules registered before application startup.
from app.operational_api import router as operational_router
app.include_router(operational_router)
