# Security & Dependency Audit Notes

Last audited: 2026-12-25

## Backend (`pip-audit`)

| Package | Version | Scope | Advisory Count & IDs | Status & Rationale |
|---|---|---|---|---|
| `pillow` | `13.0.0` | Runtime (required by `reportlab 4.5.1`) | 1 (`CVE-2026-137940`) | **Unfixed upstream** (`fix_versions: []`; `13.0.0` is the latest release compatible with `reportlab`). Codebase search confirms no code path decodes untrusted images with `PIL`/`Pillow`; uploaded evidence files are magic-byte checked and stored as raw bytes. |
| `pypdf` | `5.9.0` | Dev/test only (`requirements-dev.txt`) | 104 (`PYSEC-2026-1827..4160`, `CVE-2026-57204..150312`) | **Left at 5.9.0** (dev/test only; fixes require major-version upgrade to `6.x`/`7.x`; never shipped in production `requirements.txt`). |
| `pytest` | `8.4.2` | Dev/test only | 2 (`PYSEC-2026-1845`) | **Left at 8.4.2** (dev/test only; fix requires major upgrade to `9.0.3`). |
| `pip` | `25.1.1` | Build/packaging tool | 12 (`PYSEC-2026-1795`, `1796`, `196`, `2875`, `2876`, `3721`) | **Build tool only**, not imported by application runtime. |

## Frontend (`npm audit --omit=dev`)

| Package | Installed | Advisory | Severity | Status & Rationale |
|---|---|---|---|---|
| `zod` | `3.25.76` | `GHSA-mrhx-c7xc-m3w5` (`<4.6.6`, fix `4.6.7`, major bump) | High | **Left on 3.x** (no 3.x patch; requires major upgrade to v4). Used only for small, flat client-side form schemas; no untrusted/oversized collection parsing. |
| `i18next` | `25.10.10` | `GHSA-6jcc-5g8w-32mx` (`<26.3.4`, fix `27.2.17`, major bump) | Moderate | **Left on 25.x** (requires major upgrade to v27). Only static bundled locale JSON (`en.json`, `hi.json`, `gu.json`) is loaded; no untrusted objects are passed to `deepExtend`. |

## Known limits of the free pilot

- **Refresh token in browser storage:** The frontend keeps the refresh token in `localStorage` (because the split-origin free pilot does not use an `httpOnly` cookie backend). Access tokens remain in memory only.
- **In-memory rate limits & IP spoofing:** All rate limiters (`client_ip` reads `request.client.host` populated by uvicorn `--proxy-headers`, never raw `X-Forwarded-For`) live in bounded in-process memory (`<= 10,000` keys) and reset whenever the free-tier Render instance restarts or sleeps. IP-based limits are best-effort behind the reverse proxy; the per-email login limit (10 failures / 15 min, case-insensitive) and global login failure cap (300/min) are the real brute-force protection.
- **Registration timing & account existence:** `POST /auth/register` returns `409` for an already-registered email and validates the invite code first in invite mode, so timing or `409` responses can reveal whether an email is registered when an attacker has the invite code (or in open mode). This is accepted for the pilot to give clear UX feedback.
- **`GET /health/db` gated in production:** In `APP_ENV=production`, `/health/db` requires `X-Tick-Secret` (otherwise returns `404`) so external callers cannot wake Neon or probe DB readiness.
- **Console email disabled in production:** When `APP_ENV=production` and `EMAIL_PROVIDER=console`, approving email reminders returns `409`, reminder generation falls back to WhatsApp (or creates a missing-contact notification), and daily digest emails are skipped until `EMAIL_PROVIDER=resend` is configured with a verified domain.
- **Rates unverified until checked:** Seeded `interest_rates` rows start with `verified=false` and must be checked against RBI press releases and verified via `scripts/interest_rates.py`.
