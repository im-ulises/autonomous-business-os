"""RFC 7662 active-grant check for the native MCP gateway.

A trusted issuer must support this contract and authenticate the gateway.
This is a resource-server client, not an OAuth issuer or revocation store.
Do not cache active answers. An already issued API assertion has its own
short lifetime; revocation cannot cancel a request already in flight.
"""
import asyncio
import json
import time
from urllib.parse import quote_plus, urlsplit

import httpx

MAX_BYTES = 16384


class ActiveGrant:
    def __init__(self, *, issuer, endpoint, client_id, client_secret, transport=None):
        a, b = urlsplit(issuer), urlsplit(endpoint)
        if any(u.scheme != "https" or not u.hostname or u.username or
               u.password or u.query or u.fragment for u in (a,b)):
            raise ValueError("Explicit HTTPS issuer/introspection endpoint required")
        if a.netloc != b.netloc or not b.path or issuer == endpoint:
            raise ValueError("Introspection must be on the configured issuer host")
        if not isinstance(client_id,str) or not client_id.strip() or not isinstance(client_secret,str) or not client_secret:
            raise ValueError("Dedicated introspection credentials required")
        self.issuer=issuer
        self.endpoint=endpoint
        self._auth=httpx.BasicAuth(quote_plus(client_id),quote_plus(client_secret))
        self._transport=transport

    async def is_active(self, grant):
        try:
            if not grant.token or len(grant.token)>16384 or type(grant.expires_at) is not int or grant.expires_at<=int(time.time()):
                return False
            async with asyncio.timeout(6):
                async with httpx.AsyncClient(transport=self._transport,trust_env=False,
                        timeout=5,follow_redirects=False) as client:
                    async with client.stream("POST",self.endpoint,auth=self._auth,
                        data={"token":grant.token,"token_type_hint":"access_token"},
                        headers={"Accept":"application/json","Cache-Control":"no-store"}) as response:
                        if response.status_code!=200 or response.headers.get("content-type","").split(";")[0].strip()!="application/json":
                            return False
                        body=bytearray()
                        async for chunk in response.aiter_bytes():
                            body.extend(chunk)
                            if len(body)>MAX_BYTES:
                                return False
            value=json.loads(body)
            if not isinstance(value,dict) or value.get("active") is not True:
                return False
            # Require more than RFC 7662's minimum: bind the answer to the
            # already signature-verified identity, audience and scope.
            return (
                value.get("iss")==self.issuer and value.get("sub")==grant.subject
                and value.get("aud")==grant.resource and value.get("client_id")==grant.client_id
                and type(value.get("exp")) is int and value["exp"]==grant.expires_at
                and value["exp"]>int(time.time())
                and isinstance(value.get("scope"),str)
                and frozenset(value["scope"].split())==frozenset(grant.scopes)=={"autonomous.read"}
            )
        except Exception:
            # No credentials, token contents or upstream bodies in errors.
            return False


class LiveGrantVerifier:
    def __init__(self, jwt_verifier, active_grant):
        if jwt_verifier.issuer != active_grant.issuer:
            raise ValueError("Grant verifier issuer mismatch")
        self._jwt=jwt_verifier
        self._active=active_grant

    async def verify_token(self, token):
        grant=await self._jwt.verify_token(token)
        if grant is None or not await self._active.is_active(grant):
            return None
        return grant

    def guard_reader(self, reader):
        """Recheck active authorization immediately before signing an API call."""
        async def guarded(grant,path,query):
            if not await self._active.is_active(grant):
                raise PermissionError("Grant inactive or unavailable")
            return await reader(grant,path,query)
        return guarded


def create_live_checked_mcp(*, jwt_verifier, active_grant, reader, allowed_origins=()):
    """Composition factory; still unmounted, requires provisioned real issuer."""
    from app.mcp_transport import create_mcp_app
    if jwt_verifier.resource != reader.resource or jwt_verifier.allowed_clients != reader.allowed_clients:
        raise ValueError("Gateway resource/client policy mismatch")
    verifier=LiveGrantVerifier(jwt_verifier,active_grant)
    return create_mcp_app(issuer=jwt_verifier.issuer,resource=jwt_verifier.resource,
        verifier=verifier,delegated_get=verifier.guard_reader(reader),
        allowed_origins=allowed_origins)
