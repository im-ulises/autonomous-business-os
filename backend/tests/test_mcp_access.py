import asyncio
import json
import time
from uuid import uuid4
import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from app.mcp_access import AccessIdentity

ISSUER="https://synthetic.cloudflareaccess.com"
AUD="dedicated-mcp-audience"
USER=str(uuid4())

@pytest.fixture
def setup():
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    jwk=json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update(kid="fixture-key",alg="RS256",use="sig")
    requests=[]
    def handler(req):
        requests.append(str(req.url))
        return httpx.Response(200,json={"keys":[jwk]})
    verifier=AccessIdentity(issuer=ISSUER,audience=AUD,subject_map={"access-user":USER},
        transport=httpx.MockTransport(handler))
    def mint(changes=None,headers=None):
        now=int(time.time())
        return jwt.encode({"iss":ISSUER,"aud":[AUD],"sub":"access-user","email":"fixture@example.test",
            "type":"app","iat":now,"exp":now+300,**(changes or {})},key,algorithm="RS256",
            headers={"kid":"fixture-key",**(headers or {})})
    return verifier,mint,requests

def test_enrolled_subject_only_and_key_cache(setup):
    verifier,mint,requests=setup
    async def scenario():
        assert (await verifier.verify_assertion(mint()))[0]==USER
        assert await verifier.verify_assertion(mint({"sub":"unregistered"})) is None
        assert await verifier.verify_assertion(mint(headers={"kid":"unknown"})) is None
    asyncio.run(scenario())
    assert requests==[ISSUER+"/cdn-cgi/access/certs"]

@pytest.mark.parametrize("change",[
    {"iss":"https://other.cloudflareaccess.com"},{"aud":["web-ui"]},
    {"aud":[AUD,"another-app"]},{"type":"org"},{"sub":""},
    {"email":""},{"exp":1},{"nbf":int(time.time())+3600}
])
def test_wrong_assertions_denied(setup,change):
    verifier,mint,_=setup
    assert asyncio.run(verifier.verify_assertion(mint(change))) is None

def test_external_keys_and_redirect_rejected(setup):
    verifier,mint,requests=setup
    assert asyncio.run(verifier.verify_assertion(mint(headers={"jku":"https://wrong.example.test"}))) is None
    assert not requests
    seen=[]
    def redirect(req):
        seen.append(str(req.url))
        return httpx.Response(302,headers={"Location":"https://wrong.example.test"})
    verifier._transport=httpx.MockTransport(redirect)
    assert asyncio.run(verifier.verify_assertion(mint())) is None
    assert seen==[ISSUER+"/cdn-cgi/access/certs"]

def test_enrollment_not_derived_from_email():
    for mapping in ({},{"x":"invalid"},{"a":USER,"b":USER}):
        with pytest.raises(ValueError):
            AccessIdentity(issuer=ISSUER,audience=AUD,subject_map=mapping)
