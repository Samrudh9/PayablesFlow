# PayablesFlow

PayablesFlow is a vendor invoice and payment-obligation management platform for small businesses. Records are created and updated by Claude externally through MCP; PayablesFlow stores, validates, displays and manages them. The application contains **no AI model integration, no model API keys and no payment execution**.

## Stack

- **Backend**: Python 3.14, FastAPI, SQLAlchemy 2.x, Pydantic 2, Pydantic Settings
- **Frontend**: React 19, TypeScript, Vite, React Router, plain CSS
- **Database**: SQLite locally, PostgreSQL in production (`DATABASE_URL`)
- **MCP**: Official Python MCP SDK (`MCPServer`), Streamable HTTP transport
- **Auth**: Registered user accounts plus preserved demo account, signed HttpOnly session cookies for REST; Argon2id password hashes; independent bearer token for MCP
- **Tests**: pytest, httpx, official MCP client, opt-in PostgreSQL integration tests, Playwright E2E

## Architecture

Single FastAPI ASGI application exposing:

| Path | Purpose | Auth |
| --- | --- | --- |
| `/health`, `/api/health` | Deployment health check including database ping | Public |
| `/api/auth/login`, `/api/auth/register`, `/api/auth/logout`, `/api/auth/me` | Session login, self-registration, logout, session check | Login/register public; `me` requires cookie |
| `/api/*` (vendors, invoices, summary) | REST API | HttpOnly `pf_session` cookie |
| `/mcp`, `/mcp/` | MCP Streamable HTTP endpoint (both served directly, no redirect) | `Authorization: Bearer <MCP_BEARER_TOKEN>` |
| `/docs` | OpenAPI documentation | Public |

Key decisions:

- **Currency**: INR only. Amounts are stored as integer **paise** (`amount_paise`), accepted/returned as decimal strings such as `"25000.00"`, validated and converted with `Decimal` only (no floats). Negative, non-numeric, zero, or >2-decimal values are rejected.
- **Status workflow** (enforced in the shared service layer):
  - `draft -> pending_approval`
  - `pending_approval -> approved | rejected`
  - `approved -> paid`
  - `rejected` and `paid` are terminal. `paid` is bookkeeping only.
- **Editing**: only `draft` invoices may be edited (`PATCH /api/invoices/{id}` / MCP `update_invoice`).
- **Single service layer**: REST routes (`app/api.py`), auth routes (`app/auth.py`), and MCP tools (`app/mcp_server.py`) share `app/services.py` and the same database.
- **Transactions**: service writes commit once and roll back on any error (`_transaction` helper in `app/services.py`).
- **Authentication and accounts**: `POST /api/auth/register` validates full name, work email, business name, and password, hashes passwords with Argon2id, and atomically creates a user, an isolated workspace, and an owner membership. Duplicate emails are rejected case-insensitively. `POST /api/auth/login` checks the demo environment credentials (constant-time comparison) or a registered account password, then sets an HMAC-SHA256 signed session cookie (`pf_session`) with `HttpOnly`, `Secure` (configurable), `SameSite`, max-age, path `/`, and `Partitioned` when cross-site. All business REST endpoints require this cookie and filter every query by the authenticated user's workspace. MCP uses only its bearer middleware and is unaffected by cookie auth.
- **CORS and hosts**: `CORS_ORIGINS` (exact origins, credentials enabled), `TRUSTED_HOSTS`, and MCP host/origin allowlists (`MCP_ALLOWED_HOSTS`, `MCP_ALLOWED_ORIGINS`) are environment-configurable.
- **Database URL normalization**: `postgres://` and `postgresql://` URLs are converted to `postgresql+psycopg://` automatically, so Render's `DATABASE_URL` works unchanged.
- **Validation**: vendor existence, unique invoice number per vendor, `due_date >= issue_date`, monetary format, allowed status transitions, 404/409/422 errors.
- **Health checks**: `/health` and `/api/health` run `SELECT 1` against the database and return `{"status":"ok","database":"ok"}`, or 503 with a generic error when the database is unreachable.

## Project layout

```
backend/
  app/
    config.py      # environment settings and database URL normalization
    money.py       # Decimal <-> paise conversion
    db.py          # engine, session factory, Base, migration entry point
    models.py      # Workspace, User, WorkspaceMembership, Vendor, Invoice, status transitions
    schemas.py     # Pydantic request/response schemas
    services.py    # shared business logic (REST + MCP)
    auth.py        # login/register/logout, Argon2 hashing, rate limiting, signed cookie, principal
    api.py         # health + protected /api routes
    mcp_server.py  # MCP tools + bearer auth and /mcp path-normalization ASGI middleware
    cli.py         # init-db and idempotent seed-demo commands
    main.py        # create_app() factory, lifespan migrations, CORS/trusted hosts, mount /mcp
    migrations.py  # programmatic Alembic upgrade helper
  alembic.ini
  migrations/      # baseline + accounts/workspaces migration with data backfill
  tests/
    test_money.py
    test_services.py
    test_api.py
    test_auth.py
    test_registration.py
    test_migrations.py
    test_mcp.py
    test_cli.py
    test_postgres_integration.py   # opt-in via TEST_POSTGRES_URL
  pyproject.toml
frontend/
  src/
    api.ts         # typed fetch client (credentials: include) for /api/*
    types.ts       # backend contract types
    format.ts      # INR and date formatting
    status.ts      # status labels
    components/    # layout, modal, invoice form/table, status badges
    pages/         # Login, Dashboard, Invoices, Invoice detail, Vendors, Vendor detail
    styles.css
  tests/e2e.spec.ts
  playwright.config.ts
  vite.config.ts
render.yaml
RENDER_DEPLOYMENT.md
```

