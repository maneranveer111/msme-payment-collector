# Deploying the MSME Payment Collector (Free Pilot)

This guide walks through deploying `msme-api` (FastAPI) and `msme-web` (React/Vite static site) on Render with Neon Postgres and S3-compatible object storage.

## Step-by-step deployment

### 1. Push the repository to a private GitHub repository
1. Create a **private** repository on GitHub.
2. Confirm `backend/.env`, `frontend/.env`, and `e2e/.tick_secret` are NOT tracked (`git status` should not list them).
3. Push your `main` branch to the private GitHub repository.

### 2. Create a NEW Neon project for production
1. Sign in to Neon and create a **new** project (do not reuse your development/test project).
2. Copy the pooled Postgres connection string (`postgresql://...` with `?sslmode=require`).
3. Note: Neon's free plan has a monthly compute-hours limit and suspends idle computes after about 5 minutes of inactivity (**VERIFY current free-plan limits on Neon's pricing page**).

### 3. Run database migrations from your PC against production
Run migrations manually from your machine with `DATABASE_URL` set **only for that PowerShell session** (never write the production URL into any file or prompt):

```powershell
$env:DATABASE_URL="postgresql://USER:PASSWORD@HOST/DB?sslmode=require"
cd backend
.\.venv\Scripts\Activate.ps1
alembic upgrade head
```

### 4. Verify the seeded RBI interest rates
The migrations seed six `interest_rates` rows marked `verified = false`. Check each date and rate against official RBI press releases, then run (with the same `DATABASE_URL` session):

```powershell
python scripts/interest_rates.py list
python scripts/interest_rates.py verify-all --confirm-checked-against-rbi
```

To add a future RBI Bank Rate change:

```powershell
python scripts/interest_rates.py add --date YYYY-MM-DD --bank-rate 6.00 --source "RBI press release dd Mon yyyy" --verified
```

### 5. Create an S3-compatible storage bucket
Create a private bucket on **Cloudflare R2** or **Backblaze B2** (**VERIFY whether the provider currently requires a payment method on file for free tier**), and create an API key/token with read/write/delete access to that bucket. Record these five values:
- `S3_ENDPOINT_URL` (e.g. `https://<accountid>.r2.cloudflarestorage.com`)
- `S3_BUCKET`
- `S3_ACCESS_KEY_ID`
- `S3_SECRET_ACCESS_KEY`
- `S3_REGION` (e.g. `auto` for R2)

### 6. Create the services on Render from the Blueprint
1. In the Render dashboard, click **New > Blueprint** and connect your private GitHub repository.
2. Render reads `render.yaml` and creates `msme-api` and `msme-web`.
3. Fill in the `sync: false` environment variables on `msme-api`:
   - `DATABASE_URL` (production Neon URL)
   - `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_REGION`
   - Leave `RESEND_API_KEY` and `EMAIL_FROM` blank for now if `EMAIL_PROVIDER=console` (or fill them if switching `EMAIL_PROVIDER=resend`).
   - Use temporary placeholder URLs for `CORS_ORIGINS` and `APP_BASE_URL` if Render asks during initial creation.

### 7. Wire the real backend and frontend URLs
1. After the first deploy finishes, copy the real `https://...onrender.com` URLs for `msme-api` and `msme-web`.
2. On `msme-api` (Render Dashboard > Environment):
   - Set `CORS_ORIGINS` to the exact frontend URL, **no trailing slash** (e.g. `https://msme-web.onrender.com`).
   - Set `APP_BASE_URL` to the exact frontend URL (e.g. `https://msme-web.onrender.com`).
   - Set `REGISTRATION_INVITE_CODE` to a random invite secret (at least 12 characters) while `REGISTRATION_MODE=invite` (default in `render.yaml`).
3. On `msme-web` (Render Dashboard > Environment):
   - Set `VITE_API_BASE_URL` to the exact backend URL (e.g. `https://msme-api.onrender.com`).
4. Trigger a **Manual Deploy** on `msme-web` so Vite bakes `VITE_API_BASE_URL` into the static bundle.

