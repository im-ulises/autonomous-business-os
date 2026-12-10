/**
 * Typed opt-in adapter for the independent FastAPI service.
 *
 * This file is deliberately NOT wired into OperatingConsole until real OIDC
 * login and migration preview are verified. Never pass a service_role token
 * or DATABASE_URL to the browser.
 */
import type { Client, Company, Mission, Project } from "./types";

export type ApiCompany = {
  id: string; workspace_id: string; name: string; short: string;
  description: string; accent: string; created_at: string;
};
export type ApiClient = {
  id: string; company_id: string; name: string; notes: string;
  description: string; industry: string; brand_color: string;
  website: string; contact_name: string; contact_email: string;
  contact_phone: string; created_at: string;
};
export type ApiClientPatch = Partial<Omit<ApiClient, "id" | "company_id" | "created_at">>;
export type ApiClientCreate = Pick<ApiClient,"company_id" | "name"> & ApiClientPatch;
export type ApiSoftwareReview = {id:string;milestone_id:string;level:"implemented"|"staging"|"accepted";summary:string;evidence_url:string;reviewer_subject:string;reviewed_at:string};
export type ApiSoftwareMilestoneInput = {title:string;deliverable:string;due_date:string|null;done:boolean};
export type ApiSoftwarePhaseInput = {title:string;description:string;status:"pending"|"active"|"review"|"blocked"|"done";milestones:ApiSoftwareMilestoneInput[]};
export type ApiSoftwareInput = {company_id:string;client_id:string|null;name:string;description:string;owner:string;stack:string;repo_url:string;spec_url:string;start_date:string|null;target_date:string|null;status:"planning"|"building"|"at_risk"|"paused"|"delivered";next_action:string;notes:string;phases:ApiSoftwarePhaseInput[]};
export type ApiSoftwareMilestone = ApiSoftwareMilestoneInput & {id:string;reviews:ApiSoftwareReview[]};
export type ApiSoftware = Omit<ApiSoftwareInput,"phases"> & {id:string;phases:Array<Omit<ApiSoftwarePhaseInput,"milestones"> & {id:string;milestones:ApiSoftwareMilestone[]}>};
export type ApiQuoteLine = {description:string;details:string;quantity:string;unit:string;unit_price:string};
export type ApiQuoteInput = {
  company_id:string;client_id:string|null;template_id:string|null;quote_number:string;title:string;
  client_name:string;client_contact:string;issue_date:string|null;valid_until:string|null;currency:"MXN"|"USD";
  introduction:string;scope:string;deliverables:string;timeline:string;terms:string;exclusions:string;notes:string;
  tax_percent:string;deposit_percent:string;items:ApiQuoteLine[];
};
export type ApiQuote = Omit<ApiQuoteInput,"items"|"tax_percent"|"deposit_percent"> & {
  id:string;revision:number;status:"draft"|"review"|"approved";items:Array<Omit<ApiQuoteLine,"quantity"|"unit_price"> & {quantity:string|number;unit_price:string|number;id:string}>;
  tax_percent:string|number;deposit_percent:string|number;subtotal:number|string;tax_amount:number|string;total:number|string;
};
export type ApiQuoteTemplate = {id:string;company_id:string;name:string;layout:"editorial"|"classic";default_currency:"MXN"|"USD";default_tax_percent:string|number;default_deposit_percent:string|number};
export type ApiDepartment = {id:string;company_id:string;name:string;context:Record<string,unknown>;revision:number;updated_at:string};
export type ApiLesson = {
  id:string;department_id:string;category:"worked"|"failed"|"insight"|"decision";
  title:string;situation:string;outcome:string;learning:string;evidence_url:string;
  observed_at:string|null;status:"draft"|"approved"|"rejected";reviewed_by:string;reviewed_at:string|null;
};
export type ApiLessonCreate = Pick<ApiLesson,"category"|"title"|"situation"|"outcome"|"learning"|"evidence_url">;
export type ApiDocument = {
  id: string; company_id: string; project_id: string | null;
  title: string; markdown: string; revision: number; created_at: string; updated_at: string;
};
export type ApiBrandSheet = {
  id: string; company_id: string; client_id: string | null;
  title: string; guide: Record<string, unknown>; revision: number; updated_at: string;
};
export type ApiProject = {
  id: string; company_id: string; name: string; description: string;
  stage: Project["stage"]; created_at: string; archived_at: string | null;
  priority: "low" | "normal" | "high" | "critical";
  due_date?: string | null; client_id?: string | null; updated_at: string;
};
export type ApiTask = {
  id: string; project_id: string; title: string;
  status: "todo" | "doing" | "blocked" | "done";
  priority: ApiProject["priority"];
  assignee_subject: string | null;
  archived_at: string | null;
  due_date?: string | null; created_at: string; updated_at: string;
};
export type ApiMyTask = ApiTask & {project_name: string};
export type ApiProjectDetails = {
  project_id: string; priority: ApiProject["priority"];
  stage_override: ApiProject["stage"]; client_id: string | null; due_date: string | null;
  brief: string; notes: string; updated_at: string;
  tasks: {id: string; title: string; done: boolean}[];
};
export type ApiProjectNotesPatch = Partial<Pick<ApiProjectDetails, "brief" | "notes">>;

