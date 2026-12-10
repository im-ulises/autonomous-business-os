"""Explicit native staging factory. Never mount into the public FastAPI app.

Invoke with uvicorn --factory app.mcp_gateway:create_app on a private
loopback interface reachable only by the dedicated Access-protected tunnel.
This does not provision the tunnel, OAuth application, or actual users.
"""
import json
import os
from pathlib import Path

from app.mcp_access import AccessIdentity
from app.mcp_access_transport import create_access_mcp
from app.mcp_delegate import AccessDelegatedReader

def _required(name):
    value=os.environ.get(name,"").strip()
    if not value:
        raise RuntimeError("Missing required gateway configuration: "+name)
    return value

def _private_file(name,limit):
    path=Path(_required(name))
    # Require operator-managed secret files, not command-line key content.
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise RuntimeError("Invalid private file: "+name)
    if path.stat().st_mode & 0o077:
        raise RuntimeError("Private file permissions must exclude group/others: "+name)
    with path.open("rb") as f:
        data=f.read(limit+1)
    if len(data)>limit:
        raise RuntimeError("Private file too large: "+name)
    return data.decode("utf-8")

def create_app():
    if os.environ.get("MCP_GATEWAY_ENABLED")!="true" or os.environ.get("MCP_GATEWAY_ENV")!="staging":
        raise RuntimeError("Gateway disabled or not staging")
    try:
        enrolled=json.loads(_private_file("MCP_ACCESS_ENROLLMENT_FILE",32768))
        if not isinstance(enrolled,dict) or not 1<=len(enrolled)<=50:
            raise ValueError("Explicit enrollment mapping required")
        identity=AccessIdentity(issuer=_required("MCP_ACCESS_ISSUER"),
            audience=_required("MCP_ACCESS_AUDIENCE"),subject_map=enrolled)
        resource=_required("MCP_RESOURCE_URL")
        reader=AccessDelegatedReader(identity=identity,
            issuer=_required("MCP_DELEGATION_ISSUER"),
            api_origin=_required("MCP_API_ORIGIN"),resource=resource,
            signing_key=_private_file("MCP_DELEGATION_KEY_FILE",16384))
        origins=tuple(s.strip() for s in os.environ.get("MCP_ALLOWED_ORIGINS","").split(",") if s.strip())
        return create_access_mcp(resource=resource,identity=identity,
            reader=reader,allowed_origins=origins)
    except Exception:
        # Never print configuration values, identity maps, or signing keys.
        raise RuntimeError("Invalid private MCP staging configuration") from None
