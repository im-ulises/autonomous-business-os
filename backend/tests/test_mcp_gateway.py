import json
from uuid import uuid4
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding,PrivateFormat,NoEncryption
from app.mcp_gateway import create_app

@pytest.fixture
def config(monkeypatch,tmp_path):
    key=tmp_path/"signing.pem"
    key.write_bytes(rsa.generate_private_key(public_exponent=65537,key_size=2048).private_bytes(
        Encoding.PEM,PrivateFormat.PKCS8,NoEncryption()))
    key.chmod(0o600)
    enrollment=tmp_path/"enrollment.json"
    enrollment.write_text(json.dumps({"synthetic-access-id":str(uuid4())}))
    enrollment.chmod(0o600)
    for k,v in {
        "MCP_GATEWAY_ENABLED":"true","MCP_GATEWAY_ENV":"staging",
        "MCP_ACCESS_ISSUER":"https://synthetic.cloudflareaccess.com",
        "MCP_ACCESS_AUDIENCE":"synthetic-app",
        "MCP_ACCESS_ENROLLMENT_FILE":str(enrollment),
        "MCP_RESOURCE_URL":"https://mcp.example.test/mcp",
        "MCP_DELEGATION_ISSUER":"https://gateway.example.test",
        "MCP_API_ORIGIN":"https://api.example.test",
        "MCP_DELEGATION_KEY_FILE":str(key),
        "MCP_ALLOWED_ORIGINS":""
    }.items():monkeypatch.setenv(k,v)
    return key,enrollment

def test_valid_staging_configuration_constructs_app_without_network(config):
    assert callable(create_app())

@pytest.mark.parametrize("name,value",[
    ("MCP_GATEWAY_ENABLED","false"),("MCP_GATEWAY_ENV","production"),
    ("MCP_ACCESS_AUDIENCE",""),("MCP_RESOURCE_URL","http://mcp.example.test/mcp"),
    ("MCP_ALLOWED_ORIGINS","*"),("MCP_API_ORIGIN","https://api.example.test/extra")
])
def test_missing_or_unsafe_config_fails_closed(config,monkeypatch,name,value):
    monkeypatch.setenv(name,value)
    with pytest.raises(RuntimeError):
        create_app()

def test_secret_permissions_and_invalid_map(config):
    key,enrollment=config
    key.chmod(0o644)
    with pytest.raises(RuntimeError):
        create_app()
    key.chmod(0o600)
    enrollment.write_text("[]")
    with pytest.raises(RuntimeError):
        create_app()

def test_missing_file(config):
    key,_=config
    key.unlink()
    with pytest.raises(RuntimeError):
        create_app()