export type ApiProjectPatch = Partial<Pick<ApiProject,
  "name" | "description" | "stage" | "priority" | "due_date" | "client_id"
>>;
export type ApiTaskPatch = Partial<Pick<ApiTask, "title" | "status" | "due_date" | "assignee_subject" | "priority">>;
export type ApiProjectCreate = Pick<ApiProject, "company_id" | "name"> & ApiProjectPatch;
export type ApiTaskCreate = Pick<ApiTask, "project_id" | "title"> & Pick<Partial<ApiTask>, "due_date" | "assignee_subject" | "priority">;

export type ApiMission = {
  id: string; company_id: string; project_id?: string | null;
  title: string; outcome: string; assignee: Mission["assignee"];
  planning_state: Mission["status"];
  executor_hint: "unassigned" | "forge" | "crobi_marketing" | "human";
  status: "draft" | "approved" | "submitted" | "running" | "succeeded" | "failed";
  created_at: string;
};

export function companyFromApi(row: ApiCompany): Company {
  return {
    id: row.id, name: row.name, short: row.short,
    description: row.description, accent: row.accent,
  };
}
export function clientFromApi(row: ApiClient): Client {
  return {
    id: row.id, companyId: row.company_id, name: row.name,
    description: row.description, industry: row.industry,
    brandColor: row.brand_color, website: row.website,
    contactName: row.contact_name, contactEmail: row.contact_email,
    contactPhone: row.contact_phone,
  };
}
export function projectFromApi(row: ApiProject): Project {
  return {
    id: row.id, companyId: row.company_id, name: row.name,
    description: row.description, stage: row.stage, createdAt: row.created_at,
  };
}
export function missionFromApi(row: ApiMission): Mission {
  return {
    id: row.id, companyId: row.company_id,
    projectId: row.project_id ?? undefined,
    title: row.title, outcome: row.outcome, assignee: row.assignee,
    status: row.planning_state, createdAt: row.created_at,
  };
}

export type ApiWorkspaceMember = {
  workspace_id: string;
  subject: string;
  role: "owner" | "editor" | "viewer";
};
export type ApiProjectMember = {
  project_id: string;
  subject: string;
  role: "editor" | "viewer";
  granted_by: string;
  created_at: string;
};

export type TokenProvider = () => Promise<string>;

export class AutonomousApiClient {
  private base: URL;
  private tokenProvider: TokenProvider;

  constructor(baseUrl: string, tokenProvider: TokenProvider) {
    const base = new URL(baseUrl);
    if (base.protocol !== "https:" &&
      !(base.protocol === "http:" && ["localhost", "127.0.0.1"].includes(base.hostname))) {
      throw new Error("Business OS API must use HTTPS outside localhost");
    }
    this.base = base;
    this.tokenProvider = tokenProvider;
  }