### 8. Set up the keep-awake monitor
1. Create a free uptime monitor (e.g. UptimeRobot) calling `GET https://<your-api>/health` every **10 minutes**.
2. **Important:** Call **only `/health`** (which never touches the database). **Never** call `/internal/tick` or `/health/db` on a 10-minute schedule, or Neon will stay awake and exhaust free compute hours.

### 9. Set up the daily job via GitHub Actions
The workflow [.github/workflows/daily-tick.yml](../.github/workflows/daily-tick.yml) runs daily at `03:30 UTC` (`09:00 IST`) and calls `POST /internal/tick`.
1. In GitHub: open your private repository **Settings > Secrets and variables > Actions**.
2. Add two repository secrets:
   - `API_URL`: your `msme-api` URL (no trailing slash, e.g. `https://msme-api.onrender.com`)
   - `TICK_SECRET`: copy the generated `TICK_SECRET` value from `msme-api` in the Render dashboard.
3. Run the workflow once manually via **Actions > Daily Tick > Run workflow** to confirm it returns HTTP 200.

### 10. Run the production smoke test
From your PC (outside the sandbox/with internet access):

```powershell
python scripts/smoke_prod.py --api https://<your-api>.onrender.com --web https://<your-web>.onrender.com
```
To also verify `GET /health/db` in production (which requires `X-Tick-Secret` and wakes Neon), pass `--tick-secret <TICK_SECRET>` or set `SMOKE_TICK_SECRET`. Without it, `/health/db` is reported as `SKIPPED`.

### 11. First-use checklist
1. Open `https://<your-web>.onrender.com/register` and create the owner account (enter `REGISTRATION_INVITE_CODE` when invite mode is active).
2. Complete business onboarding (Udyam number, Udyam date, enterprise class, primary activity).
3. Create a test buyer and a draft invoice, confirm it, and generate a **buyer acceptance link**; open that link in an incognito window to confirm it loads and submits.
4. Upload a test PDF/image document on the invoice and verify download works.

---

## What the free pilot cannot do
- **Cold starts:** Render free web services and Neon free computes sleep when idle; the first request after sleep can take **about a minute**.
- **Email reminders disabled by default:** With `EMAIL_PROVIDER=console`, email reminders cannot be approved in production (API returns `409`) and the daily digest is skipped. Email reminders stay disabled until `EMAIL_PROVIDER` is switched to `resend` with a sending domain you own and have verified with Resend.
- **WhatsApp reminders work:** WhatsApp reminder drafts and manual send confirmation work without an email provider.
- **Pilot-only durability:** Free hosts are a pilot, **not** the only copy of real businesses' records. Free database backups are limited, so export data and claim packs before relying on it.

## Updating the app
1. If the update includes new Alembic migrations, run `alembic upgrade head` against production **before** or immediately with the deploy (using the PowerShell session pattern from Step 3).
2. Push your changes to `main`; Render auto-deploys `msme-api` and `msme-web`.

- **Rolling back:**
  - In the Render dashboard, use **Rollback** to redeploy the previous working build of `msme-api` or `msme-web`.
  - Note: database migrations are forward-only in production unless you explicitly test a `downgrade`; keep schema migrations backward-compatible where possible.
- **Forgot password (operator reset):** There is no self-service email password reset in the pilot. If a user forgets their password, run `python scripts/reset_password.py --email user@example.com` from a shell with `DATABASE_URL` set (it prompts twice with `getpass`, updates the Argon2 hash, and revokes all refresh tokens).

## Where secrets live
- **Render Dashboard (Environment)** holds `DATABASE_URL`, `JWT_SECRET`, `TICK_SECRET`, `S3_*`, and `RESEND_API_KEY`.
- **GitHub Repository Secrets** holds `API_URL` and `TICK_SECRET`.
- Never commit secrets or `.env` files to git.

## Later hardening
- Add a `Content-Security-Policy` header on `msme-web` once external origins are finalized.
- Move the frontend refresh token from `localStorage` to an `httpOnly`, `Secure`, `SameSite` cookie when moving beyond the split-origin free pilot.
- Address the major-version dependency upgrades documented in [docs/SECURITY_NOTES.md](SECURITY_NOTES.md).
