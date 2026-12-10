"""Synthetic HTTP tests; no real credentials or API access."""
import pytest
from starlette.testclient import TestClient
from mcp.server.auth.provider import AccessToken
from app.mcp_transport import create_mcp_app

RESOURCE="https://mcp.example.test/mcp"
ISSUER="https://auth.example.test"
class Verifier:
    async def verify_token(self,token):
        if token not in {"valid-test","wrong-resource","wrong-scope"}:
            return None
        return AccessToken(token=token,client_id="synthetic-client",subject="synthetic-user",
            scopes=["autonomous.read"] if token!="wrong-scope" else [],
            resource=RESOURCE if token!="wrong-resource" else "https://other.example.test/mcp")

def make_app():
    async def forbidden(*args):
        pytest.fail("Unauthorized HTTP request reached API delegation")
    return create_mcp_app(issuer=ISSUER,resource=RESOURCE,verifier=Verifier(),delegated_get=forbidden)

def test_discovery_metadata_and_unauthorized_requests():
    with TestClient(make_app(),base_url="https://mcp.example.test") as client:
        metadata=client.get("/.well-known/oauth-protected-resource/mcp")
        assert metadata.status_code==200,metadata.text
        assert metadata.json()["resource"]==RESOURCE
        assert "autonomous.read" in metadata.json()["scopes_supported"]
        body={"jsonrpc":"2.0","id":1,"method":"tools/list"}
        headers={"Accept":"application/json, text/event-stream"}
        response=client.post("/mcp",json=body,headers=headers)
        assert response.status_code==401
        assert "resource_metadata" in response.headers["www-authenticate"]
        for token in ("unknown","wrong-resource","wrong-scope"):
            r=client.post("/mcp",json=body,headers={**headers,"Authorization":"Bearer "+token})
            assert r.status_code in (401,403),r.text

def test_factory_fails_closed_without_verified_dependencies():
    with pytest.raises(ValueError):
        create_mcp_app(issuer=ISSUER,resource=RESOURCE,verifier=None,delegated_get=None)
    with pytest.raises(ValueError):
        create_mcp_app(issuer=ISSUER,resource="http://example.test/mcp",verifier=Verifier(),delegated_get=None)
