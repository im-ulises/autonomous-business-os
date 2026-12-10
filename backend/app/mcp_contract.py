"""Transport-independent, read-only MCP tool contract.

Not an HTTP server, OAuth implementation or production tool registration.
The future transport MUST verify audience/scope and obtain a delegated API
token for this same user before constructing its request callback.
"""
from dataclasses import dataclass
from typing import Callable, Any
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

class Empty(StrictArgs):
    pass

class Workspace(StrictArgs):
    workspace_id: str

class Company(Workspace):
    company_id: str

class ProjectList(Company):
    include_archived: bool = False

class SharedList(Workspace):
    include_archived: bool = False

class Project(Workspace):
    project_id: str

class TaskList(Project):
    include_archived: bool = False

class Task(Workspace):
    task_id: str

class MyTasks(Workspace):
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=10000)

def uid(value: str) -> str:
    return str(UUID(value))

def workspace(a):
    return "/v1/workspaces/" + uid(a.workspace_id)

@dataclass(frozen=True)
class Tool:
    description: str
    args: type[StrictArgs]
    route: Callable

TOOLS = {
    "list_workspaces": Tool("List workspaces visible to the authenticated user.",Empty,lambda a:("/v1/workspaces",{})),
    "list_companies": Tool("List accessible companies in a workspace.",Workspace,lambda a:(workspace(a)+"/companies",{})),
    "list_projects": Tool("List accessible projects in a specified company.",ProjectList,lambda a:(workspace(a)+"/projects",{"company_id":uid(a.company_id),"include_archived":a.include_archived})),
    "list_shared_projects": Tool("List projects explicitly shared with the authenticated user.",SharedList,lambda a:(workspace(a)+"/shared-projects",{"include_archived":a.include_archived})),
    "get_project": Tool("Get an accessible project by stable ID.",Project,lambda a:(workspace(a)+"/projects/"+uid(a.project_id),{})),
    "list_tasks": Tool("List accessible tasks of one project.",TaskList,lambda a:(workspace(a)+"/tasks",{"project_id":uid(a.project_id),"include_archived":a.include_archived})),
    "get_task": Tool("Get an accessible task by stable ID.",Task,lambda a:(workspace(a)+"/tasks/"+uid(a.task_id),{})),
    "list_my_tasks": Tool("List open assigned tasks for the authenticated user.",MyTasks,lambda a:(workspace(a)+"/my-tasks",{"limit":a.limit,"offset":a.offset})),
    "list_clients": Tool("List clients of a company when the caller has company access.",Company,lambda a:(workspace(a)+"/clients",{"company_id":uid(a.company_id)})),
    "list_documents": Tool("List documents in an authorized company; may include private content.",Company,lambda a:(workspace(a)+"/documents",{"company_id":uid(a.company_id)})),
}

def catalog():
    return [
        {"name":name,"description":tool.description,
         "inputSchema":tool.args.model_json_schema(),
         "annotations":{"readOnlyHint":True,"destructiveHint":False,"openWorldHint":False}}
        for name,tool in TOOLS.items()
    ]

def call_read_tool(name: str, arguments: dict, *, scopes: frozenset[str],
                   get_api: Callable[[str, dict], Any]):
    """Call one fixed API GET. The injected callback owns verified delegation.

    Never accept a token, subject, arbitrary URL, HTTP method or credential
    from tool arguments. Unknown tools and missing scopes fail closed.
    Authorization of the workspace/entity remains with the existing API.
    """
    if "autonomous.read" not in scopes:
        raise PermissionError("Read scope required")
    tool=TOOLS.get(name)
    if tool is None:
        raise ValueError("Unknown or disabled tool")
    if not isinstance(arguments,dict):
        raise ValueError("Tool arguments must be an object")
    parsed=tool.args.model_validate(arguments)
    path,query=tool.route(parsed)
    return get_api(path,query)
