"""Full local MCP SDK -> signed delegation -> actual API -> disposable PostgreSQL.

Only generated fixture users and keys. No network, live credentials, real
OAuth issuer, or actual ChatGPT registration. The database connection uses
a disposable admin login in CI and switches into the restricted API role
through the actual application dependency, not an auth override.
"""
import asyncio
import os
import time
from types import SimpleNamespace
from uuid import uuid4
import httpx
import jwt
import psycopg
import pytest

pytestmark = pytest.mark.usefixtures("migrated_postgres")
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding,PrivateFormat,PublicFormat,NoEncryption
from sqlalchemy import create_engine,text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from app import db
from app.main import app
from app.mcp_auth import ResourceJWTVerifier
from app.mcp_delegate import DelegatedReader
from app.mcp_transport import create_mcp_app
from app.delegation import DELEGATION_TYPE,request_target

ISSUER="https://auth.example.test"
RESOURCE="https://mcp.example.test/mcp"
GATEWAY="https://gateway.example.test"
API="https://api.example.test"

@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"),reason="Requires disposable PostgreSQL")
def test_signed_mcp_calls_preserve_two_user_permissions_and_revocation(monkeypatch):
    url=os.environ["MIGRATION_TEST_DATABASE_URL"]
    wid,cid,shared,private,task=(uuid4() for _ in range(5))
    owner,editor=(str(uuid4()) for _ in range(2))
    with psycopg.connect(url,autocommit=True) as conn:
        conn.execute("INSERT INTO evo_workspaces(id,name) VALUES (%s,'MCP synthetic workspace')",(wid,))
        conn.execute("INSERT INTO evo_memberships(workspace_id,subject,role) VALUES (%s,%s,'owner'),(%s,%s,'editor')",(wid,owner,wid,editor))
        conn.execute("INSERT INTO evo_companies(id,workspace_id,name) VALUES (%s,%s,'Synthetic company')",(cid,wid))
        conn.execute("INSERT INTO evo_projects(id,company_id,name) VALUES (%s,%s,'Shared fixture'),(%s,%s,'Private fixture')",(shared,cid,private,cid))
        conn.execute("INSERT INTO evo_tasks(id,project_id,title) VALUES (%s,%s,'Synthetic task')",(task,shared))
        conn.execute("INSERT INTO evo_project_memberships(project_id,subject,role,granted_by) VALUES (%s,%s,'editor',%s)",(shared,editor,owner))
    engine=create_engine(url.replace("postgresql://","postgresql+psycopg://",1),
        poolclass=QueuePool,pool_size=1,max_overflow=0,connect_args={"prepare_threshold":None})
    factory=sessionmaker(bind=engine,autoflush=False,expire_on_commit=False)
    # Bypass infrastructure provisioning only, preserving actual get_db,
    # SET LOCAL ROLE, signed get_principal, RLS and endpoint authorization.
    with engine.connect() as conn:
        login=conn.scalar(text("SELECT session_user"))
    monkeypatch.setattr(db,"_factory",lambda request:(factory,None,login))
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    signing=key.private_bytes(Encoding.PEM,PrivateFormat.PKCS8,NoEncryption()).decode()
    public=key.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo).decode()
    oauth_key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    for name,value in {
        "JWT_ISSUER":"https://supabase.example.test/auth/v1","JWT_AUDIENCE":"authenticated",
        "JWT_JWKS_URL":"https://supabase.example.test/auth/v1/.well-known/jwks.json",
        "MCP_DELEGATION_ENABLED":"true","MCP_DELEGATION_ISSUER":GATEWAY,
        "MCP_DELEGATION_AUDIENCE":API,"MCP_DELEGATION_PUBLIC_KEY":public
    }.items():monkeypatch.setenv(name,value)
    verifier=ResourceJWTVerifier(issuer=ISSUER,resource=RESOURCE,jwks_url=ISSUER+"/jwks",
        allowed_clients=frozenset({"fixture-client"}))
    monkeypatch.setattr(verifier.jwks,"get_signing_key_from_jwt",
        lambda token:SimpleNamespace(key=oauth_key.public_key(),algorithm_name="RS256"))
    reader=DelegatedReader(issuer=GATEWAY,api_origin=API,resource=RESOURCE,
        signing_key=signing,allowed_clients={"fixture-client"},transport=httpx.ASGITransport(app=app))
    mcp_app=create_mcp_app(issuer=ISSUER,resource=RESOURCE,verifier=verifier,delegated_get=reader)
    def oauth(subject):
        now=int(time.time())
        return jwt.encode({"iss":ISSUER,"aud":RESOURCE,"sub":subject,"iat":now,"exp":now+300,
            "role":"authenticated","scope":"autonomous.read","client_id":"fixture-client"},
            oauth_key,algorithm="RS256",headers={"kid":"fixture"})
    async def scenario():
        # Isolate the verified reader/API hop before exercising SDK framing.
        grant=await verifier.verify_token(oauth(owner))
        assert grant is not None
        direct=await reader(grant,f"/v1/workspaces/{wid}/projects/{private}",{})
        assert direct["name"]=="Private fixture"
        async with mcp_app.router.lifespan_context(mcp_app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=mcp_app),
                    headers={"Authorization":"Bearer "+oauth(owner)},timeout=15) as owner_http:
                async with streamable_http_client(RESOURCE,http_client=owner_http) as (read,write):
                    async with ClientSession(read,write) as session:
                        await session.initialize()
                        tools=await session.list_tools()
                        assert len(tools.tools)==10
                        assert not any(t.name.startswith(("create","update","archive")) for t in tools.tools)
                        result=await session.call_tool("get_project",{"workspace_id":str(wid),"project_id":str(private)})
                        assert not result.is_error and "Private fixture" in str(result.content)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=mcp_app),
                    headers={"Authorization":"Bearer "+oauth(editor)},timeout=15) as editor_http:
                async with streamable_http_client(RESOURCE,http_client=editor_http) as (read,write):
                    async with ClientSession(read,write) as session:
                        await session.initialize()
                        args={"workspace_id":str(wid),"project_id":str(shared)}
                        result=await session.call_tool("get_project",args)
                        assert not result.is_error and "Shared fixture" in str(result.content)
                        result=await session.call_tool("get_project",{**args,"project_id":str(private)})
                        assert result.is_error and "Private fixture" not in str(result.content)
                        result=await session.call_tool("list_clients",{"workspace_id":str(wid),"company_id":str(cid)})
                        assert result.is_error
                        result=await session.call_tool("list_tasks",args)
                        assert not result.is_error and "Synthetic task" in str(result.content)
                        with psycopg.connect(url,autocommit=True) as conn:
                            conn.execute("DELETE FROM evo_project_memberships WHERE project_id=%s AND subject=%s",(shared,editor))
                        result=await session.call_tool("get_project",args)
                        assert result.is_error
        # Direct attempts to reuse delegated assertion for a write fail.
        path=f"/v1/workspaces/{wid}/projects/{shared}"
        now=int(time.time())
        assertion=jwt.encode({"iss":GATEWAY,"aud":API,"sub":owner,"iat":now,"exp":now+30,
            "scope":"autonomous.read","target":request_target("GET",path,b"")},key,
            algorithm="RS256",headers={"typ":DELEGATION_TYPE})
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url=API) as client:
            assert (await client.patch(path,json={"name":"unauthorized"},headers={"Authorization":"Bearer "+assertion})).status_code==401
            response=await client.get(path,headers={"Authorization":"Bearer "+assertion})
            assert response.status_code==200 and response.json()["name"]=="Shared fixture"
            assert response.headers["cache-control"]=="no-store"
    try:
        asyncio.run(asyncio.wait_for(scenario(),timeout=45))
    finally:
        engine.dispose()
