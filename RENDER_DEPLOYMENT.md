# Render Deployment Guide

PayablesFlow deploys as three Render resources:

1. **PostgreSQL database** (`payablesflow-db`)
2. **FastAPI web service** (`payablesflow-api`) serving `/api/*`, `/health`, and `/mcp` (also `/mcp/`)
3. **React static site** (`payablesflow-web`) serving the Vite production build

The Blueprint file `render.yaml` at the repository root defines all three. You can use the Blueprint flow or follow the manual dashboard steps below. **Nothing in this guide is deployed automatically by this repository.**

Reviewed against the current Render Blueprint specification, region support, health-check behavior, and static-site routing docs (December 2026).

## Render resources and Blueprint configuration

### 1. PostgreSQL database (`payablesflow-db`)

`render.yaml`:

- `name: payablesflow-db`
- `databaseName: payablesflow`
- `user: payablesflow`
- `region: oregon` (must match the API service region)
- `postgresMajorVersion: "17"` (matches the version verified for this app; Render defaults to 18 for new databases)
- No `plan` is set, so Render uses its default for a new database. Choose an explicit plan in the Dashboard if you need a specific size or production persistence guarantees. Free-plan resources have limitations (for example, free web services spin down and free Postgres has plan restrictions) and are not suitable for persistent production data.

Render exposes two connection URLs: an **internal URL** for services in the same account and region, and an **external URL** for everything else. The Blueprint passes the **internal** URL to the API:

```yaml
- key: DATABASE_URL
  fromDatabase:
    name: payablesflow-db
    property: connectionString
```

Render's `connectionString` property has the form `postgresql://USER:PASSWORD@INTERNAL_HOST:PORT/DATABASE`. The backend automatically normalizes `postgresql://` / `postgres://` to `postgresql+psycopg://` for SQLAlchemy with psycopg 3, so no manual conversion is needed. The database and API must remain in the same region to use the private internal URL.

### 2. FastAPI web service (`payablesflow-api`)

`render.yaml`:

- `runtime: python`, `rootDir: backend`, `region: oregon`
- `PYTHON_VERSION: "3.14.10"` (Render requires a fully qualified version when using this env var; matches `backend/pyproject.toml` `requires-python = ">=3.14"`)
- `UV_VERSION: "0.13.7"` — Render automatically provides `uv` when `uv.lock` is present in the service root directory. `backend/uv.lock` is present and was verified with `uv 0.13.7` (`uv sync --frozen --no-dev` and `uv run --no-sync` both succeed).
- Build command: `uv sync --frozen --no-dev`
- Start command: `uv run --no-sync python -m app.cli init-db && uv run --no-sync uvicorn app.main:create_app --factory --host 0.0.0.0 --port $PORT`
- Health check path: `/health` (HTTP GET, must return 2xx/3xx within 5 seconds; `/health` runs a database `SELECT 1` and returns 503 if the database is unreachable)

`init-db` runs idempotent Alembic migrations to head (`0001_baseline`, then `0002_accounts_workspaces`). `AUTO_CREATE_TABLES=true` also runs migrations during startup. Existing vendors/invoices are backfilled into the `demo` workspace in place; no data is dropped or reset.

### 3. React static site (`payablesflow-web`)

`render.yaml`:

