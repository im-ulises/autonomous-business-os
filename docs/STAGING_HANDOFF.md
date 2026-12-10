# Staging release handoff

This is the operational checklist for #27 and #30, not a claim of deployment.
The consolidated release PR #32 requires independent approval. Keep it draft until
the owner/reviewer has reviewed the full consolidated diff, not only the final
stacked delta. Do not merge the historical stack indiscriminately.

## Release gate

1. Consolidate a candidate against the actual default branch; preserve
   existing UI and document remaining limitations. The manual deployment
   workflow is not dispatchable until its definition is on the default
   branch. Do not deploy an unreviewed branch to work around this.
2. Run all checks on the exact candidate SHA. Request review from a separate
   authorized human collaborator; a self-review or AI summary is not an
   independent approval. Review migrations 001–010, RLS, authentication,
   write permissions, transaction handling, frontend session changes,
   approval evidence and rollback.
3. Protect the GitHub staging environment, restrict allowed refs and require
   approval. Set RELEASE_PR to the consolidated release PR number if needed.
   The workflow checks the requested SHA, PR head, four successful checks
   and an independent human collaborator's approval on that SHA.
   A passing workflow guard does not prove security review quality.
4. Provision isolated staging database and identity configuration. Do not
   attach real client data or production credentials. Inspect migration
   history, back up before migration, run the exact reviewed 010, verify
   all 26 FORCE RLS tables and the /readyz contract.
5. In Supabase Auth, configure invite-only verified email users and asymmetric
   signing keys, approved redirect URLs and delivery. The operator must invite
   the two intended people privately and verify their identities. Never insert
   fake auth.users rows or fabricate subjects. Bootstrap workspace ownership
   from a verified subject through a trusted administrative transaction.
6. Create the restricted dedicated database LOGIN only through the private
   secret-management workflow. Verify membership and lack of elevated role
   privileges. Provision separate Hyperdrive with upstream TLS and query
   caching disabled. Confirm actual origin and login manually.
7. Set staging-only deployment variables and secrets in protected GitHub
   environment. Never publish passwords, service-role keys, invite links,
   real access tokens or private emails in issues/logs. Follow
   backend/cloudflare/PYTHON_WORKERS.md.
8. Dispatch staging with reviewed SHA, verify cold start and /healthz,
/readyz, valid end-user JWT and invalid/expired/forged token rejection,
   exact CORS, separate owner/editor browsers, persistence after reload,
   grant/revoke isolation, quotes, My Tasks, and credential rotation.
9. Review backup/restore and rollback. Do not deploy production until M6
   and separate explicit authorization. MCP remains a separate gated task.

## Current evidence

At d9cd9ef: three CI checks passed and 53 backend tests passed, including
HTTP operations with PostgreSQL FORCE RLS under the restricted API role.
Identity is synthetic in those tests, not real Supabase Auth or edge runtime.
No independent reviewer has approved the consolidated release candidate. The last inventory found
9 migrations, 25 FORCE RLS tables, zero auth users/workspaces/projects,
the dedicated login disabled, and no Autonomous OS Hyperdrive or API Worker.
Recheck all live state before writing.

## Boundaries

No production deployment, plan purchase, credentials in Git, direct public
database exposure, fake users, import of historical approvals as verified,
or integration with Forge/Hermes/Crobi/Timebox during this gate.

## Consolidation candidate

The release candidate branches from 613ce7b, the complete #31 head, which
was 155 commits ahead of main with no divergence. It preserves the entire
stack #1–#20, #23, #25, #26, #28, #29 and #31 without rewriting history.
Parallel #24 contributes the typography variables and CSS adaptations;
its branch-specific CI workflow is superseded by the main build check.
IBM Plex is preferred when installed locally; fallback fonts remain usable.
Third-party Google Fonts requests are intentionally omitted; bundled font
assets remain a separate visual refinement. Parallel #21 Hermes is deferred.
No historical PR is closed or merged automatically.
The gate now additionally requires the full main-target build. Set the
protected AUTONOMOUS_RELEASE_PR variable to the consolidated PR number.
The legacy console is retained as source only; /demo, /api/docs and
/api/crobi/status are disabled unconditionally. The authenticated UI has
no demo links. The CI import-graph regression checks that public route
entrypoints cannot reach legacy sample/client-specific modules. Verify the
actual deployed assets too; this is not a guarantee about older builds or
public Git history. Existing UI gaps, OAuth MCP, reviewed import and real
staging remain explicit review items. CI is not
independent review or authorization for release.

### Artifact inspection

The frontend CI includes a post-build scan of generated output directories
for legacy-specific identifiers and client seed markers. The check fails
if no compiled JavaScript is found, so a changed bundler output path cannot
silently pass. It supplements the source import graph; it does not prove
that every possible confidential string is absent or remove old deployments.
Review public repository contents and historical preview deployments
separately before introducing real company data.
