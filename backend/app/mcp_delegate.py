"""Native gateway's internal API adapter; no public mount or live keys."""
import json
import time
from uuid import UUID
import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from app.delegation import DELEGATION_TYPE, MAX_LIFETIME, https_url, request_target

MAX_BYTES=128*1024

class DelegatedReader:
    def __init__(self, *, issuer, api_origin, resource, signing_key, allowed_clients, transport=None):
        https_url(issuer)
        a=https_url(api_origin)
        r=https_url(resource)
        if a.path or r.path!="/mcp" or len({issuer,api_origin,resource})!=3:
            raise ValueError("Distinct issuer, API origin and resource required")
        if not allowed_clients or any(not isinstance(c,str) or not c.strip() for c in allowed_clients):
            raise ValueError("Explicit client allowlist required")
        key=load_pem_private_key(signing_key.encode("ascii"),password=None)
        if not isinstance(key,rsa.RSAPrivateKey) or key.key_size<2048:
            raise ValueError("Dedicated RSA private key required")
        self.issuer=issuer
        self.api_origin=api_origin
        self.resource=resource
        self.key=key
        self.allowed_clients=frozenset(allowed_clients)
        self.transport=transport

    async def __call__(self,token,path,query):
        now=int(time.time())
        if (token.resource!=self.resource or token.client_id not in self.allowed_clients
                or frozenset(token.scopes)!={"autonomous.read"} or not token.subject
                or str(UUID(token.subject))!=token.subject
                or type(token.expires_at) is not int or token.expires_at<=now):
            raise PermissionError("Valid verified resource grant required")
        url=httpx.URL(self.api_origin+path,params=query)
        target=request_target("GET",path,url.query)
        assertion=jwt.encode({"iss":self.issuer,"aud":self.api_origin,"sub":token.subject,
            "iat":now,"exp":min(now+MAX_LIFETIME,token.expires_at),
            "scope":"autonomous.read","target":target},
            self.key,algorithm="RS256",headers={"typ":DELEGATION_TYPE})
        async with httpx.AsyncClient(transport=self.transport,trust_env=False,
                follow_redirects=False,timeout=10) as client:
            async with client.stream("GET",url,headers={
                "Authorization":"Bearer "+assertion,"Accept":"application/json",
                "Cache-Control":"no-store"}) as response:
                if response.status_code!=200 or response.headers.get("content-type","").split(";")[0]!="application/json":
                    raise PermissionError("API rejected read")
                body=bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body)>MAX_BYTES:
                        raise ValueError("API response limit exceeded")
                return json.loads(body)
