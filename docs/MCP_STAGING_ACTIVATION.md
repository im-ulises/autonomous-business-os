# Private MCP staging activation (operator checklist)

**Not deployed.** The release candidate #32 remains frozen pending independent
approval. Do not run activation steps until #27 is approved and verified.
This runbook covers the separate native MCP gateway; keep the API and UI
on Cloudflare and Supabase as planned. Native gateway hosting is proposed
because the SDK has not been demonstrated inside Python Workers. No VPS,
tunnel, DNS, Access or database change was made.

## Verified inventory, 2026-12-09

Account Access application list succeeded: four applications, no Autonomous
OS application. Existing Forma University (legacy name Forge University)
MCP application has oauth_configuration.enabled=true, dynamic registration
settings and a single policy. Its exact app is not to be modified or reused.
Cloudflare API schema exposes oauth_configuration.enabled, grant
(access_token_lifetime/session_duration), dynamic_client_registration
(enabled/allowed_uris/allow_any_on_localhost/allow_any_on_loopback) for
Access apps. Availability of that API schema does not establish that the
current connection has write permission or that a new app would pass policy.

## 1. Prerequisites

- Approved #32, isolated staging API deployed, /readyz verified; real users
  invited and workspace ACLs validated. Review #33 separately, including
  privileged signer boundary. Do not reuse any live University credentials.
- Select dedicated staging hostname (not reserved by this document) with
  exact /mcp Access resource. Use separate gateway issuer, API audience,
  Access app AUD and RSA key pair. Private origin: loopback plus a dedicated
  tunnel, no public IP port, alternate route, or anonymous Worker alias.
- Enroll only verified users with administrator-reviewed one-to-one mapping
  of signed Access subject to their actual Supabase Auth UUID. Store map and
  key privately, permissions 0600; no emails, real IDs or PEM in Git.

## 2. Gateway runtime

Install the candidate in a separate native Python 3.12+ environment with
`pip install '.[mcp-gateway]'` from backend. The entrypoint is
`uvicorn app.mcp_gateway:create_app --factory --host 127.0.0.1 --port 8765 --no-access-log`.
Port is proposed; verify it is unused. Use a separate unprivileged OS user,
restricted secret files, TLS tunnel and service process supervision.
Do not bind 0.0.0.0. The entrypoint rejects absent/production config; no
production mode has been implemented.

Required private environment:
- MCP_GATEWAY_ENABLED=true; MCP_GATEWAY_ENV=staging
- MCP_ACCESS_ISSUER=https://<team>.cloudflareaccess.com
- MCP_ACCESS_AUDIENCE=<dedicated app AUD>
- MCP_ACCESS_ENROLLMENT_FILE=/absolute/private/enrollment.json
- MCP_RESOURCE_URL=https://<staging-mcp-host>/mcp
- MCP_DELEGATION_ISSUER=https://<dedicated-gateway-issuer>
- MCP_API_ORIGIN=https://<staging-api-host>
- MCP_DELEGATION_KEY_FILE=/absolute/private/signing.pem
- MCP_ALLOWED_ORIGINS= optional exact HTTPS origins; no wildcard

API configuration must be independently deployed and reviewed. Pin only
the public key; configure distinct MCP_DELEGATION_ISSUER and
MCP_DELEGATION_AUDIENCE (exact API origin), enable MCP_DELEGATION_ENABLED
only in staging. Browser JWT issuer/audience remain unchanged. No service
role or database login on gateway.

## 3. Access configuration

Create a separate self-hosted app at exact staging host/path with Managed
OAuth enabled. Allow only enrolled verified people; reject bypass/service
auth policies and broad public includes. Proposed OAuth access token lifetime
5m, session 1h (confirm provider allows these values). Dynamic registration
only with exact verified ChatGPT callback(s); disable any-localhost/loopback.
Use current client discovery to confirm resource indicator and S256 support.
Do not copy University wildcard or 24h policy blindly. Set one exact
callback initially, add another only on actual registration evidence.
Check full Access policy and aud after provisioning, not just app existence.

## 4. Acceptance and rollback

Unauthenticated discovery returns the correct protected resource metadata
from Access; verify OAuth metadata, client registration, PKCE, consent and
token exchange. Verify origin assertion on every request without storing
opaque OAuth tokens. Test both clients through actual Access, wrong
audience/issuer, missing/duplicate assertion, direct IP, public aliases,
revoke Access session and project grant. Read private/shared project and
confirm no cross-user leakage. Test the gateway's resource limits and audit
before deployment; read-only prototype does not yet implement production
rate limiting/audit or mutation tools. Never assume signed origin assertion
alone proves current Access grant activity. Disable gateway and API delegation,
revoke dedicated Access app sessions, disconnect dedicated tunnel route and
rotate signing key to roll back; preserve DB. Never alter University access.

References:
https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/managed-oauth/
https://developers.cloudflare.com/api/resources/zero_trust/subresources/access/subresources/applications/methods/create/
docs/MCP_MANAGED_OAUTH.md
