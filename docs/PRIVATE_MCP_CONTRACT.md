# Private MCP — M5 contract prototype

This branch is stacked on the frozen #32 candidate. It is not an exposed MCP
server and does not modify the release SHA. Do not merge until its own review
and staging prerequisites are satisfied.

The read-only dispatcher in app/mcp_contract.py maps ten fixed tool names to
existing API GET routes. It validates UUIDs, rejects extra input, requires a
read scope, and never accepts URLs, methods, tokens or subjects in tool
arguments. It has no database access, credentials or network transport.
The caller of this internal dispatcher is trusted code, not a security
boundary; the future MCP transport must establish scopes and identity.

## Required transport / OAuth work

- Discover current MCP client OAuth requirements and actual Supabase/issuer
  capabilities before selecting authorization server and token exchange.
- Verify issuer, asymmetric signatures, audience, expiry and scope on every
  MCP request; audience must identify the MCP resource. Do not accept an
  arbitrary REST/browser token as an MCP access token.
- Use a verified per-user delegation flow to the REST API, which still checks
  workspace/company/project grants. Never use a shared service role, direct
  PostgreSQL, or an actor supplied in tool arguments.
- Implement revocation, rate limits, secure error handling, response limits
  and explicit pagination for unbounded existing lists. Avoid logging tokens
  or document contents. Treat returned content as untrusted data.
- Add protocol initialization, tools/list and tools/call over a validated
  transport with origin checks and OAuth discovery. No public anonymous
  tool access. Validate real two-user sessions in staging.
- Later add create/update/archive with narrow write scopes, idempotency,
  explicit confirmation for destructive actions and existing API audit.
  Never expose agent execution, financial approvals or access grants in M5
  without separate scope and review.
- Do not publish this as a ChatGPT connector until a real client can
  authenticate and read/write under the same permissions as the UI.

The current implementation is a testable contract only. The read scope
check cannot replace cryptographic token verification. No deployment,
registration, OAuth grant, writes, credentials or live data are introduced.

## Isolated SDK transport prototype

The optional development dependency MCP Python SDK 2.3.0 provides the
Streamable HTTP transport and protected-resource discovery. The factory in
app/mcp_transport.py requires a trusted token verifier and an asynchronous
per-user REST delegation callback. It registers the ten read tools and
checks the resource, subject and scope again inside each handler. It uses
an exact Host/Origin policy, no direct database access, no token forwarding
implementation, and no public mount in worker.py or app.main.

The verifier and delegation callback are required injection points, NOT
implemented OAuth or an authorization server. Test tokens and callbacks
are synthetic and never intended for real deployment. No write tools are
registered. Response limits are defensive bounds, not API pagination.

References: https://py.sdk.modelcontextprotocol.io/run/authorization/ and
https://py.sdk.modelcontextprotocol.io/run/asgi/. The 2026-07-28 revision
and legacy negotiation are delegated to the SDK; actual ChatGPT client
compatibility must still be verified. Do not include the SDK in the
Cloudflare API runtime until its separate deployment compatibility passes.

## Resource-bound JWT verification

app/mcp_auth.py adds a native verifier for asymmetric RS256/ES256 JWTs.
It requires an exact issuer and single MCP-resource audience, a configured
OAuth client allowlist, canonical user UUID, authenticated role, exact read
scope and short lifetime (at most 15 minutes). It rejects token-provided key
URLs and uses only configured issuer-host JWKS. Network/key errors fail closed.
The tests sign synthetic JWTs and exercise positive/negative claims for both
algorithms. It is not mounted or wired into live configuration.

Supabase's OAuth documentation currently describes the default audience as
"authenticated" and standard OIDC scopes, with custom claims via token hooks.
Do not assume a hook alone implements RFC 8707, consent, scope or token
exchange. A real authorization server must prove resource binding and grant
semantics, and a separate per-user API delegation mechanism must be designed
and tested. No forwarding of MCP tokens to the REST API; do not weaken its
browser JWT audience. Revocation, bounded JWKS refresh/rate limits and real
client flow remain blockers.

References: https://supabase.com/docs/guides/auth/oauth-server/oauth-flows
and https://supabase.com/docs/guides/auth/oauth-server/token-security .

## Internal read-only delegation prototype

A separate gateway assertion signed by its own RSA key binds the verified
user UUID to an exact GET route and raw query, has a distinct issuer and API
audience and expires in at most 30 seconds (never after the source grant).
The native reader only calls the configured HTTPS origin, refuses redirects,
and bounds responses. FastAPI accepts the assertion only if the explicitly
configured MCP_DELEGATION_ENABLED flag is true and the pinned public key
verifies it. It sets the same Principal subject and still checks normal
workspace/company/project ACLs. Write authorization is explicitly denied.
The signer is a privileged service: a compromised key can impersonate users
for these reads. Keep it isolated, restrict network and secret access, rotate
it, and independently review the trust boundary before enabling it. No key or
enable flag is provisioned by this change. The existing browser audience is
unchanged. Short-lived read assertions can be replayed for the exact same
request within their lifetime; real grant revocation, rate limits and audit
of gateway activity remain required. No authorization-server or token exchange
claim is made. The native gateway is not mounted or deployed.

## End-to-end local regression

The delegated database dependency sets the PostgreSQL transaction READ ONLY
before assuming the restricted role. Native REST responses now carry no-store
like the Worker runtime. An SDK client regression exercises two generated
identities over in-process HTTP, resource JWT verification, per-request
assertion signing, actual API authorization and PostgreSQL FORCE RLS using a
single pooled connection. It verifies owner/private project access, editor
shared access, no company access, denial after grant revocation in the same
MCP session, and rejected write replay. Only disposable CI database and
synthetic keys are used. Real OAuth issuance, gateway hosting, auth grant
revocation and actual ChatGPT connectivity are not validated by this test.

## Verified local baseline and OAuth grant revocation

Commit 17bc0f4 passed both backend checks, 127 tests, including the actual
SDK client -> signed assertion -> FastAPI -> disposable PostgreSQL integration
with two synthetic users and revocation of a project share. The real issuer
is still not provisioned. The new app/mcp_introspection.py implements the
resource-server side of RFC 7662: authenticated HTTPS introspection at a
configured issuer-host endpoint, matching the signed JWT's claims, without
caching active grants. The composed factory checks activity during token
verification and again before delegation. Failures deny access; bounded
response size/time, no redirects or environment proxy. The issuer must
support this stricter metadata contract, and the dedicated introspection
credential must be kept private. No service currently issues or revokes
real grants. Short in-flight API assertions remain valid until expiration;
real issuer, rate limits, audit and staging client validation are required.
Reference: https://www.rfc-editor.org/info/rfc7662/.

## Managed OAuth candidate

See docs/MCP_MANAGED_OAUTH.md. A separate Access assertion verification prototype preserves the existing native OAuth contract without assuming Cloudflare opaque tokens are JWTs or support RFC 7662. The verified user mapping is not provisioned and the origin adapter is not mounted.