## Local setup and run

```bash
# Terminal 1 - backend
cd backend
uv sync
cp ../.env.example .env    # then edit values (see Environment variables)
uv run python -m app.cli init-db
uv run python -m app.cli seed-demo   # optional demo data, idempotent
uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000

# Terminal 2 - frontend
cd frontend
npm install
npm run dev                # http://localhost:5173, proxies /api to http://127.0.0.1:8000
```

The `--factory` flag is required because the app is created by `create_app()` after loading settings.

### Local cookie note
For local HTTP development set `COOKIE_SECURE=false` in `backend/.env` and keep `COOKIE_SAMESITE=lax`. In production use `COOKIE_SECURE=true` and `COOKIE_SAMESITE=none` when the frontend and API are on different sites (or `lax` for same-site).

## Accounts and demo login

Reviewers can create an account from the sign-up screen (`/signup` or `/?mode=register`). Registration creates a dedicated workspace for the business with the new user as owner, signs them in with the same HttpOnly session cookie, and redirects to the dashboard. Password requirements are at least 8 characters with uppercase, lowercase, and a number. Passwords are stored only as Argon2id hashes. Registration is rate limited per client IP (`REGISTRATION_RATE_LIMIT_MAX_ATTEMPTS`, default 10 per 900 seconds).

The original configurable demo account is preserved:

- Email: `DEMO_USER_EMAIL`
- Password: `DEMO_USER_PASSWORD`

The demo login continues to access the existing demo workspace. Existing production vendors and invoices are backfilled into that workspace by migration `0002_accounts_workspaces` without deletion or reset. Local `.env.example` demo placeholders are for development only. Set a real password and secrets before exposing the service.

## Environment variables

### Backend

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `DATABASE_URL` | Yes (prod) | `sqlite:///./payablesflow.db` | SQLite locally or PostgreSQL URL (`postgres://`/`postgresql://` auto-normalized to psycopg) |
| `MCP_BEARER_TOKEN` | Yes | none | Bearer token protecting `/mcp` and `/mcp/` |
| `SESSION_SECRET` | Yes | none | HMAC signing secret for session cookies, minimum 32 characters |
| `DEMO_USER_EMAIL` | Yes | none | Demo login email |
| `DEMO_USER_PASSWORD` | Yes | none | Demo login password |
| `COOKIE_SECURE` | No | `true` | Set `false` only for local HTTP development |
| `COOKIE_SAMESITE` | No | `lax` | `lax`, `strict`, or `none` (`none` requires `COOKIE_SECURE=true`) |
| `SESSION_TTL_SECONDS` | No | `28800` | Session cookie lifetime in seconds |
| `CORS_ORIGINS` | Yes (prod) | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated exact frontend origins allowed with credentials |
| `TRUSTED_HOSTS` | Yes (prod) | `127.0.0.1,localhost,testserver` | Comma-separated allowed Host headers; set to API hostname in production |
| `MCP_ALLOWED_HOSTS` | Yes (prod) | localhost patterns | Comma-separated host patterns allowed by MCP transport security |
| `MCP_ALLOWED_ORIGINS` | Yes (prod) | localhost patterns | Comma-separated Origin patterns allowed for `/mcp` and `/mcp/` |
| `MCP_WORKSPACE_SLUG` | No | `demo` | Workspace used by the static MCP bearer token |
| `REGISTRATION_RATE_LIMIT_MAX_ATTEMPTS` | No | `10` | Max registration attempts per client IP per process/window |
| `REGISTRATION_RATE_LIMIT_WINDOW_SECONDS` | No | `900` | Registration rate-limit window in seconds |
| `AUTO_CREATE_TABLES` | No | `true` | Run safe, idempotent Alembic migrations on startup |

### Frontend

| Variable | Required | Description |
| --- | --- | --- |
| `VITE_API_BASE_URL` | No (local proxy) / Yes (prod) | Backend origin, e.g. `https://payablesflow-api.onrender.com`. Leave empty for local Vite proxy. Never put backend secrets here. |

See `.env.example` for local example values. Never commit `.env` files or real credentials.

## Database initialization and demo seed

```bash
cd backend
uv run python -m app.cli init-db     # safe, idempotent Alembic upgrade to head
uv run python -m app.cli seed-demo   # idempotent demo vendors/invoices; never deletes
```

Migrations use Alembic under `backend/migrations/`. `0001_baseline` creates the original vendors/invoices schema for fresh databases or adopts an existing schema, and `0002_accounts_workspaces` adds users, workspaces, memberships, and `workspace_id` columns. Existing vendors and invoices are backfilled to the `demo` workspace in place; no production data is deleted or reset. Startup runs `alembic upgrade head` when `AUTO_CREATE_TABLES=true`.

