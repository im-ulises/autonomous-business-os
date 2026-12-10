"""Cloudflare Access origin assertion adapter, NOT an OAuth token verifier.

Candidate managed OAuth path; never accept the opaque client token directly.
Only use behind a dedicated Access application and a private origin.
Map pre-enrolled, verified Access subjects to Supabase user UUIDs; no
email-based account linking or auto-provisioning. This prototype is unmounted.
"""
import asyncio
import json
import time
from types import MappingProxyType
from urllib.parse import urlsplit
from uuid import UUID

import httpx
import jwt

MAX_BYTES=65536
EDGE_CLIENT="cloudflare-access-managed-read"

class AccessIdentity:
    def __init__(self,*,issuer,audience,subject_map,transport=None):
        u=urlsplit(issuer)
        if (u.scheme!="https" or not u.hostname or not u.hostname.endswith(".cloudflareaccess.com")
            or u.netloc!=u.hostname or u.path or u.query or u.fragment):
            raise ValueError("Exact Cloudflare team issuer required")
        if not isinstance(audience,str) or not audience.strip() or len(audience)>256:
            raise ValueError("Dedicated Access application audience required")
        if not subject_map:
            raise ValueError("Explicit enrollment required")
        enrolled={}
        for source,target in subject_map.items():
            if not isinstance(source,str) or not source.strip() or len(source)>255:
                raise ValueError("Invalid Access subject")
            if not isinstance(target,str) or str(UUID(target))!=target:
                raise ValueError("Canonical Supabase subject required")
            enrolled[source]=target
        if len(set(enrolled.values()))!=len(enrolled):
            raise ValueError("Ambiguous account mapping")
        self.issuer=issuer
        self.audience=audience
        self.subject_map=MappingProxyType(enrolled)
        self._transport=transport
        self._lock=asyncio.Lock()
        self._keys=None
        self._until=0

    async def _key(self,kid):
        async with self._lock:
            if self._keys is None or time.monotonic()>=self._until:
                async with asyncio.timeout(6):
                    async with httpx.AsyncClient(transport=self._transport,trust_env=False,
                            follow_redirects=False,timeout=5) as client:
                        async with client.stream("GET",self.issuer+"/cdn-cgi/access/certs",
                                headers={"Accept":"application/json"}) as response:
                            if response.status_code!=200:
                                raise ValueError("Access keys unavailable")
                            body=bytearray()
                            async for chunk in response.aiter_bytes():
                                body.extend(chunk)
                                if len(body)>MAX_BYTES:
                                    raise ValueError("Access key response too large")
                self._keys=jwt.PyJWKSet.from_dict(json.loads(body))
                self._until=time.monotonic()+60
            # Unknown key fails closed until bounded refresh; no attacker
            # controlled JWKS URLs or unbounded unknown-kid requests.
            matches=[k for k in self._keys.keys if k.key_id==kid and k.algorithm_name=="RS256"]
            if len(matches)!=1:
                raise ValueError("Unknown Access key")
            return matches[0].key

    async def verify_assertion(self,assertion):
        """Return mapped subject and expiration, or None. No client grant issued."""
        try:
            if not isinstance(assertion,str) or not 0<len(assertion)<=16384:
                return None
            header=jwt.get_unverified_header(assertion)
            if header.get("alg")!="RS256" or not isinstance(header.get("kid"),str) or not 0<len(header["kid"])<=255:
                return None
            if any(k in header for k in ("jku","x5u","jwk","crit")):
                return None
            claims=jwt.decode(assertion,await self._key(header["kid"]),algorithms=["RS256"],
                issuer=self.issuer,audience=self.audience,
                options={"require":["iss","aud","sub","exp","iat","type"]})
            if claims["aud"] not in (self.audience,[self.audience]) or claims["type"]!="app":
                return None
            if not isinstance(claims.get("email"),str) or not claims["email"].strip():
                return None
            if type(claims["exp"]) is not int or type(claims["iat"]) is not int or claims["exp"]<=claims["iat"]:
                return None
            mapped=self.subject_map.get(claims["sub"])
            return (mapped,claims["exp"]) if mapped else None
        except Exception:
            return None
