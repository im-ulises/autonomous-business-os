"""Narrow, disabled-by-default internal API delegation assertions.

This is a privileged trust relationship: the isolated gateway signer can
assert a user's subject. Its private key must NEVER reach the API, browser
or a general-purpose tool. An MCP token is not an API bearer credential.
"""
import hashlib
import re
import time
from urllib.parse import urlsplit
from uuid import UUID
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import load_pem_public_key

DELEGATION_TYPE = "autonomous-delegation+jwt"
MAX_LIFETIME = 30
UUID_PATH = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
READ_PATH = re.compile(r"/v1/workspaces(?:/" + UUID_PATH +
    r"/(?:companies|projects(?:/" + UUID_PATH + r")?|shared-projects|tasks(?:/" +
    UUID_PATH + r")?|my-tasks|clients|documents))?\Z")

def https_url(value):
    u=urlsplit(value)
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ValueError("Explicit HTTPS URL required")
    return u

def request_target(method, path, query):
    if method != "GET" or not READ_PATH.fullmatch(path) or len(query)>4096:
        raise ValueError("Unsupported delegated request")
    return hashlib.sha256(path.encode("ascii")+b"\n"+query).hexdigest()

def verify_assertion(token, *, issuer, audience, public_key, method, path, query):
    https_url(issuer)
    https_url(audience)
    if issuer==audience or not public_key or len(token)>16384:
        raise ValueError("Invalid delegation configuration")
    target=request_target(method,path,query)
    header=jwt.get_unverified_header(token)
    if header!={"alg":"RS256","typ":DELEGATION_TYPE}:
        raise ValueError("Invalid delegation header")
    key=load_pem_public_key(public_key.encode("ascii"))
    if not isinstance(key,rsa.RSAPublicKey) or key.key_size<2048:
        raise ValueError("Dedicated RSA public key required")
    claims=jwt.decode(token,key,algorithms=["RS256"],issuer=issuer,audience=audience,
        options={"strict_aud":True,"require":["iss","aud","sub","iat","exp","scope","target"]})
    if claims["scope"]!="autonomous.read" or claims["target"]!=target:
        raise ValueError("Invalid delegated scope or target")
    iat,exp=claims["iat"],claims["exp"]
    if type(iat) is not int or type(exp) is not int or not 0<exp-iat<=MAX_LIFETIME:
        raise ValueError("Invalid delegation lifetime")
    subject=claims["sub"]
    if not isinstance(subject,str) or str(UUID(subject))!=subject:
        raise ValueError("Invalid delegated subject")
    return subject
