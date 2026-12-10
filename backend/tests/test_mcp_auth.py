import asyncio
import time
from types import SimpleNamespace
from uuid import uuid4
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa,ec
from app.mcp_auth import ResourceJWTVerifier

ISSUER="https://auth.example.test"
RESOURCE="https://mcp.example.test/mcp"
SUB=str(uuid4())

@pytest.fixture(params=["RS256","ES256"])
def auth(request,monkeypatch):
    alg=request.param
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048) if alg=="RS256" else ec.generate_private_key(ec.SECP256R1())
    verifier=ResourceJWTVerifier(issuer=ISSUER,resource=RESOURCE,
        jwks_url=ISSUER+"/jwks",allowed_clients=frozenset({"approved-client"}))
    monkeypatch.setattr(verifier.jwks,"get_signing_key_from_jwt",
        lambda token:SimpleNamespace(key=key.public_key(),algorithm_name=alg))
    now=int(time.time())
    claims={"iss":ISSUER,"aud":RESOURCE,"sub":SUB,"iat":now,"exp":now+300,
        "role":"authenticated","scope":"autonomous.read","client_id":"approved-client"}
    def mint(overrides=None,remove=None,headers=None):
        data={**claims,**(overrides or {})}
        if remove: data.pop(remove)
        return jwt.encode(data,key,algorithm=alg,headers={"kid":"fixture",**(headers or {})})
    return verifier,mint

def test_signed_token_bound_to_resource_client_and_subject(auth):
    v,mint=auth
    token=asyncio.run(v.verify_token(mint()))
    assert token.subject==SUB and token.client_id=="approved-client"
    assert token.resource==RESOURCE and token.scopes==["autonomous.read"]

@pytest.mark.parametrize("override",[
    {"aud":"authenticated"},{"aud":[RESOURCE,"authenticated"]},
    {"iss":"https://wrong.example.test"},{"client_id":"other"},
    {"scope":"openid"},{"scope":"autonomous.read autonomous.write"},
    {"scope":["autonomous.read"]},{"sub":"service"},
    {"role":"service_role"},{"exp":1},{"iat":1},
])
def test_reject_claims(auth,override):
    v,mint=auth
    assert asyncio.run(v.verify_token(mint(override))) is None

@pytest.mark.parametrize("missing",["sub","exp","iat","aud","scope","client_id"])
def test_reject_missing_claims(auth,missing):
    v,mint=auth
    assert asyncio.run(v.verify_token(mint(remove=missing))) is None

def test_reject_tampering_hmac_and_key_url(auth):
    v,mint=auth
    good=mint()
    assert asyncio.run(v.verify_token(good+"x")) is None
    assert asyncio.run(v.verify_token(jwt.encode({"aud":RESOURCE},"not-a-key",algorithm="HS256"))) is None
    assert asyncio.run(v.verify_token(mint(headers={"jku":"https://evil.example.test"}))) is None
    assert asyncio.run(v.verify_token(mint(headers={"kid":""}))) is None

def test_no_configuration_fallback():
    with pytest.raises(ValueError):
        ResourceJWTVerifier(issuer=ISSUER,resource=RESOURCE,jwks_url=ISSUER+"/jwks",allowed_clients=frozenset())
    with pytest.raises(ValueError):
        ResourceJWTVerifier(issuer=ISSUER,resource=RESOURCE,jwks_url="https://other.example.test/jwks",allowed_clients=frozenset({"client"}))
