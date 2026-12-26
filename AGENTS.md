# Project rules (read before every task)
- Money is Python Decimal and Postgres NUMERIC(14,2). Never float.
- Due dates, interest and payment allocation live only in backend/app/domain/ as pure functions (no DB, no AI, no network). They follow LEGAL_RULES.md. Every change needs a test first.
- Append-only tables: payments, adjustments, payment_allocations, interest_runs, audit_log. Code never UPDATEs or DELETEs them. Corrections are new rows.
- Multi-tenant: every tenant table has business_id and every query is scoped by it. Add a test that tries cross-tenant access.
- No background workers. Background work = a jobs table in Postgres + an in-process scheduler + a POST /internal/tick endpoint protected by a secret header. Jobs must be idempotent and safe to retry.
- GET /health must never touch the database.
- Files go to object storage, never the local disk. Email goes through an HTTP API, never SMTP.
- An LLM may only pre-fill form fields. It never triggers actions or makes calculations.
- Never commit secrets or real business data. Use made-up test data only.
- E2E and backend tests ALWAYS run against throwaway schemas (`e2e_*` / `test_*`), never against `public`; `DB_SCHEMA` is only permitted when `APP_ENV` is `e2e` or `test`.
- Keep dependencies minimal and explain each new one in the commit message.
- Prefer small, targeted changes over rewrites.
- Local backend dev server ALWAYS runs on port 8001. Port 8000 belongs to another unrelated service and must never be used or killed. Do not use 8011 or any other port locally. Render keeps using $PORT.

## Frontend rules
- The frontend lives in /frontend: React + TypeScript (strict) + Vite + Tailwind CSS + React Router + TanStack Query. Dev server port 5173 (strictPort). API base URL from VITE_API_BASE_URL (default http://127.0.0.1:8001).
- The frontend NEVER calculates dates, interest, balances, allocations or eligibility. It only displays numbers returned by the API. Money values are strings from the API: never convert them to JavaScript floats for arithmetic; use them only for display formatting (Indian digit grouping) and for plain string comparison where unavoidable. Money the user types stays a string until it is sent to the API.
- Never use dangerouslySetInnerHTML, eval or inline scripts. All user text is rendered as plain text.
- The access token lives only in memory (a module variable or React context), never in localStorage or sessionStorage. The refresh token is kept in localStorage under one key, because the free pilot has no cookie backend; mark that with a comment "VERIFY: move to httpOnly cookie if this ever holds real data". Never log tokens, passwords or full API error bodies to the console.
- All visible text goes through i18n (react-i18next): no hard-coded English strings in components. Display dates as DD/MM/YYYY; the API uses ISO dates; amounts show with the rupee sign and Indian grouping, for example ₹2,00,000.00.
- Mobile first: every page must work at 360px width; tap targets at least 44px; no horizontal scrolling of the page body (tables scroll inside their own container or become cards).
- Role awareness: hide or disable actions the user's role cannot perform (the backend remains the authority and the UI must show a clear message for 403/404/409/422).
- Accessibility: every input has a label, errors are announced (aria-live), focus is visible, colour is never the only signal.
- Do not add a dependency without explaining it in the commit message. Keep dependency count small.
