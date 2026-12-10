"""Real synthetic signatures; no actual gateway, credentials or network."""
import asyncio
import time
from types import SimpleNamespace
from uuid import uuid4
import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, PublicFormat, NoEncryption
from fastapi import HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from app.delegation import DELEGATION_TYPE,request_target,verify_assertion
from app.mcp_delegate import DelegatedReader
from app.security import get_principal

ISSUER="https://gateway.example.test"
API="https://api.example.test"
RESOURCE="https://mcp.example.test/mcp"
SUB=str(uuid4())
PATH="/v1/workspaces/"+str(uuid4())+"/projects"
QUERY=("company_id="+str(uuid4())).encode()

@pytest.fixture
def keys():
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    return key,key.private_bytes(Encoding.PEM,PrivateFormat.PKCS8,NoEncryption()).decode(),key.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo).decode()

def mint(key, **updates):
    now=int(time.time())
    claims={"iss":ISSUER,"aud":API,"sub":SUB,"iat":now,"exp":now+30,
            "scope":"autonomous.read","target":request_target("GET",PATH,QUERY)}
    return jwt.encode({**claims,**updates},key,algorithm="RS256",headers={"typ":DELEGATION_TYPE})

def verify(token,public,method="GET",path=PATH,query=QUERY):
    return verify_assertion(token,issuer=ISSUER,audience=API,public_key=public,
                            method=method,path=path,query=query)

def test_assertion_bound_to_exact_read_request(keys):
    key,_,public=keys
    token=mint(key)
    assert verify(token,public)==SUB
    for method,path,query in [("POST",PATH,QUERY),("GET",PATH,b""),("GET",PATH+"/members",QUERY),("GET","/v1/workspaces",b"")]:
        with pytest.raises(ValueError):
            verify(token,public,method,path,query)

@pytest.mark.parametrize("changes",[{"aud":"authenticated"},{"iss":"https://evil.example.test"},{"scope":"autonomous.write"},{"sub":"owner"},{"exp":1},{"iat":1}])
def test_invalid_claims(keys,changes):
    key,_,public=keys
    with pytest.raises((ValueError,jwt.PyJWTError)):
        verify(mint(key,**changes),public)

def test_signature_isolation(keys):
    key,_,public=keys
    other=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    with pytest.raises(jwt.PyJWTError):
        verify(mint(other),public)

def test_real_auth_dependency_disabled_by_default_and_read_only(keys,monkeypatch):
    key,_,public=keys
    env=SimpleNamespace(JWT_ISSUER="https://supabase.example.test/auth/v1",JWT_AUDIENCE="authenticated",
        JWT_JWKS_URL="https://supabase.example.test/auth/v1/.well-known/jwks.json",
        MCP_DELEGATION_ISSUER=ISSUER,MCP_DELEGATION_AUDIENCE=API,MCP_DELEGATION_PUBLIC_KEY=public)
    credentials=HTTPAuthorizationCredentials(scheme="Bearer",credentials=mint(key))
    req=Request({"type":"http","method":"GET","path":PATH,"headers":[],"query_string":QUERY,"scheme":"https","env":env})
    with pytest.raises(HTTPException) as exc:
        asyncio.run(get_principal(req,credentials))
    assert exc.value.status_code==401
    env.MCP_DELEGATION_ENABLED="true"
    p=asyncio.run(get_principal(req,credentials))
    assert p.subject==SUB and p.delegated_read_only
    req.scope["method"]="PATCH"
    with pytest.raises(HTTPException) as exc:
        asyncio.run(get_principal(req,credentials))
    assert exc.value.status_code==401

def test_gateway_mints_separate_token_and_does_not_follow_redirect(keys):
    _,private,public=keys
    seen=[]
    def handler(req):
        seen.append(req)
        auth=req.headers["Authorization"].removeprefix("Bearer ")
        assert auth!="original-mcp-token"
        assert verify(auth,public,query=req.url.query)==SUB
        return httpx.Response(200,json={"ok":True})
    grant=SimpleNamespace(resource=RESOURCE,client_id="client",scopes=["autonomous.read"],
        subject=SUB,expires_at=int(time.time())+60,token="original-mcp-token")
    reader=DelegatedReader(issuer=ISSUER,api_origin=API,resource=RESOURCE,
        signing_key=private,allowed_clients={"client"},transport=httpx.MockTransport(handler))
    assert asyncio.run(reader(grant,PATH,{"company_id":QUERY.decode().split("=")[1]}))=={"ok":True}
    assert len(seen)==1
    def redirect(req):
        seen.append(req)
        return httpx.Response(302,headers={"Location":"https://evil.example.test"})
    reader.transport=httpx.MockTransport(redirect)
    with pytest.raises(PermissionError):
        asyncio.run(reader(grant,PATH,{}))
    assert len(seen)==2
    grant.expires_at=1
    with pytest.raises(PermissionError):
        asyncio.run(reader(grant,PATH,{}))
    assert len(seen)==2