- `type: web`, `runtime: static`, `rootDir: frontend` (static sites do not support a `region` field; they are served from Render's global CDN)
- Build command: `npm ci && npm run build`
- Publish directory: `./dist` (relative to `rootDir: frontend`; Vite outputs to `frontend/dist`)
- SPA rewrite rule: `source: /*` -> `destination: /index.html`, `type: rewrite`. Render still serves existing static files first; unknown paths such as `/invoices/5` fall back to `index.html` so React Router works on refresh.
- `VITE_API_BASE_URL` is wired from the API service at build time:

```yaml
- key: VITE_API_BASE_URL
  fromService:
    name: payablesflow-api
    type: web
    envVarKey: RENDER_EXTERNAL_URL
```

`RENDER_EXTERNAL_URL` is Render's built-in full URL for the API service (for example `https://payablesflow-api.onrender.com`). If you add a custom domain for the API, replace this reference with a literal `value: https://api.yourdomain.com` (or update the static site env var and rebuild), because `RENDER_EXTERNAL_URL` remains the `onrender.com` URL.

### Environment variables wired automatically by the Blueprint

- `DATABASE_URL` <- `payablesflow-db` `connectionString` (internal PostgreSQL URL)
- `TRUSTED_HOSTS` <- API service `RENDER_EXTERNAL_HOSTNAME` via self-reference (expected: `payablesflow-api.onrender.com`)
- `MCP_ALLOWED_HOSTS` <- API service `RENDER_EXTERNAL_HOSTNAME` via self-reference
- `VITE_API_BASE_URL` <- API service `RENDER_EXTERNAL_URL` via `fromService`
- `MCP_BEARER_TOKEN` and `SESSION_SECRET`: generated securely by Render (`generateValue: true`, base64-encoded 256-bit random values). They are never committed to git.
- `COOKIE_SECURE=true`, `COOKIE_SAMESITE=none`, `SESSION_TTL_SECONDS=28800`, `AUTO_CREATE_TABLES=true`
- `MCP_ALLOWED_ORIGINS=https://claude.ai,https://claude.com` (Claude connector origins; adjust if your Claude client sends a different Origin header)

### Blueprint prompts on first sync (`sync: false`)

Render prompts for these values **only during the initial Blueprint creation**. They are not stored in `render.yaml` and Render ignores updates to `sync: false` entries on later Blueprint syncs; change them later in the Render Dashboard.

| Variable | Expected value at first prompt |
| --- | --- |
| `DEMO_USER_EMAIL` | Your chosen demo login email |
| `DEMO_USER_PASSWORD` | A strong unique demo password (never commit it) |
| `CORS_ORIGINS` | `https://payablesflow-web.onrender.com` (the exact deployed static site origin; use the actual URL if Render assigns a suffix, or your custom frontend domain) |

After the first deploy, open each service and confirm its actual `onrender.com` URL:

- If the static site URL is not `https://payablesflow-web.onrender.com`, update the API service's `CORS_ORIGINS` in the Dashboard (Environment -> Edit) to the exact static origin and redeploy/restart the API.
- `CORS_ORIGINS` must contain exact origins with scheme and no trailing slash. Do not use `*`, because the API enables credentialed CORS for session cookies.
- If the API gets a custom domain, update `TRUSTED_HOSTS`, `MCP_ALLOWED_HOSTS`, and `CORS_ORIGINS` manually (for example `TRUSTED_HOSTS=payablesflow-api.onrender.com,api.yourdomain.com`, `MCP_ALLOWED_HOSTS` same comma list). Render uses the verified custom domain as the `Host` header for HTTP health checks, so the custom domain must be trusted or health checks will receive 400.
- For custom domains, replace the `VITE_API_BASE_URL` `fromService` block with `value: https://api.yourdomain.com` and rebuild the static site.

## Manual dashboard deployment (alternative to Blueprint)

### 1. Create PostgreSQL

1. Render Dashboard -> **New +** -> **Postgres**.
2. Name `payablesflow-db`, Database `payablesflow`, User `payablesflow`.
3. Choose a **region** (default `oregon`). Use the **same region** for the API web service. Regions cannot be changed later.
4. Optionally choose PostgreSQL **17** (matches the tested version; Render defaults to 18).
5. Choose a plan and create the database.
6. Copy the **Internal Database URL** (`postgresql://...`). Do not use the external URL for the web service.

### 2. Create the FastAPI web service

1. Render Dashboard -> **New +** -> **Web Service**, connect the repository.
2. Root Directory: `backend`
3. Runtime: Python 3.14; set `PYTHON_VERSION=3.14.10` if needed.
4. Region: same as the database.
5. Build Command: `uv sync --frozen --no-dev`
6. Start Command: `uv run --no-sync python -m app.cli init-db && uv run --no-sync uvicorn app.main:create_app --factory --host 0.0.0.0 --port $PORT`
7. Health Check Path: `/health`
8. Add the API environment variables from the table below and deploy.

### 3. Create the React static site

1. Render Dashboard -> **New +** -> **Static Site**, connect the repository.
2. Root Directory: `frontend`
3. Build Command: `npm ci && npm run build`
4. Publish Directory: `dist`
5. Environment variable at build time: `VITE_API_BASE_URL=https://<actual-api-host>` (for example `https://payablesflow-api.onrender.com`). Changing it later requires a rebuild.
6. Redirects/Rewrites: add a **Rewrite** rule with Source `/*`, Destination `/index.html`. (Built static assets are served directly; the rule provides SPA fallback for React Router paths.)
7. Deploy.

Never add `MCP_BEARER_TOKEN`, `SESSION_SECRET`, `DEMO_USER_PASSWORD` or any backend secret to the static site. The frontend only needs `VITE_API_BASE_URL`.

### 4. Wire the services together

After all three exist:

1. Set API `CORS_ORIGINS` to the exact static site origin (for example `https://payablesflow-web.onrender.com`).
2. Set API `TRUSTED_HOSTS` to the API hostname(s): `payablesflow-api.onrender.com`, plus any verified custom domain.
3. Set API `MCP_ALLOWED_HOSTS` to the same hostname list.
4. Keep `MCP_ALLOWED_ORIGINS=https://claude.ai,https://claude.com` or add any browser origin your MCP client sends. Requests with no `Origin` header (Claude Desktop/CLI-style clients) are allowed; browser origins must match the allowlist or the endpoint returns 403 `Invalid Origin header`.
5. Confirm the static site's `VITE_API_BASE_URL` is the deployed API URL and rebuild the static site if you changed it.
6. Redeploy the API after changing any backend environment variable.

## Required backend environment variables (manual setup)

| Variable | Required | Production value / source |
| --- | --- | --- |
| `DATABASE_URL` | Yes | Render PostgreSQL **internal** URL from `/payablesflow-db` (`postgresql://...`) |
| `MCP_BEARER_TOKEN` | Yes | Random secret; `python -c "import secrets; print(secrets.token_urlsafe(32))"` or Render `generateValue`; copy from Dashboard for Claude config |
| `SESSION_SECRET` | Yes | Random secret 32+ chars; `python -c "import secrets; print(secrets.token_urlsafe(48))"` or Render `generateValue` |
| `DEMO_USER_EMAIL` | Yes | Your demo login email; never commit |
| `DEMO_USER_PASSWORD` | Yes | Strong unique demo password; never commit |
| `COOKIE_SECURE` | Yes | `true` |
| `COOKIE_SAMESITE` | Yes | `none` for cross-site Render URLs, or `lax` for a shared custom domain/site |
| `CORS_ORIGINS` | Yes | Exact deployed static site origin, e.g. `https://payablesflow-web.onrender.com` (comma-separated if multiple) |
| `TRUSTED_HOSTS` | Yes | API hostname(s), e.g. `payablesflow-api.onrender.com`; include custom domains |
| `MCP_ALLOWED_HOSTS` | Yes | API hostname(s), e.g. `payablesflow-api.onrender.com`; include custom domains |
| `MCP_ALLOWED_ORIGINS` | Yes | `https://claude.ai,https://claude.com` (comma-separated allowed origins) |
| `PYTHON_VERSION` | Recommended | `3.14.10` (fully qualified) |
| `UV_VERSION` | Optional | `0.13.7` (Render's current default; verified with `backend/uv.lock`) |
| `AUTO_CREATE_TABLES` | Optional | `true` |
| `SESSION_TTL_SECONDS` | Optional | `28800` |

Notes:

- `COOKIE_SAMESITE=none` requires `COOKIE_SECURE=true`; browsers reject `SameSite=None` cookies without `Secure`.
- Render's Blueprint `generateValue` creates a random base64 256-bit value only if the variable does not already exist. View/copy `MCP_BEARER_TOKEN` from the API service's Environment page when configuring Claude; never paste it into the frontend or commit it.
- If Render's shell/Blueprint prompts are not used, set these in Dashboard -> Environment; do not commit real values.

## Database initialization and demo seeding

- Tables are migrated automatically on every boot (`AUTO_CREATE_TABLES=true`) and by `init-db` in the start command. Migrations are additive: existing vendors/invoices are backfilled into the demo workspace and never dropped.
- Seeding is optional and must be run once after the API is healthy. In the Render Dashboard, open the **payablesflow-api** service -> **Shell** (or create a One-off Job that runs the command) and run:

```bash
# The Shell normally opens in the service root directory (backend).
# If it opens at the repository root instead, run: cd backend
uv run --no-sync python -m app.cli seed-demo
```

`seed-demo` is idempotent and non-destructive: it skips vendors already present by name and invoices already present by vendor + invoice number. It inserts 3 demo vendors and 6 demo invoices spanning draft, pending approval, overdue, approved, rejected, and paid statuses. It never deletes or overwrites existing records. Do not run it on a database containing real data you do not want mixed with demo records.

## Post-deploy verification

```bash
curl -i https://<api-host>/health
# Expected: HTTP 200 {"status":"ok","database":"ok"}

curl -i https://<api-host>/api/vendors
# Expected: HTTP 401 {"detail":"Authentication required"}

curl -i -X POST https://<api-host>/mcp -H 'Content-Type: application/json' -d '{}'
# Expected: HTTP 401 with WWW-Authenticate: Bearer, with no 3xx redirect
# /mcp/ behaves identically
```

Then in a browser:

1. Open `https://<static-site-host>/` (or your frontend custom domain). The login screen should load.
2. Sign in with `DEMO_USER_EMAIL` / `DEMO_USER_PASSWORD`.
3. Confirm the dashboard loads, create a vendor and invoice, and move an invoice through approval to paid.
4. Confirm in browser dev tools that `pf_session` is `HttpOnly`, `Secure`, and `SameSite=None` (or `Lax` if configured).
5. Refresh a deep link such as `/invoices/1`; the SPA rewrite should serve the app without a Render 404.
6. Confirm network requests from the frontend go to the deployed API origin (`VITE_API_BASE_URL`) with credentials.
7. Open `/signup` (or `/?mode=register`), create a new account, and confirm the dashboard starts empty and isolated from demo data; sign out and sign back in with the new account.

## Demo login

Reviewers can self-register at `/signup` or `/?mode=register`. Registration atomically creates a user, workspace, and owner membership, hashes the password with Argon2id, and sets the same HttpOnly session cookie. The preserved demo user is configured through backend environment variables:

- Email: value of `DEMO_USER_EMAIL`
- Password: value of `DEMO_USER_PASSWORD`

`POST /api/auth/login` verifies credentials and sets an HMAC-signed, HttpOnly `pf_session` cookie. All business REST endpoints under `/api/*` require this cookie. `/health` and `/api/health` are public for Render health checks.

## Claude MCP connection

Local endpoint: `http://localhost:8000/mcp`  
Production endpoint: `https://<api-host>/mcp` (for example `https://payablesflow-api.onrender.com/mcp`)  
Canonical Railway production endpoint for Claude: `https://backend-payables.up.railway.app/mcp`

Both `/mcp` and `/mcp/` are accepted directly for POST/GET/DELETE with no trailing-slash redirect. Use `/mcp` as the canonical Claude remote MCP URL.

Transport: Streamable HTTP. Authentication is independent of the demo login cookie and uses the generated `MCP_BEARER_TOKEN`:

```
Authorization: Bearer <MCP_BEARER_TOKEN>
```

Example MCP client configuration (Claude Desktop style):

```json
{
  "mcpServers": {
    "payablesflow": {
      "type": "http",
      "url": "https://<api-host>/mcp",
      "headers": {
        "Authorization": "Bearer <MCP_BEARER_TOKEN from Render Dashboard>"
      }
    }
  }
}
```

- For Claude web/desktop remote connectors that accept custom headers, enter the URL and the `Authorization` header.
- If the connector only supports OAuth-based remote MCP servers, use an MCP client/gateway that can send the static bearer header.
- If the endpoint returns `403 Invalid Origin header`, add the MCP client's origin to `MCP_ALLOWED_ORIGINS` in the API service environment and redeploy.
- If it returns `421 Invalid Host header`, confirm `MCP_ALLOWED_HOSTS` contains the exact API hostname (and custom domain if used).
- Never put `MCP_BEARER_TOKEN` in the React frontend, screenshots, logs, or git.

Tools exposed: `create_vendor`, `create_invoice`, `list_vendors`, `list_invoices`, `update_invoice`, `update_invoice_status`, `get_payables_summary`.

The static MCP bearer token is scoped to the workspace named by `MCP_WORKSPACE_SLUG` (default `demo`). It cannot access registered users' workspaces, and new accounts never share the demo workspace.

## Operational notes

- Use HTTPS only; Render provides managed TLS on `*.onrender.com` and custom domains.
- Use a strong unique `DEMO_USER_PASSWORD`; the demo auth is intentionally single-user and is not a full identity system.
- PostgreSQL backups and point-in-time recovery depend on the Render plan; configure backups before relying on production data.
- Schema management uses Alembic migrations under `backend/migrations/`; startup and `init-db` run `upgrade head`. Never edit production data manually; deploy new revisions through code. Registration is rate limited per client IP per process (`REGISTRATION_RATE_LIMIT_MAX_ATTEMPTS`, `REGISTRATION_RATE_LIMIT_WINDOW_SECONDS`).
- Health checks call the database (`SELECT 1`) and return 503 if it is unreachable.
- Keep `MCP_ALLOWED_HOSTS`, `TRUSTED_HOSTS`, `MCP_ALLOWED_ORIGINS`, and `CORS_ORIGINS` updated whenever custom domains are added.
