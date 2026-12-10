# Managed OAuth candidate — separate from native issuer prototype

Status: proposed staging path; origin assertion verifier and unmounted SDK transport prototype. No infrastructure change or authorization to deploy.

Reference: Forma University (historical repository forge-university),
docs/PRIVATE_MCP_PLAYBOOK.md, verified client connection 2026-12-09.
Cloudflare Managed OAuth issues opaque client tokens, checks Access policy,
and forwards a signed application assertion to the origin. The origin must
validate that assertion; it is NOT an RFC 7662 response or a resource JWT.
Do not feed opaque client tokens into ResourceJWTVerifier or pretend Access
implements the stricter introspection contract.

## Intended flow

ChatGPT -> dedicated Cloudflare Access Managed OAuth application ->
private MCP origin -> explicit Access subject / verified Supabase UUID
mapping -> request-bound read assertion -> FastAPI -> existing ACL/RLS.

This reuses the proven OAuth provider rather than authoring a custom issuer.
The existing native resource JWT, introspection and delegation prototypes
remain separate; do not enable both authentication paths on the same route.

- Dedicated staging MCP hostname/path and Access AUD, never reuse the
  University or UI audience/policy. No public origin, workers.dev or
  alternate hostname bypass. Access policy explicitly permits intended
  users and denies service-token/non-user access.
- Require real Supabase invite and verified identity. Privately enroll a
  one-to-one mapping from signed Access sub to verified Supabase auth UUID.
  Email alone is never sufficient to link identities, and no auto-enrollment.
- Validate the signed Cf-Access-Jwt-Assertion header, exact configured team
  issuer, dedicated app audience, RS256 and times; require human identity.
  Reject all other headers as identity sources. Keys fetched from fixed
  issuer-host cert endpoint with no redirects and bounded caching.
- Separate origin route adapter must obtain identity from that header on
  every request, restrict host/path/origin and pass a verified internal
  grant into the existing read dispatcher. The read-only scope comes from
  the isolated application policy, NOT a claim about the opaque client ID
  or negotiated OAuth scopes. Do not expose write tools in this mode until
  consent, scope, idempotency and independent review are resolved.
- Verify actual revocation at Access and app-grant removal before deployment.
  The prototype verifier does not prove live Access revocation or prevent
  replay at an exposed origin. Require private origin and short configured
  sessions; bound downstream assertions to source expiry.
- Use staging only after #32/#27 authorization; real Inspector and ChatGPT
  connection, two users, revocation, malformed headers, private origin
  bypass test and durable read/write acceptance. Do not modify University.

## Sources

https://github.com/im-ulises/forge-university/blob/main/docs/PRIVATE_MCP_PLAYBOOK.md
https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/managed-oauth/
https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/

## SDK origin transport

app/mcp_access_transport.py composes the verified Access header and a separate
AccessDelegatedReader. SDK v2 handles protocol framing; legacy transport is
stateless and JSON-only. A request boundary denies other hosts, paths,
origins, methods and duplicate/missing assertions, strips opaque bearer,
cookies and legacy session IDs, and applies no-store. Tools receive the
actual SDK request Context and the reader verifies the signed assertion
again before signing the internal GET; no tool-supplied identity is trusted.
The internal read signer is reused without creating OAuth client grants.
Synthetic SDK HTTP tests cover two subjects and rejected origin requests;
this is not proof of Access edge policy or private network routing. Do not
expose the origin on workers.dev or another bypass path. This mode currently
supports reads only and has no independent live revocation store. Verify
SDK compatibility, exact Access forwarding behavior and actual client
revocation before staging activation. No deployment configuration is added.

## Runtime activation

See docs/MCP_STAGING_ACTIVATION.md for verified account inventory and an explicit staging-only native factory. Deployment remains blocked by review, infrastructure, real enrollment and live acceptance. This factory checks configuration; it cannot prove private routing or revocation.
