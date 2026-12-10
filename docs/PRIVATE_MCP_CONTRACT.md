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
