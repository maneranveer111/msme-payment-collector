# MSME Payment Collector

Backend skeleton for the MSME Payment Collector (FastAPI + SQLAlchemy 2 + psycopg 3 + Alembic + Neon Postgres).

See `AGENTS.md` and `LEGAL_RULES.md` before making changes.

## Local Setup (No Docker)

### 1. Create a virtual environment and install dependencies

**Windows (PowerShell):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `backend/.env` and set `DATABASE_URL` to your Neon Postgres connection string (and `TEST_DATABASE_URL` to a separate Neon branch if running database tests).

### 2. Run database migrations

From `backend/` (with the virtual environment activated):

```bash
alembic upgrade head
```

### 3. Run the API server

From `backend/`:

```bash
uvicorn app.main:app --reload --port 8001
```

On Windows PowerShell you can also run `.\run-dev.ps1` from `backend/`.

Check endpoints:
- `GET http://127.0.0.1:8001/health` (no DB access)
- `GET http://127.0.0.1:8001/health/db` (runs `SELECT 1`)

### API Endpoints

| Method | Path | Allowed Roles / Auth |
| --- | --- | --- |
| `GET` | `/health` | Public (no DB) |
| `GET` | `/health/db` | Public |
| `POST` | `/auth/register` | Public |
| `POST` | `/auth/login` | Public |
| `POST` | `/auth/refresh` | Public (refresh token) |
| `POST` | `/auth/logout` | Public (refresh token) |
| `GET` | `/me` | Authenticated user |
| `POST` | `/businesses` | Authenticated user |
| `GET` | `/businesses` | Authenticated user (member businesses) |
| `GET` | `/businesses/{business_id}` | `owner`, `staff`, `accountant` |
| `PATCH` | `/businesses/{business_id}` | `owner` |
| `GET` | `/businesses/{business_id}/members` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/members` | `owner` |
| `DELETE` | `/businesses/{business_id}/members/{user_id}` | `owner` |
| `POST` | `/businesses/{business_id}/buyers` | `owner`, `staff`, `accountant` |
| `GET` | `/businesses/{business_id}/buyers` | `owner`, `staff`, `accountant` |
| `GET` | `/businesses/{business_id}/buyers/{buyer_id}` | `owner`, `staff`, `accountant` |
| `PATCH` | `/businesses/{business_id}/buyers/{buyer_id}` | `owner`, `staff`, `accountant` |
| `DELETE` | `/businesses/{business_id}/buyers/{buyer_id}` | `owner` (archives buyer) |
| `GET` | `/interest-rates` | Authenticated user |
| `POST` | `/businesses/{business_id}/invoices` | `owner`, `staff`, `accountant` |
| `GET` | `/businesses/{business_id}/invoices` | `owner`, `staff`, `accountant` |
| `GET` | `/businesses/{business_id}/invoices/{invoice_id}` | `owner`, `staff`, `accountant` |
| `PATCH` | `/businesses/{business_id}/invoices/{invoice_id}` | `owner`, `staff`, `accountant` (drafts: any field; confirmed: `notes`, `po_number` only) |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/confirm` | `owner`, `accountant` |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/cancel` | `owner` |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/amend` | `owner`, `accountant` |
| `GET` | `/businesses/{business_id}/invoices/{invoice_id}/summary` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/acceptance-events` | `owner`, `staff`, `accountant` |
| `GET` | `/businesses/{business_id}/invoices/{invoice_id}/acceptance-events` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/acceptance-link` | `owner`, `staff`, `accountant` |
| `DELETE` | `/businesses/{business_id}/invoices/{invoice_id}/acceptance-link` | `owner`, `staff`, `accountant` |
| `GET` | `/public/acceptance/{token}` | Public (token-gated, IP rate-limited) |
| `POST` | `/public/acceptance/{token}/confirm` | Public (token-gated, IP rate-limited) |
| `POST` | `/public/acceptance/{token}/object` | Public (token-gated, IP rate-limited) |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/documents` | `owner`, `staff`, `accountant` (multipart upload) |
| `GET` | `/businesses/{business_id}/invoices/{invoice_id}/documents` | `owner`, `staff`, `accountant` |
| `GET` | `/businesses/{business_id}/documents/{doc_id}/download` | `owner`, `staff`, `accountant` |
| `DELETE` | `/businesses/{business_id}/documents/{doc_id}` | `owner` (soft delete with reason) |
| `GET` | `/businesses/{business_id}/invoices/{invoice_id}/evidence-manifest` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/disputes` | `owner`, `staff`, `accountant` |
| `GET` | `/businesses/{business_id}/invoices/{invoice_id}/disputes` | `owner`, `staff`, `accountant` |
| `GET` | `/businesses/{business_id}/invoices/{invoice_id}/disputes/{dispute_id}` | `owner`, `staff`, `accountant` |
| `PATCH` | `/businesses/{business_id}/invoices/{invoice_id}/disputes/{dispute_id}` | `owner`, `staff`, `accountant` (open only) |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/disputes/{dispute_id}/resolve` | `owner`, `accountant` |
| `GET` | `/businesses/{business_id}/invoices/import-template` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/invoices/import` | `owner`, `staff`, `accountant` (`dry_run=true|false`) |
| `POST` | `/businesses/{business_id}/payments` | `owner`, `staff`, `accountant` |
| `GET` | `/businesses/{business_id}/payments` | `owner`, `staff`, `accountant` |
| `GET` | `/businesses/{business_id}/payments/{payment_id}` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/payments/{payment_id}/events` | `deposited`/`cleared`/`bounced`: all; `verified`/`reversed`: `owner`, `accountant` |
| `POST` | `/businesses/{business_id}/payments/{payment_id}/allocations` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/payments/{payment_id}/allocations/release` | `owner`, `accountant` |
| `POST` | `/businesses/{business_id}/payments/{payment_id}/auto-allocate` | `owner`, `accountant` |
| `GET` | `/businesses/{business_id}/payments/{payment_id}/receipt` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/adjustments` | `owner`, `accountant` |
| `GET` | `/businesses/{business_id}/invoices/{invoice_id}/adjustments` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/adjustments/{adj_id}/void` | `owner` |
| `GET` | `/businesses/{business_id}/invoices/{invoice_id}/ledger` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/bank-accounts` | `owner`, `accountant` |
| `GET` | `/businesses/{business_id}/bank-accounts` | `owner`, `accountant` |
| `PATCH` | `/businesses/{business_id}/bank-accounts/{account_id}` | `owner`, `accountant` |
| `DELETE` | `/businesses/{business_id}/bank-accounts/{account_id}` | `owner`, `accountant` (archives) |
| `POST` | `/businesses/{business_id}/statements/preview` | `owner`, `accountant` |
| `POST` | `/businesses/{business_id}/statements/import` | `owner`, `accountant` |
| `GET` | `/businesses/{business_id}/statements` | `owner`, `accountant` |
| `GET` | `/businesses/{business_id}/statements/{upload_id}/rows` | `owner`, `accountant` |
| `POST` | `/businesses/{business_id}/statement-rows/{row_id}/match` | `owner`, `accountant` |
| `POST` | `/businesses/{business_id}/statement-rows/{row_id}/create-payment` | `owner`, `accountant` |
| `POST` | `/businesses/{business_id}/statement-rows/{row_id}/ignore` | `owner`, `accountant` |
| `POST` | `/businesses/{business_id}/statement-rows/{row_id}/unignore` | `owner`, `accountant` |
| `DELETE` | `/businesses/{business_id}/statements/{upload_id}/file` | `owner`, `accountant` (purges stored bytes) |
| `POST` | `/businesses/{business_id}/statements/{upload_id}/redact-unmatched` | `owner` (redacts unmatched narrations) |
| `GET` | `/reminders/template-review` | Public |
| `GET` | `/businesses/{business_id}/reminders` | `owner`, `staff`, `accountant` |
| `GET` | `/businesses/{business_id}/reminders/{reminder_id}` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/reminders/preview` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/reminders` | `owner`, `staff`, `accountant` (manual draft) |
| `PATCH` | `/businesses/{business_id}/reminders/{reminder_id}` | `owner`, `staff`, `accountant` (draft only) |
| `POST` | `/businesses/{business_id}/reminders/{reminder_id}/approve` | `owner`, `accountant` |
| `POST` | `/businesses/{business_id}/reminders/{reminder_id}/regenerate` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/reminders/{reminder_id}/cancel` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/reminders/{reminder_id}/mark-sent` | `owner`, `accountant` (whatsapp approved only) |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/promises` | `owner`, `staff`, `accountant` |
| `GET` | `/businesses/{business_id}/invoices/{invoice_id}/promises` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/promises/{promise_id}/cancel` | `owner`, `accountant` |
| `GET` | `/notifications` | Authenticated user |
| `POST` | `/notifications/{notification_id}/read` | Authenticated user |
| `POST` | `/notifications/read-all` | Authenticated user |
| `POST` | `/businesses/{business_id}/buyers/{buyer_id}/reminders-opt-in` | `owner`, `accountant` |
| `GET` | `/public/unsubscribe/{token}` | Public (token-gated, IP rate-limited) |
| `POST` | `/public/unsubscribe/{token}` | Public (token-gated, IP rate-limited) |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/acknowledgements` | `owner`, `staff`, `accountant` |
| `GET` | `/businesses/{business_id}/invoices/{invoice_id}/acknowledgements` | `owner`, `staff`, `accountant` |
| `POST` | `/businesses/{business_id}/invoices/{invoice_id}/write-off` | `owner` |
| `POST` | `/businesses/{business_id}/claims/readiness` | `owner`, `accountant` |
| `POST` | `/businesses/{business_id}/claims` | `owner`, `accountant` |
| `POST` | `/businesses/{business_id}/claims/{claim_id}/generate-pack` | `owner`, `accountant` |
| `GET` | `/businesses/{business_id}/claims` | `owner`, `accountant` |
| `GET` | `/businesses/{business_id}/claims/{claim_id}` | `owner`, `accountant` |
| `GET` | `/businesses/{business_id}/claims/{claim_id}/download` | `owner`, `accountant` |
| `POST` | `/businesses/{business_id}/claims/{claim_id}/filed` | `owner` |
| `POST` | `/businesses/{business_id}/claims/{claim_id}/events` | `owner`, `accountant` |
| `POST` | `/businesses/{business_id}/claims/{claim_id}/close` | `owner` |
| `GET` | `/businesses/{business_id}/dashboard` | `owner`, `staff`, `accountant` |
| `POST` | `/internal/tick` | `X-Tick-Secret` header |

