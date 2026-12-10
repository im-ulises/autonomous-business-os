"""Native MCP resource JWT verification, not an authorization server.

Only a configured issuer may mint resource-bound tokens for registered
clients. This module does not exchange tokens, grant scopes, or trust
arbitrary Supabase browser sessions. Live revocation remains a separate gate.
"""
import asyncio
import logging
from urllib.parse import urlsplit
from uuid import UUID

import jwt
from jwt import PyJWKClient
from mcp.server.auth.provider import AccessToken

logger=logging.getLogger(__name__)
READ_SCOPE="autonomous.read"
MAX_TOKEN_BYTES=16384

def secure_url(value):
    u=urlsplit(value)
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ValueError("Explicit HTTPS URL required")
    return u

class ResourceJWTVerifier:
    def __init__(self,*,issuer:str,resource:str,jwks_url:str,
                 allowed_clients:frozenset[str],max_lifetime_seconds:int=900):
        secure_url(issuer)
        if secure_url(resource).path!="/mcp" or issuer==resource:
            raise ValueError("Distinct MCP resource required")
        if secure_url(jwks_url).netloc!=secure_url(issuer).netloc:
            raise ValueError("JWKS must be on the configured issuer host")
        if not allowed_clients or any(not isinstance(c,str) or not c.strip() for c in allowed_clients):
            raise ValueError("Explicit OAuth client allowlist required")
        if not 60<=max_lifetime_seconds<=900:
            raise ValueError("Short token lifetime required")
        self.issuer=issuer
        self.resource=resource
        self.allowed_clients=frozenset(allowed_clients)
        self.max_lifetime_seconds=max_lifetime_seconds
        self.jwks=PyJWKClient(jwks_url,cache_jwk_set=True,lifespan=300,timeout=5)

    def _verify(self,token):
        if not isinstance(token,str) or len(token)>MAX_TOKEN_BYTES:
            return None
        header=jwt.get_unverified_header(token)
        if header.get("alg") not in ("RS256","ES256"):
            return None
        if not isinstance(header.get("kid"),str) or not 1<=len(header["kid"])<=255:
            return None
        # Only configured JWKS; never follow token-controlled jku/x5u/jwk.
        if any(k in header for k in ("jku","x5u","jwk","crit")):
            return None
        signing=self.jwks.get_signing_key_from_jwt(token)
        if signing.algorithm_name!=header["alg"]:
            return None
        claims=jwt.decode(token,signing.key,algorithms=["RS256","ES256"],
            issuer=self.issuer,audience=self.resource,
            options={"require":["iss","aud","sub","exp","iat","client_id","scope"],
                     "strict_aud":True})
        if claims.get("role")!="authenticated":
            return None
        subject=claims["sub"]
        if not isinstance(subject,str) or str(UUID(subject))!=subject:
            return None
        client=claims["client_id"]
        if not isinstance(client,str) or client not in self.allowed_clients:
            return None
        scope=claims["scope"]
        if not isinstance(scope,str) or frozenset(scope.split())!={READ_SCOPE}:
            return None
        exp,iat=claims["exp"],claims["iat"]
        if type(exp) is not int or type(iat) is not int or not 0<exp-iat<=self.max_lifetime_seconds:
            return None
        return AccessToken(token=token,client_id=client,subject=subject,
                           scopes=[READ_SCOPE],resource=self.resource,expires_at=exp)

    async def verify_token(self,token):
        try:
            return await asyncio.to_thread(self._verify,token)
        except Exception:
            # Unavailable or invalid key material, JWT, claims or network:
            # fail closed and never include token contents in logs/errors.
            return None
