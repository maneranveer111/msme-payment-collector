# E2E Progress

## Step 0 — State Check
- Parts A.1–A.4: Implemented (`tests/conftest.py` public-schema pollution guard, `docs/SECURITY_NOTES.md`, localized digest footer in `backend/app/domain/digest.py`, production-mode evidence captured).
- Part B: Implemented (`DB_SCHEMA` override in `backend/app/core/config.py`, `backend/app/db/session.py`, `backend/alembic/env.py`; `scripts/e2e_backend.py`, `scripts/e2e_cleanup.py`; `e2e/playwright.config.ts`, `e2e/helpers.ts`).
- Spec file: `e2e/tests/scenarios.spec.ts` (S1–S12 implemented).
- Ports 8001 & 5173: Free. Stale `e2e_*` schemas: 0 remaining.

## Scenario Status
- Passed: S1, S2, S3, S4 (from prior partial run before S5 fix; re-running in batches now)
- Pending: S1–S12
- Failed: none
- Fixme: none

## Next Batch
`cd e2e && npx playwright test --grep "S1:|S2:|S3:" --max-failures=1`