`seed-demo` inserts 3 demo vendors and 6 invoices covering draft, pending approval, overdue, approved, rejected and paid statuses. Re-running skips existing records and reports created/existing counts as JSON.

## Health checks

- `GET /health` and `GET /api/health` are public and run a database `SELECT 1`.
- Healthy: HTTP 200 `{"status":"ok","database":"ok"}`
- Database failure: HTTP 503 `{"detail":{"status":"unavailable","database":"error"}}`
- Render health check path is `/health`.

## REST API

Public:

- `GET /health`, `GET /api/health`
- `POST /api/auth/login` - `{email, password}`; sets `pf_session` HttpOnly cookie
- `POST /api/auth/register` - `{full_name, email, business_name, password}`; creates user + workspace atomically, sets session cookie, returns 201 (409 duplicate email, 422 validation, 429 rate limited)
- `POST /api/auth/logout` - clears session cookie

Cookie protected (`pf_session`):

- `GET /api/auth/me`
- `POST /api/vendors` - `{name, email?, phone?}`
- `GET /api/vendors`
- `POST /api/invoices` - `{vendor_id, invoice_number, amount, issue_date, due_date, description?}`
- `GET /api/invoices` - filters: `vendor_id`, `status`, `overdue`
- `GET /api/invoices/{id}`
- `PATCH /api/invoices/{id}` - draft-only edits of `invoice_number`, `amount`, `issue_date`, `due_date`, `description`
- `PATCH /api/invoices/{id}/status` - `{status}`
- `GET /api/summary` - counts/amounts by status, total payable, overdue amount/count, paid amount

Overdue means status is `pending_approval` or `approved` and `due_date` is before today.

## MCP integration

Endpoint: `POST/GET/DELETE <host>/mcp` (Streamable HTTP), requiring `Authorization: Bearer <MCP_BEARER_TOKEN>`. This is independent of REST cookie authentication. Both `/mcp` and `/mcp/` are served directly with no redirect; use `/mcp` as the canonical Claude remote MCP URL.

Canonical production Claude MCP URL (Railway): `https://backend-payables.up.railway.app/mcp`

Tools: `create_vendor`, `create_invoice`, `list_vendors`, `list_invoices`, `update_invoice`, `update_invoice_status`, `get_payables_summary`.

MCP workspace scope: the static `MCP_BEARER_TOKEN` is bound to one workspace selected by `MCP_WORKSPACE_SLUG` (default `demo`). It operates only on that workspace and never on registered users' workspaces. Registered users' REST workspaces are isolated from each other and from the demo workspace. Per-user MCP workspace selection would require issuing per-workspace MCP credentials; it is intentionally not enabled for the shared static token.

Local example MCP client configuration:

```json
{
  "mcpServers": {
    "payablesflow": {
      "type": "http",
      "url": "https://<api-host>/mcp",
      "headers": {
        "Authorization": "Bearer <same value as MCP_BEARER_TOKEN>"
      }
    }
  }
}
```

Production Render values and Claude connection details are in [RENDER_DEPLOYMENT.md](RENDER_DEPLOYMENT.md).

## Tests

```bash
# Backend (SQLite)
cd backend && uv run pytest -q

# Backend including PostgreSQL integration tests (opt-in, dedicated disposable database)
cd backend && TEST_POSTGRES_URL="postgresql://user:pass@host:5432/payablesflow" uv run pytest tests/test_postgres_integration.py -q

# Frontend
cd frontend && npm run typecheck && npm run build && npm run lint

# E2E (starts backend + frontend; uses ports 8000/5173 by default)
cd frontend && npx playwright test
# If ports are busy: E2E_BACKEND_PORT=8011 E2E_FRONTEND_PORT=5181 npx playwright test
```

The PostgreSQL integration tests drop/recreate tables in the database pointed to by `TEST_POSTGRES_URL`; use a dedicated disposable database only.

## Deployment to Render

See [RENDER_DEPLOYMENT.md](RENDER_DEPLOYMENT.md) for the complete Render guide (PostgreSQL, FastAPI web service, React static site, `render.yaml`, environment variables, initialization, seeding, demo login, Claude MCP connection, verification).

## Security limitations

- Registration supports single-user-owned workspaces; there is no password reset, email verification, MFA, team invitations, role-based access control, or per-user audit trail.
- Registration is rate limited per client IP in each backend process (in-memory); login currently has no rate limiting or lockout. Use a shared rate-limit store if running multiple replicas.
- CSRF protection relies on `SameSite` cookies and JSON-only CORS; there is no separate CSRF token.
- MCP uses a single static bearer token bound to one configured workspace (`MCP_WORKSPACE_SLUG`, default `demo`), with no per-user tokens, scopes, rotations, or MCP access to registered workspaces.
- `/docs` and OpenAPI remain public unless disabled at deployment.
- Migrations run at startup; avoid running multiple migrating replicas simultaneously without a deployment gate.
