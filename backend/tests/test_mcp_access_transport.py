"""Synthetic Cloudflare signed assertions across actual SDK HTTP requests."""
import asyncio
import json
import time
from uuid import uuid4
import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding,PrivateFormat,NoEncryption
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from app.mcp_access import AccessIdentity
from app.mcp_delegate import AccessDelegatedReader
from app.mcp_access_transport import create_access_mcp
from app.delegation import verify_assertion
from cryptography.hazmat.primitives.serialization import PublicFormat

ISSUER="https://synthetic.cloudflareaccess.com"
RESOURCE="https://mcp.example.test/mcp"
API="https://api.example.test"
GATEWAY="https://gateway.example.test"
AUD="fixture-access-audience"

@pytest.fixture
def setup():
    owner,editor=str(uuid4()),str(uuid4())
    edge=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    signing=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    jwk=json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(edge.public_key()))
    jwk.update(kid="fixture-key",alg="RS256",use="sig")
    identity=AccessIdentity(issuer=ISSUER,audience=AUD,
        subject_map={"edge-owner":owner,"edge-editor":editor},
        transport=httpx.MockTransport(lambda req:httpx.Response(200,json={"keys":[jwk]})))
    def mint(source,aud=AUD):
        now=int(time.time())
        return jwt.encode({"iss":ISSUER,"aud":[aud],"sub":source,
            "email":"synthetic@example.test","type":"app","iat":now,"exp":now+300},
            edge,algorithm="RS256",headers={"kid":"fixture-key"})
    calls=[]
    public=signing.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo).decode()
    def upstream(req):
        subject=verify_assertion(req.headers["Authorization"].removeprefix("Bearer "),
            issuer=GATEWAY,audience=API,public_key=public,method=req.method,
            path=req.url.path,query=req.url.query)
        calls.append(subject)
        return httpx.Response(200,json={"subject":subject})
    reader=AccessDelegatedReader(identity=identity,issuer=GATEWAY,api_origin=API,resource=RESOURCE,
        signing_key=signing.private_bytes(Encoding.PEM,PrivateFormat.PKCS8,NoEncryption()).decode(),
        transport=httpx.MockTransport(upstream))
    return create_access_mcp(resource=RESOURCE,identity=identity,reader=reader),mint,calls,owner,editor

def test_access_sdk_calls_use_distinct_verified_subjects(setup):
    app,mint,calls,owner,editor=setup
    async def scenario():
        async with app.router.lifespan_context(app):
            async def client_call(source,expected):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                    headers={"Cf-Access-Jwt-Assertion":mint(source),"Authorization":"Bearer opaque-fixture"},timeout=10) as http:
                    async with streamable_http_client(RESOURCE,http_client=http) as (read,write):
                        async with ClientSession(read,write) as session:
                            await session.initialize()
                            result=await session.list_tools()
                            assert len(result.tools)==10
                            r=await session.call_tool("list_workspaces",{})
                            assert not r.is_error and expected in str(r.content)
            await client_call("edge-owner",owner)
            await client_call("edge-editor",editor)
    asyncio.run(asyncio.wait_for(scenario(),timeout=30))
    assert calls==[owner,editor]

def test_missing_invalid_duplicate_and_wrong_host_assertions_denied(setup):
    app,mint,calls,_,_=setup
    async def scenario():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
                for headers in [
                    {"Authorization":"Bearer opaque-only"},
                    {"Cf-Access-Jwt-Assertion":mint("unknown")},
                    {"Cf-Access-Jwt-Assertion":mint("edge-owner","web-ui")},
                    [("Cf-Access-Jwt-Assertion",mint("edge-owner")),("Cf-Access-Jwt-Assertion",mint("edge-editor"))],
                ]:
                    r=await client.post(RESOURCE,headers=headers,json={})
                    assert r.status_code==401
                    assert r.headers["cache-control"]=="no-store"
                r=await client.post("https://wrong.example.test/mcp",
                    headers={"Cf-Access-Jwt-Assertion":mint("edge-owner")},json={})
                assert r.status_code==404
                r=await client.post(RESOURCE,headers={"Cf-Access-Jwt-Assertion":mint("edge-owner"),
                    "Origin":"https://wrong.example.test"},json={})
                assert r.status_code==403
    asyncio.run(scenario())
    assert not calls
