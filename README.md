# Autonomous Business OS

Persistent business workspace candidate for two verified users, backed by
Next.js/vinext, FastAPI, Supabase PostgreSQL and Cloudflare Python Workers.

**Status: release candidate, not deployed or validated in live staging.**
See [master roadmap](https://github.com/im-ulises/autonomous-business-os/issues/30)
and [staging handoff](docs/STAGING_HANDOFF.md).

## Local development

Node.js 22+, Python backend and private staging configuration are required.
Copy .env.example into a local ignored environment file, using only the
Supabase publishable key and authorized API URL. Never use a service-role
key in the browser.

```sh
npm install
npm run dev
npm run typecheck
npm run build
```

The authenticated interface covers companies, projects, tasks, clients,
documents, brand sheets, departments, quotes and software roadmaps with
varying degrees of editing support. Missing operations remain explicit.
The older local-only console is retained for reference, not served.
Crobi/Hermes/Forge/Timebox integrations and autonomous execution remain
disabled. Real identities, reviewed import, MCP, staging E2E and independent
release review are pending.

See [backend setup](backend/README.md) and [staging handoff](docs/STAGING_HANDOFF.md).
