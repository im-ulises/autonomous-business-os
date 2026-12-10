"""Unmounted private Access MCP origin. Cloudflare owns OAuth discovery.

Every request must reach this app through the dedicated Access policy;
assertion verification is defense in depth, not proof of private routing.
SDK handles both protocol eras. No identity or session is cached here.
"""
import json
from urllib.parse import urlsplit
from pydantic import StrictStr, StrictBool, StrictInt
from starlette.responses import Response
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.transport_security import TransportSecuritySettings
from app.mcp_access import AccessIdentity
from app.mcp_delegate import AccessDelegatedReader
from app.mcp_contract import call_read_tool

HEADER="cf-access-jwt-assertion"
READ_SCOPE=frozenset({"autonomous.read"})
MAX_RESPONSE_BYTES=128*1024

class AccessBoundary:
    def __init__(self,app,*,identity,host,origins):
        self.app=app
        self.identity=identity
        self.host=host
        self.origins=origins

    async def __call__(self,scope,receive,send):
        if scope["type"]!="http":
            return await self.app(scope,receive,send)
        headers=scope.get("headers",[])
        def values(name):
            return [v.decode("latin-1") for k,v in headers if k.lower()==name]
        async def reject(status):
            await Response(status_code=status,headers={"Cache-Control":"no-store"})(scope,receive,send)
        if values(b"host")!=[self.host] or scope.get("path")!="/mcp" or scope.get("query_string"):
            return await reject(404)
        origins=values(b"origin")
        if origins and (len(origins)!=1 or origins[0] not in self.origins):
            return await reject(403)
        # Read only; no legacy SSE side channel, session identifier or GET
        # subscription at the private origin. POST is MCP's transport method.
        if scope["method"]!="POST":
            return await reject(405)
        assertions=values(HEADER.encode())
        if len(assertions)!=1 or await self.identity.verify_assertion(assertions[0]) is None:
            return await reject(401)
        # Never forward the opaque OAuth bearer or browser cookies to SDK.
        clean=dict(scope,headers=[(k,v) for k,v in headers if k.lower() not in
            (b"authorization",b"cookie",b"mcp-session-id")])
        async def no_store(message):
            if message["type"]=="http.response.start":
                message=dict(message,headers=[(k,v) for k,v in message.get("headers",[]) if k.lower()!=b"cache-control"]+[(b"cache-control",b"no-store")])
            await send(message)
        await self.app(clean,receive,no_store)

def create_access_mcp(*,resource,identity,reader,allowed_origins=()):
    u=urlsplit(resource)
    if u.scheme!="https" or not u.hostname or u.netloc!=u.hostname or u.path!="/mcp" or u.query or u.fragment:
        raise ValueError("Exact private MCP resource required")
    if not isinstance(identity,AccessIdentity) or not isinstance(reader,AccessDelegatedReader) or reader.identity is not identity or reader.resource!=resource:
        raise ValueError("Matching Access verifier and read signer required")
    for origin in allowed_origins:
        o=urlsplit(origin)
        if o.scheme!="https" or not o.hostname or o.username or o.password or o.path or o.query or o.fragment or "*" in origin:
            raise ValueError("Exact HTTPS origin required")
    mcp=MCPServer("Autonomous OS")

    async def invoke(ctx: Context,name: str,args: dict) -> str:
        try:
            # SDK supplies headers from the actual request, not tool input.
            # Reader verifies the signature AGAIN immediately before signing.
            headers=ctx.headers or {}
            assertion=next((v for k,v in headers.items() if k.lower()==HEADER),None)
            if not assertion:
                raise PermissionError("Access assertion required")
            result=await call_read_tool(name,args,scopes=READ_SCOPE,
                get_api=lambda path,query:reader(assertion,path,query))
            encoded=json.dumps(result,ensure_ascii=False,allow_nan=False,separators=(",",":"))
            if len(encoded.encode("utf-8"))>MAX_RESPONSE_BYTES:
                raise ValueError("Response limit exceeded")
            return encoded
        except Exception:
            raise RuntimeError("Read operation rejected or unavailable") from None

    @mcp.tool()
    async def list_workspaces(ctx: Context) -> str:
        """List the workspaces visible to the authenticated user."""
        return await invoke(ctx,"list_workspaces",{})
    @mcp.tool()
    async def list_companies(workspace_id: StrictStr,ctx: Context) -> str:
        """List accessible companies."""
        return await invoke(ctx,"list_companies",{"workspace_id":workspace_id})
    @mcp.tool()
    async def list_projects(workspace_id: StrictStr,company_id: StrictStr,ctx: Context,include_archived: StrictBool=False) -> str:
        """List accessible projects in a company."""
        return await invoke(ctx,"list_projects",{"workspace_id":workspace_id,"company_id":company_id,"include_archived":include_archived})
    @mcp.tool()
    async def list_shared_projects(workspace_id: StrictStr,ctx: Context,include_archived: StrictBool=False) -> str:
        """List explicitly shared projects."""
        return await invoke(ctx,"list_shared_projects",{"workspace_id":workspace_id,"include_archived":include_archived})
    @mcp.tool()
    async def get_project(workspace_id: StrictStr,project_id: StrictStr,ctx: Context) -> str:
        """Read a project by stable ID."""
        return await invoke(ctx,"get_project",{"workspace_id":workspace_id,"project_id":project_id})
    @mcp.tool()
    async def list_tasks(workspace_id: StrictStr,project_id: StrictStr,ctx: Context,include_archived: StrictBool=False) -> str:
        """List accessible tasks of a project."""
        return await invoke(ctx,"list_tasks",{"workspace_id":workspace_id,"project_id":project_id,"include_archived":include_archived})
    @mcp.tool()
    async def get_task(workspace_id: StrictStr,task_id: StrictStr,ctx: Context) -> str:
        """Read a task by stable ID."""
        return await invoke(ctx,"get_task",{"workspace_id":workspace_id,"task_id":task_id})
    @mcp.tool()
    async def list_my_tasks(workspace_id: StrictStr,ctx: Context,limit: StrictInt=50,offset: StrictInt=0) -> str:
        """List open tasks assigned to the current user."""
        return await invoke(ctx,"list_my_tasks",{"workspace_id":workspace_id,"limit":limit,"offset":offset})
    @mcp.tool()
    async def list_clients(workspace_id: StrictStr,company_id: StrictStr,ctx: Context) -> str:
        """List authorized company clients."""
        return await invoke(ctx,"list_clients",{"workspace_id":workspace_id,"company_id":company_id})
    @mcp.tool()
    async def list_documents(workspace_id: StrictStr,company_id: StrictStr,ctx: Context) -> str:
        """List authorized company documents."""
        return await invoke(ctx,"list_documents",{"workspace_id":workspace_id,"company_id":company_id})

    app=mcp.streamable_http_app(stateless_http=True,json_response=True,
        transport_security=TransportSecuritySettings(allowed_hosts=[u.netloc],allowed_origins=list(allowed_origins)))
    app.add_middleware(AccessBoundary,identity=identity,host=u.netloc,origins=frozenset(allowed_origins))
    return app
