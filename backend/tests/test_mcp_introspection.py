import asyncio
import time
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
from app.mcp_introspection import ActiveGrant,LiveGrantVerifier

ISSUER="https://issuer.example.test"
ENDPOINT=ISSUER+"/introspect"
RESOURCE="https://mcp.example.test/mcp"

@pytest.fixture
def setup():
    grant=SimpleNamespace(token="synthetic-access",subject="synthetic-user",
        resource=RESOURCE,client_id="registered-client",scopes=["autonomous.read"],
        expires_at=int(time.time())+300)
    data={"active":True,"iss":ISSUER,"sub":grant.subject,"aud":RESOURCE,
        "client_id":grant.client_id,"scope":"autonomous.read","exp":grant.expires_at}
    requests=[]
    def handler(req):
        requests.append(req)
        assert str(req.url)==ENDPOINT and req.method=="POST"
        assert req.headers["authorization"].startswith("Basic ")
        assert parse_qs(req.content.decode())=={"token":["synthetic-access"],"token_type_hint":["access_token"]}
        return httpx.Response(200,json=data)
    check=ActiveGrant(issuer=ISSUER,endpoint=ENDPOINT,client_id="resource-server",
        client_secret="synthetic-test-secret",transport=httpx.MockTransport(handler))
    return grant,data,requests,check

def test_revoked_grant_never_cached_and_reader_rechecks(setup):
    grant,data,requests,check=setup
    class JWT:
        issuer=ISSUER
        async def verify_token(self,token):
            return grant if token==grant.token else None
    combined=LiveGrantVerifier(JWT(),check)
    calls=[]
    async def read(g,path,query):
        calls.append(g)
        return {"ok":True}
    guarded=combined.guard_reader(read)
    async def scenario():
        verified=await combined.verify_token(grant.token)
        assert verified is grant
        assert await guarded(verified,"/v1/workspaces",{})=={"ok":True}
        data["active"]=False
        with pytest.raises(PermissionError):
            await guarded(verified,"/v1/workspaces",{})
        assert await combined.verify_token(grant.token) is None
        assert await combined.verify_token("unknown") is None
    asyncio.run(scenario())
    assert len(requests)==4 and len(calls)==1

@pytest.mark.parametrize("change",[
    {"active":1},{"sub":"other"},{"aud":"authenticated"},{"client_id":"other"},
    {"scope":"autonomous.read autonomous.write"},{"scope":None},{"exp":1},
    {"iss":"https://wrong.example.test"}
])
def test_introspection_claim_mismatch_denied(setup,change):
    grant,data,_,check=setup
    data.update(change)
    assert not asyncio.run(check.is_active(grant))

@pytest.mark.parametrize("status",[302,401,429,500])
def test_bad_response_never_follows_redirect(setup,status):
    grant,_,_,check=setup
    seen=[]
    def handler(req):
        seen.append(req)
        return httpx.Response(status,headers={"Location":"https://other.example.test"})
    check._transport=httpx.MockTransport(handler)
    assert not asyncio.run(check.is_active(grant))
    assert len(seen)==1

def test_network_and_malformed_response_fail_closed(setup):
    grant,_,_,check=setup
    def fail(req):
        raise httpx.ConnectError("synthetic")
    check._transport=httpx.MockTransport(fail)
    assert not asyncio.run(check.is_active(grant))
    for body in (b"not-json",b" "*17000):
        check._transport=httpx.MockTransport(lambda req:httpx.Response(200,
            content=body,headers={"Content-Type":"application/json"}))
        assert not asyncio.run(check.is_active(grant))

def test_no_token_sent_to_other_host():
    with pytest.raises(ValueError):
        ActiveGrant(issuer=ISSUER,endpoint="https://other.example.test/introspect",
            client_id="resource-server",client_secret="synthetic")
