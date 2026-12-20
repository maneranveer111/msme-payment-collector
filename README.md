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

**Statement reconciliation notes:**
- To undo a mistaken statement match, record a `reversed` payment event via `POST /businesses/{business_id}/payments/{payment_id}/events` (after releasing any active allocations).
- To remove unrelated personal transactions from an uploaded statement, the owner can call `POST /businesses/{business_id}/statements/{upload_id}/redact-unmatched` (replaces unmatched narrations with `[removed]`).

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
