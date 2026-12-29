"""Production smoke check script (Python standard library only)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request


def _fetch(
    url: str, timeout: float = 20.0, headers: dict[str, str] | None = None
) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, method="GET", headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, headers, resp.read()
    except urllib.error.HTTPError as exc:
        headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        return exc.code, headers, exc.read()


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test deployed API and Web URLs.")
    parser.add_argument("--api", required=True, help="Backend base URL, e.g. https://msme-api.onrender.com")
    parser.add_argument("--web", required=True, help="Frontend base URL, e.g. https://msme-web.onrender.com")
    parser.add_argument(
        "--tick-secret",
        default=os.environ.get("SMOKE_TICK_SECRET", ""),
        help="Optional X-Tick-Secret for GET /health/db in production (or set SMOKE_TICK_SECRET).",
    )
    args = parser.parse_args()

    api = args.api.rstrip("/")
    web = args.web.rstrip("/")

    failures = 0

    def report(ok: bool, name: str, detail: str = "") -> None:
        nonlocal failures
        status = "PASS" if ok else "FAIL"
        suffix = f" ({detail})" if detail else ""
        print(f"[{status}] {name}{suffix}")
        if not ok:
            failures += 1

    # 1. Retry GET /health up to 120s for cold starts
    deadline = time.monotonic() + 120.0
    health_ok = False
    health_headers: dict[str, str] = {}
    health_detail = ""
    while time.monotonic() < deadline:
        try:
            code, hdrs, body = _fetch(f"{api}/health", timeout=20.0)
            if code == 200:
                data = json.loads(body.decode("utf-8"))
                if data.get("status") == "ok":
                    health_ok = True
                    health_headers = hdrs
                    break
                health_detail = f"unexpected JSON: {data}"
            else:
                health_detail = f"HTTP {code}"
        except Exception as exc:
            health_detail = str(exc)
        time.sleep(5)

    report(health_ok, "GET /health returns 200 status=ok", health_detail)

    # 2. Security headers on /health
    expected_headers = {
        "x-content-type-options": "nosniff",
        "referrer-policy": "no-referrer",
        "x-frame-options": "DENY",
    }
    missing = [
        f"{k}={v}"
        for k, v in expected_headers.items()
        if health_headers.get(k, "").lower() != v.lower()
    ]
    if "strict-transport-security" not in health_headers:
        missing.append("strict-transport-security")
    report(len(missing) == 0, "/health security headers present", ", ".join(missing))

    # 3. GET /health/db (wakes DB; requires X-Tick-Secret in production)
    tick_secret = (args.tick_secret or "").strip()
    if not tick_secret:
        print("[SKIPPED] GET /health/db (provide --tick-secret or SMOKE_TICK_SECRET to check DB readiness)")
    else:
        print("WARNING: calling GET /health/db (this wakes the Neon database compute).")
        try:
            code, _, _ = _fetch(
                f"{api}/health/db",
                timeout=30.0,
                headers={"X-Tick-Secret": tick_secret},
            )
            report(code == 200, "GET /health/db returns 200", f"HTTP {code}")
        except Exception as exc:
            report(False, "GET /health/db returns 200", str(exc))

    # 4. Disabled docs endpoints in production
    for path in ("/docs", "/redoc", "/openapi.json"):
        try:
            code, _, _ = _fetch(f"{api}{path}", timeout=15.0)
            report(code == 404, f"GET {path} returns 404", f"HTTP {code}")
        except Exception as exc:
            report(False, f"GET {path} returns 404", str(exc))

    # 5. Unauthenticated GET /me returns 401 + Cache-Control: no-store
    try:
        code, hdrs, _ = _fetch(f"{api}/me", timeout=15.0)
        cc = hdrs.get("cache-control", "")
        report(
            code == 401 and "no-store" in cc.lower(),
            "GET /me unauthenticated returns 401 with Cache-Control: no-store",
            f"HTTP {code}, Cache-Control={cc!r}",
        )
    except Exception as exc:
        report(False, "GET /me unauthenticated returns 401 with Cache-Control: no-store", str(exc))

    # 6. Web root returns 200 HTML
    try:
        code, hdrs, body = _fetch(f"{web}/", timeout=20.0)
        ct = hdrs.get("content-type", "")
        ok = code == 200 and ("text/html" in ct.lower() or b"<html" in body.lower())
        report(ok, "Web root / returns 200 HTML", f"HTTP {code}, content-type={ct!r}")
    except Exception as exc:
        report(False, "Web root / returns 200 HTML", str(exc))

    # 7. SPA rewrite on /accept/not-a-real-token returns 200 HTML
    try:
        code, hdrs, body = _fetch(f"{web}/accept/not-a-real-token", timeout=20.0)
        ct = hdrs.get("content-type", "")
        ok = code == 200 and ("text/html" in ct.lower() or b"<html" in body.lower())
        report(
            ok,
            "Web /accept/not-a-real-token returns 200 HTML",
            f"HTTP {code}, content-type={ct!r}",
        )
    except Exception as exc:
        report(False, "Web /accept/not-a-real-token returns 200 HTML", str(exc))

    # 8. Web manifest
    try:
        code, _, body = _fetch(f"{web}/manifest.webmanifest", timeout=20.0)
        data = json.loads(body.decode("utf-8"))
        ok = code == 200 and data.get("name") == "MSME Payment Collector"
        report(
            ok,
            'Web /manifest.webmanifest has name "MSME Payment Collector"',
            f"HTTP {code}, name={data.get('name')!r}",
        )
    except Exception as exc:
        report(False, 'Web /manifest.webmanifest has name "MSME Payment Collector"', str(exc))

    return 1 if failures > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
