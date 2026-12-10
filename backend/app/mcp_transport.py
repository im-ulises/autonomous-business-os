"""Unmounted MCP SDK transport; trusted verifier/delegation required.

The ASGI factory is for isolated tests and future integration, not a live
OAuth server. Never substitute a browser/API token verifier or implement
the delegate by forwarding the MCP bearer token to a different audience.
"""
import json
from typing import Any, Awaitable, Callable
from urllib.parse import urlsplit
from pydantic import AnyHttpUrl, StrictStr, StrictBool, StrictInt
from mcp.server import MCPServer
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.transport_security import TransportSecuritySettings
from app.mcp_contract import call_read_tool

Delegate = Callable[[AccessToken, str, dict], Awaitable[Any]]
READ_SCOPE = "autonomous.read"
MAX_RESPONSE_BYTES = 128 * 1024

def create_mcp_app(*, issuer: str, resource: str, verifier: TokenVerifier,
                   delegated_get: Delegate, allowed_origins: tuple[str,...]=()):
    parsed=urlsplit(resource)
    auth=urlsplit(issuer)
    if (parsed.scheme!="https" or not parsed.hostname or parsed.path!="/mcp"
            or parsed.query or parsed.fragment or parsed.username or parsed.password
            or auth.scheme!="https" or not auth.hostname or auth.username or auth.password
            or auth.query or auth.fragment or issuer==resource):
        raise ValueError("Explicit HTTPS issuer and MCP resource required")
    for origin in allowed_origins:
        o=urlsplit(origin)
        if o.scheme!="https" or not o.hostname or o.path or o.query or o.fragment or o.username or o.password or "*" in origin:
            raise ValueError("Explicit HTTPS origins only")
    if verifier is None or delegated_get is None:
        raise ValueError("Trusted authentication and delegation required")
    mcp=MCPServer("Autonomous OS",token_verifier=verifier,
        auth=AuthSettings(issuer_url=AnyHttpUrl(issuer),
            resource_server_url=AnyHttpUrl(resource),required_scopes=[READ_SCOPE],
            validate_token_resource=True))

    async def invoke(name: str, args: dict) -> str:
        token=get_access_token()
        if (token is None or str(token.resource)!=resource or not token.subject
                or READ_SCOPE not in token.scopes):
            raise PermissionError("Authenticated read access required")
        try:
            data=await call_read_tool(name,args,scopes=frozenset(token.scopes),
                get_api=lambda path,query:delegated_get(token,path,query))
            encoded=json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":"))
            if len(encoded.encode("utf-8"))>MAX_RESPONSE_BYTES:
                raise ValueError("Response limit exceeded")
            return encoded
        except Exception:
            # Avoid including raw upstream response, credentials or private
            # payloads in tool errors. Cancellation is not swallowed.
            raise RuntimeError("Read operation rejected or unavailable") from None

    @mcp.tool()
    async def list_workspaces() -> str:
        """List the workspaces visible to the authenticated user."""
        return await invoke("list_workspaces",{})
    @mcp.tool()
    async def list_companies(workspace_id: StrictStr) -> str:
        """List accessible companies."""
        return await invoke("list_companies",{"workspace_id":workspace_id})
    @mcp.tool()
    async def list_projects(workspace_id: StrictStr,company_id: StrictStr,include_archived: StrictBool=False) -> str:
        """List accessible projects in a company."""
        return await invoke("list_projects",{"workspace_id":workspace_id,"company_id":company_id,"include_archived":include_archived})
    @mcp.tool()
    async def list_shared_projects(workspace_id: StrictStr,include_archived: StrictBool=False) -> str:
        """List explicitly shared projects."""
        return await invoke("list_shared_projects",{"workspace_id":workspace_id,"include_archived":include_archived})
    @mcp.tool()
    async def get_project(workspace_id: StrictStr,project_id: StrictStr) -> str:
        """Read a project by stable ID."""
        return await invoke("get_project",{"workspace_id":workspace_id,"project_id":project_id})
    @mcp.tool()
    async def list_tasks(workspace_id: StrictStr,project_id: StrictStr,include_archived: StrictBool=False) -> str:
        """List accessible tasks of a project."""
        return await invoke("list_tasks",{"workspace_id":workspace_id,"project_id":project_id,"include_archived":include_archived})
    @mcp.tool()
    async def get_task(workspace_id: StrictStr,task_id: StrictStr) -> str:
        """Read a task by stable ID."""
        return await invoke("get_task",{"workspace_id":workspace_id,"task_id":task_id})
    @mcp.tool()
    async def list_my_tasks(workspace_id: StrictStr,limit: StrictInt=50,offset: StrictInt=0) -> str:
        """List open tasks assigned to the current user."""
        return await invoke("list_my_tasks",{"workspace_id":workspace_id,"limit":limit,"offset":offset})
    @mcp.tool()
    async def list_clients(workspace_id: StrictStr,company_id: StrictStr) -> str:
        """List authorized company clients."""
        return await invoke("list_clients",{"workspace_id":workspace_id,"company_id":company_id})
    @mcp.tool()
    async def list_documents(workspace_id: StrictStr,company_id: StrictStr) -> str:
        """List authorized company documents."""
        return await invoke("list_documents",{"workspace_id":workspace_id,"company_id":company_id})

    return mcp.streamable_http_app(transport_security=TransportSecuritySettings(
        allowed_hosts=[parsed.netloc],allowed_origins=list(allowed_origins)))