**Configuration settings (names only):** `LIMITATION_YEARS`, `CLAIM_PACK_MAX_MB`, `CLAIM_INCLUDE_EVIDENCE_FILES`, `DAILY_RUN_HOUR_IST` (see `backend/.env.example`).

**Statement & reminder notes:**
- To undo a mistaken statement match, record a `reversed` payment event via `POST /businesses/{business_id}/payments/{payment_id}/events` (after releasing any active allocations).
- To remove unrelated personal transactions from an uploaded statement, the owner can call `POST /businesses/{business_id}/statements/{upload_id}/redact-unmatched` (replaces unmatched narrations with `[removed]`).
- Opting out via `/public/unsubscribe/{token}` stops automated reminders only; the supplier's legal rights under the MSMED Act are unaffected.

### Background Jobs on Free Hosting
Free-tier web services sleep or restart at any time, so background work uses a Postgres `jobs` table (`SELECT ... FOR UPDATE SKIP LOCKED`) instead of Celery/Redis, while allowing Neon's free Postgres compute to sleep when idle:
- **Monitor 1**: calls `GET /health` every 10 minutes (keeps the Render service awake, no database access).
- **Monitor 2**: calls `POST /internal/tick` with the `X-Tick-Secret: <TICK_SECRET>` header once a day at 09:00 IST.
- **Do NOT call `POST /internal/tick` every few minutes** because that keeps Neon awake and uses up the free compute hours.
- When `APP_ENV=production` (`SCHEDULER_ENABLED` defaults to true only in production), the in-process scheduler keeps an in-memory `next_run` time and touches the database only once per IST day at or after `DAILY_RUN_HOUR_IST` (default `9`, with catch-up if missed), when a job is enqueued by an API call in that process (after a 2-second delay), or at a failed job's known retry `run_after` time.
- **Rate limits (# VERIFY):** IP-based rate limits are best-effort behind the reverse proxy (`client_ip` reads `request.client.host` populated by uvicorn `--proxy-headers`, never raw `X-Forwarded-For`); the per-email login limit (10 failures / 15 min) and global login failure cap (300/min) are the real brute-force protection. All limiters are bounded in memory (`<= 10,000` keys) and reset when the free-tier process restarts.
- **Password reset & invite registration:** There is no self-service "Forgot password" email flow in the pilot; an operator can reset a user's password via `python scripts/reset_password.py --email <email>` (revokes all active sessions). In production, `REGISTRATION_MODE` defaults to `"invite"` (`REGISTRATION_INVITE_CODE` >= 12 chars required). `REFRESH_REUSE_GRACE_SECONDS` (default `15`) allows two browser tabs refreshing within 15s without false reuse revocation.

### Production checklist
Set these environment variables on Render (names only; never commit values):
- `APP_ENV=production`
- `DATABASE_URL`
- `JWT_SECRET` (at least 32 characters)
- `TICK_SECRET` (at least 32 characters)
- `CORS_ORIGINS` (comma-separated, no `*`, no `localhost` or `127.0.0.1`)
- `APP_BASE_URL` (public frontend URL, no `localhost`)
- `STORAGE_BACKEND=s3` with `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_REGION`
- `EMAIL_PROVIDER=resend` with `RESEND_API_KEY` and `EMAIL_FROM`
- `REGISTRATION_MODE=invite` and `REGISTRATION_INVITE_CODE` (at least 12 characters)
- `PYTHON_VERSION`

### Updating RBI bank rates
Run from `backend/` with the virtual environment active:

```powershell
# List all rates and verification status
python scripts/interest_rates.py list

# Add a new RBI Bank Rate (creates an audit row in interest_rate_changes)
python scripts/interest_rates.py add --date 2027-02-01 --bank-rate 6.00 --source "RBI press release 01 Feb 2027" --verified

# Mark a seeded rate as verified
python scripts/interest_rates.py verify --date 2026-12-04 --source "RBI press release 04 Dec 2026"

# Mark all unverified rows verified after checking RBI notifications
python scripts/interest_rates.py verify-all --confirm-checked-against-rbi

# Correct an existing rate (requires a note; existing claim snapshots stay frozen)
python scripts/interest_rates.py correct --date 2026-12-04 --bank-rate 6.25 --note "Corrected rate"
```

### 4. Run tests

From `backend/`:

```bash
pytest -n 4
```

To also run the `audit_log` immutability trigger test against a separate Neon test branch:

**Windows (PowerShell):**
```powershell
$env:TEST_DATABASE_URL="postgresql://user:password@ep-test-branch.aws.neon.tech/neondb?sslmode=require"
pytest
```

**macOS / Linux:**
```bash
TEST_DATABASE_URL="postgresql://user:password@ep-test-branch.aws.neon.tech/neondb?sslmode=require" pytest
```

## Run the frontend

The frontend lives in `frontend/` (React + TypeScript + Vite + Tailwind CSS) and always runs on port `5173` (`strictPort: true`), talking to the backend on port `8001`.

```bash
cd frontend
cp .env.example .env
npm install
npm run dev        # http://127.0.0.1:5173
```

Other frontend commands (from `frontend/`):
- `npm run gen:api` — regenerate `src/api/schema.d.ts` from `docs/openapi.json`
- `npm run lint` — ESLint
- `npm run typecheck` — TypeScript strict typecheck (`tsc --noEmit`)
- `npm run test` — Vitest + Testing Library + MSW
- `npm run build` — production bundle (`frontend/dist/`)

On Windows PowerShell you can start both backend (`8001`) and frontend (`5173`) in separate windows with `.\scripts\run-all.ps1`.

### End-to-end tests
Playwright E2E tests live in `e2e/` and run against a real FastAPI backend (`127.0.0.1:8001`) inside a throwaway `e2e_<timestamp>_<hex>` Postgres schema (never `public`) and the built Vite preview frontend (`127.0.0.1:5173`).

```powershell
cd e2e
npm install
npx playwright install chromium
npm run e2e         # cleans stale schemas (>3h), builds frontend, runs Playwright
npm run e2e:headed  # same in headed Chromium
```

On exit (including `SIGINT`/`SIGTERM`), `scripts/e2e_backend.py` drops the throwaway schema and removes `backend/.local_storage/e2e` and `e2e/.tick_secret`. Screenshots are saved in `e2e/screenshots/`.

### Screens built so far
- `/login` and `/register` — email/password authentication with validation and rate-limit feedback
- `/onboarding` — business creation (Udyam number/date, enterprise class, primary activity)
- `/dashboard` — receivables summary, ageing buckets, last 30 days verified/unverified collections, pending cheques, open disputes, promises, limitation warnings, buyer table, expected incoming
- `/buyers` and `/buyers/:buyerId` — paginated buyer list with debounced search, GSTIN validation, role-gated archiving, contact details, and reminder opt-back-in (`owner`/`accountant`)
- `/invoices`, `/invoices/new`, `/invoices/:id/edit`, `/invoices/import` — invoice list with filters & pagination, draft creation/edit (server computes total), CSV dry-run + atomic import
- `/invoices/:id` — tabbed invoice detail (Overview with `as_of` picker, Interest & Ledger, Acceptance events & one-time buyer links, Documents with SHA-256 & manifest, Disputes, Adjustments, Reminders, Promises, Acknowledgements, and owner-only Write-off)
- `/payments`, `/payments/new`, `/payments/:id` — payment list, idempotent recording (`Idempotency-Key`), cheque lifecycle actions, verification, reversal, allocations & FIFO auto-allocate, print-friendly receipt
- `/statements` — bank statement CSV preview/import, row matching without auto-select, payment creation, ignore/unignore, file purge, and owner-only unmatched narration redaction (`owner`/`accountant` only; `staff` sees No Access)
- `/reminders` and `/reminders/:id` — reminder drafts list, daily draft generation, unreviewed `hi`/`gu`/`mr` template banner, masked recipients, plain-text message editing, approve/regenerate/cancel, email queue polling, and manual WhatsApp send confirmation
- `/claims`, `/claims/new`, and `/claims/:id` — MSME ODR claim list, 4-step readiness wizard, ZIP pack generation polling, authenticated download, filed/event tracking, and close (`owner`/`accountant` only; `staff` sees No Access)
- `/notifications` — full notifications page with unread filter and mark-read actions
- `/settings` — Business profile (owner-editable), Members (owner add/remove), Bank accounts (4-digit last-4 only; `owner`/`accountant`), and Account language/logout
- `/accept/:token` — public, no-login buyer receipt confirmation / objection page (`noindex,nofollow`, `no-referrer`, `en`/`hi`/`gu`/`mr`)
- `/unsubscribe/:token` — public, no-login buyer reminder opt-out page (`noindex,nofollow`, `no-referrer`, `en`/`hi`/`gu`/`mr`)
- `*` — 404 Not Found and ErrorBoundary fallback

## Deploying

See [docs/DEPLOY.md](docs/DEPLOY.md) for the step-by-step free-tier Render + Neon + S3 deployment guide.

Production environment variable names (set in Render / GitHub Secrets, never committed):
- Backend (`msme-api`): `APP_ENV`, `PYTHON_VERSION`, `DATABASE_URL`, `JWT_SECRET`, `TICK_SECRET`, `CORS_ORIGINS`, `APP_BASE_URL`, `STORAGE_BACKEND`, `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_REGION`, `EMAIL_PROVIDER`, `RESEND_API_KEY`, `EMAIL_FROM`, `SCHEDULER_ENABLED`
- Frontend (`msme-web`): `VITE_API_BASE_URL`
- GitHub Actions (`daily-tick.yml`): `API_URL`, `TICK_SECRET`

**Mistaken statement matches:**
A mistaken statement match is fixed by reversing the payment from its payment detail page (`/payments/:id`), after releasing any active allocations.

**How the buyer acceptance and unsubscribe pages work:**
When a supplier creates a one-time acceptance link from an invoice's Acceptance tab, the full URL (`/accept/<token>`) is shown once with Copy and WhatsApp share actions and is never persisted in browser storage or React Query cache. The buyer opens `/accept/<token>` without logging in, sees only the supplier name, invoice number, invoice date, total amount, and buyer name, and can confirm receipt or raise a written objection. Similarly, `/unsubscribe/:token` allows a buyer to stop automated reminders from that supplier without logging in while preserving the supplier's legal rights.

**PWA and service worker caching:**
The frontend is configured as a progressive web app (`vite-plugin-pwa`, `registerType: "prompt"`). Built static assets (`js`, `css`, `html`, `ico`, `png`, `svg`, `webmanifest`) are precached, while all API routes (`/auth/`, `/businesses/`, `/public/`, `/me`, `/notifications`, `/reminders/`) and cross-origin requests strictly use `NetworkOnly` so authenticated or financial data is never cached by the service worker.