  private async request<T>(relativePath: string, method = "GET", payload?: unknown): Promise<T> {
    const token = await this.tokenProvider();
    if (!token) throw new Error("User access token required");
    const url = new URL(relativePath.replace(/^\//, ""), this.base.href.replace(/\/?$/, "/"));
    if (url.origin !== this.base.origin) throw new Error("Cross-origin API URL rejected");

    const result = await fetch(url.toString(), {
      method,
      headers: {
        Authorization: "Bearer " + token,
        ...(payload === undefined ? {} : {"Content-Type": "application/json"}),
      },
      body: payload === undefined ? undefined : JSON.stringify(payload),
      cache: "no-store",
      credentials: "omit",
      redirect: "error",
    });
    if (result.status === 409) throw new Error("Conflicto de revisión: hay una versión más reciente. Conserva tu borrador y actualiza antes de guardar.");
    if (!result.ok) throw new Error("Business OS API responded " + result.status);
    if (result.status === 204) return undefined as T;
    return result.json() as Promise<T>;
  }

  listWorkspaces() {
    return this.request<Array<{id:string; name:string; role:string}>>("v1/workspaces");
  }

  listWorkspaceMembers(workspaceId: string) {
    return this.request<ApiWorkspaceMember[]>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/members");
  }
  addWorkspaceMember(workspaceId: string, subject: string, role: "editor" | "viewer") {
    return this.request<ApiWorkspaceMember>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/members",
      "POST", {subject, role});
  }
  removeWorkspaceMember(workspaceId: string, subject: string) {
    return this.request<void>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/members/" + encodeURIComponent(subject), "DELETE");
  }
  listSharedProjects(workspaceId: string, includeArchived = false) {
    return this.request<ApiProject[]>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/shared-projects?include_archived=" + includeArchived);
  }
  listProjectMembers(workspaceId: string, projectId: string) {
    return this.request<ApiProjectMember[]>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/projects/" + encodeURIComponent(projectId) + "/members");
  }
  shareProject(workspaceId: string, projectId: string, subject: string, role: "editor" | "viewer") {
    return this.request<ApiProjectMember>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/projects/" + encodeURIComponent(projectId) + "/members", "POST", {subject, role});
  }
  unshareProject(workspaceId: string, projectId: string, subject: string) {
    return this.request<void>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/projects/" + encodeURIComponent(projectId) + "/members/" + encodeURIComponent(subject), "DELETE");
  }

  createCompany(workspaceId: string, name: string) {
    return this.request<ApiCompany>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/companies", "POST", {name});
  }
  createProject(workspaceId: string, companyId: string, name: string) {
    return this.createProjectWithDetails(workspaceId, {company_id: companyId, name});
  }
  createProjectWithDetails(workspaceId: string, payload: ApiProjectCreate) {
    return this.request<ApiProject>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/projects", "POST", payload);
  }
  getProjectDetails(workspaceId: string, projectId: string) {
    return this.request<ApiProjectDetails>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/project-details/" + encodeURIComponent(projectId));
  }
  updateProjectNotes(workspaceId: string, projectId: string, patch: ApiProjectNotesPatch) {
    return this.request<{project_id: string; updated: boolean}>("v1/workspaces/" +
      encodeURIComponent(workspaceId) + "/project-details/" + encodeURIComponent(projectId), "PATCH", patch);
  }
  getProject(workspaceId: string, projectId: string) {
    return this.request<ApiProject>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/projects/" + encodeURIComponent(projectId));
  }
  updateProject(workspaceId: string, projectId: string, patch: ApiProjectPatch) {
    return this.request<ApiProject>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/projects/" + encodeURIComponent(projectId), "PATCH", patch);
  }
  archiveProject(workspaceId: string, projectId: string, archived: boolean) {
    return this.request<ApiProject>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/projects/" + encodeURIComponent(projectId) + "/archive", "PUT", {archived});
  }
  archiveTask(workspaceId: string, taskId: string, archived: boolean) {
    return this.request<ApiTask>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/tasks/" + encodeURIComponent(taskId) + "/archive", "PUT", {archived});
  }
  listMyTasks(workspaceId: string, limit = 100, offset = 0) {
    return this.request<ApiMyTask[]>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/my-tasks?limit=" + encodeURIComponent(limit) + "&offset=" + encodeURIComponent(offset));
  }
  listTaskAssignees(workspaceId: string, projectId: string) {
    return this.request<ApiWorkspaceMember[]>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/projects/" + encodeURIComponent(projectId) + "/task-assignees");
  }
  listTasks(workspaceId: string, projectId: string, includeArchived = false) {
    return this.request<ApiTask[]>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/tasks?project_id=" + encodeURIComponent(projectId) + "&include_archived=" + includeArchived);
  }
  createTask(workspaceId: string, projectId: string, title: string) {
    return this.createTaskWithDetails(workspaceId, {project_id: projectId, title});
  }
  createTaskWithDetails(workspaceId: string, payload: ApiTaskCreate) {
    return this.request<ApiTask>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/tasks", "POST", payload);
  }
  updateTask(workspaceId: string, taskId: string, status: ApiTask["status"]) {
    return this.updateTaskDetails(workspaceId, taskId, {status});
  }
  getTask(workspaceId: string, taskId: string) {
    return this.request<ApiTask>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/tasks/" + encodeURIComponent(taskId));
  }
  updateTaskDetails(workspaceId: string, taskId: string, patch: ApiTaskPatch) {
    return this.request<ApiTask>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/tasks/" + encodeURIComponent(taskId), "PATCH", patch);
  }
  listDepartments(workspaceId:string,companyId:string) {
    return this.request<ApiDepartment[]>("v1/workspaces/"+encodeURIComponent(workspaceId)+"/departments?company_id="+encodeURIComponent(companyId));
  }
  createDepartment(workspaceId:string,payload:{company_id:string;name:string;data:Record<string,unknown>}) {
    return this.request<ApiDepartment>("v1/workspaces/"+encodeURIComponent(workspaceId)+"/departments","POST",payload);
  }
  updateDepartment(workspaceId:string,id:string,payload:{revision:number;name:string;data:Record<string,unknown>}) {
    return this.request<ApiDepartment>("v1/workspaces/"+encodeURIComponent(workspaceId)+"/departments/"+encodeURIComponent(id),"PATCH",payload);
  }
  listLessons(workspaceId:string,id:string) {
    return this.request<ApiLesson[]>("v1/workspaces/"+encodeURIComponent(workspaceId)+"/departments/"+encodeURIComponent(id)+"/lessons");
  }
  createLesson(workspaceId:string,id:string,payload:ApiLessonCreate) {
    return this.request<ApiLesson>("v1/workspaces/"+encodeURIComponent(workspaceId)+"/departments/"+encodeURIComponent(id)+"/lessons","POST",payload);
  }
  reviewLesson(workspaceId:string,id:string,payload:{status:"approved"|"rejected";evidence_url:string}) {
    return this.request<ApiLesson>("v1/workspaces/"+encodeURIComponent(workspaceId)+"/department-lessons/"+encodeURIComponent(id)+"/review","POST",payload);
  }
  listDocuments(workspaceId: string, companyId: string) {
    return this.request<ApiDocument[]>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/documents?company_id=" + encodeURIComponent(companyId));
  }
  createDocument(workspaceId: string, payload: Pick<ApiDocument,"company_id"|"title"|"markdown"> & {project_id?:string|null}) {
    return this.request<ApiDocument>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/documents","POST",payload);
  }
  updateDocument(workspaceId: string, id: string, patch: {revision:number;title?:string;markdown?:string}) {
    return this.request<ApiDocument>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/documents/" + encodeURIComponent(id),"PATCH",patch);
  }
  listBrandSheets(workspaceId: string, companyId: string) {
    return this.request<ApiBrandSheet[]>("v1/workspaces/" + encodeURIComponent(workspaceId) +
      "/brand-sheets?company_id=" + encodeURIComponent(companyId));
  }
  createBrandSheet(workspaceId: string, payload: {company_id:string;client_id?:string|null;name:string;data:Record<string,unknown>}) {
    return this.request<ApiBrandSheet>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/brand-sheets","POST",payload);
  }
  updateBrandSheet(workspaceId: string, id: string, patch: {revision:number;name?:string;data?:Record<string,unknown>}) {
    return this.request<ApiBrandSheet>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/brand-sheets/" + encodeURIComponent(id),"PATCH",patch);
  }
  listCompanies(workspaceId: string) {
    return this.request<ApiCompany[]>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/companies");
  }
  createClient(workspaceId: string, payload: ApiClientCreate) {
    return this.request<ApiClient>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/clients", "POST", payload);
  }
  updateClient(workspaceId: string, clientId: string, patch: ApiClientPatch) {
    return this.request<ApiClient>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/clients/" + encodeURIComponent(clientId), "PATCH", patch);
  }
  listClients(workspaceId: string, companyId: string) {
    return this.request<ApiClient[]>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/clients?company_id=" + encodeURIComponent(companyId));
  }
  listProjects(workspaceId: string, companyId: string, includeArchived = false) {
    return this.request<ApiProject[]>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/projects?company_id=" + encodeURIComponent(companyId) + "&include_archived=" + includeArchived);
  }
  listMissions(workspaceId: string, companyId: string) {
    return this.request<ApiMission[]>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/missions?company_id=" + encodeURIComponent(companyId));
  }
  createSoftware(workspaceId:string,payload:ApiSoftwareInput) {
    return this.request<ApiSoftware>("v1/workspaces/"+encodeURIComponent(workspaceId)+"/software-products","POST",payload);
  }
  setMilestoneProgress(workspaceId:string,id:string,done:boolean) {
    return this.request<Omit<ApiSoftwareMilestone,"reviews">>("v1/workspaces/"+encodeURIComponent(workspaceId)+"/software-milestones/"+encodeURIComponent(id)+"/progress","PATCH",{done});
  }
  reviewSoftwareMilestone(workspaceId:string,id:string,payload:Pick<ApiSoftwareReview,"level"|"summary"|"evidence_url">) {
    return this.request<ApiSoftwareReview>("v1/workspaces/"+encodeURIComponent(workspaceId)+"/software-milestones/"+encodeURIComponent(id)+"/reviews","POST",payload);
  }
  listSoftwareProducts(workspaceId: string, companyId: string) {
    return this.request<ApiSoftware[]>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/software-products?company_id=" + encodeURIComponent(companyId));
  }
  listQuoteTemplates(workspaceId:string,companyId:string) {
    return this.request<ApiQuoteTemplate[]>("v1/workspaces/"+encodeURIComponent(workspaceId)+"/proposal-templates?company_id="+encodeURIComponent(companyId));
  }
  createQuoteTemplate(workspaceId:string,payload:{company_id:string;name:string;layout:"editorial"|"classic";default_currency:"MXN"|"USD";default_tax_percent:string;default_deposit_percent:string}) {
    return this.request<ApiQuoteTemplate>("v1/workspaces/"+encodeURIComponent(workspaceId)+"/proposal-templates","POST",payload);
  }
  createQuote(workspaceId:string,payload:ApiQuoteInput) {
    return this.request<ApiQuote>("v1/workspaces/"+encodeURIComponent(workspaceId)+"/quotes","POST",payload);
  }
  updateQuote(workspaceId:string,id:string,payload:ApiQuoteInput & {revision:number}) {
    return this.request<ApiQuote>("v1/workspaces/"+encodeURIComponent(workspaceId)+"/quotes/"+encodeURIComponent(id),"PUT",payload);
  }
  approveQuote(workspaceId:string,id:string,payload:{revision:number;evidence_url:string;summary:string}) {
    return this.request<{status:"approved";approval_id:string;revision:number}>("v1/workspaces/"+encodeURIComponent(workspaceId)+"/quotes/"+encodeURIComponent(id)+"/approve","POST",payload);
  }
  listQuotes(workspaceId: string, companyId: string) {
    return this.request<ApiQuote[]>("v1/workspaces/" + encodeURIComponent(workspaceId) + "/quotes?company_id=" + encodeURIComponent(companyId));
  }
}
