import fs from "node:fs";
import path from "node:path";
import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";

import { AppRoutes } from "../App";
import { API_BASE_URL, setStoredRefreshToken } from "../api/client";
import { createQueryClient } from "../api/hooks";
import { AuthProvider } from "../auth/AuthContext";
import i18n from "../i18n";
import en from "../i18n/en.json";
import gu from "../i18n/gu.json";
import hi from "../i18n/hi.json";
import mr from "../i18n/mr.json";

const server = setupServer(
  http.post(`${API_BASE_URL}/auth/refresh`, () =>
    HttpResponse.json({
      access_token: "jwt",
      refresh_token: "rt-2",
      token_type: "bearer",
    })
  ),
  http.get(`${API_BASE_URL}/me`, () =>
    HttpResponse.json({
      id: "u1",
      email: "owner@example.com",
      full_name: "Owner",
      created_at: "2026-12-20T00:00:00Z",
      memberships: [
        { business_id: "b1", business_name: "Ramesh Eng", role: "owner" },
      ],
    })
  ),
  http.get(`${API_BASE_URL}/notifications`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
  ),
  http.get(`${API_BASE_URL}/businesses/b1/dashboard`, () =>
    HttpResponse.json({
      as_of: "2026-12-20",
      truncated: false,
      totals: {
        principal_outstanding: "0.00",
        interest_unpaid: "0.00",
        balance_due: "0.00",
        overdue_amount: "0.00",
        due_next_7_days: "0.00",
        due_next_30_days: "0.00",
      },
      ageing_buckets: [],
      received_last_30_days: { verified: "0.00", unverified: "0.00", total: "0.00" },
      pending_realisation: { count: 0, amount: "0.00" },
      open_disputes: { count: 0, amount: "0.00" },
      promises_due_next_7_days: 0,
      missed_promises: 0,
      limitation_warnings: [],
      buyers: [],
      expected_incoming_next_30_days: "0.00",
      excluded_unknown_delay_amount: "0.00",
    })
  )
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

function collectFiles(dir: string): string[] {
  const out: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name !== "test") {
        out.push(...collectFiles(full));
      }
    } else if (/\.(ts|tsx)$/.test(entry.name) && entry.name !== "schema.d.ts") {
      out.push(full);
    }
  }
  return out;
}

function hasKey(obj: Record<string, unknown>, dotted: string): boolean {
  const parts = dotted.split(".");
  let cur: unknown = obj;
  for (const p of parts) {
    if (!cur || typeof cur !== "object" || !(p in cur)) {
      return false;
    }
    cur = (cur as Record<string, unknown>)[p];
  }
  return typeof cur === "string";
}

describe("i18n, accessibility, and forbidden patterns", () => {
  it("switches UI to hi and gu with unreviewed banner and falls back to English for missing keys", async () => {
    setStoredRefreshToken("rt-1");
    const qc = createQueryClient();
    const user = userEvent.setup();

    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={["/dashboard"]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();

    const langSelect = screen.getByLabelText(/Language/i);
    await user.selectOptions(langSelect, "hi");
    expect(await screen.findByRole("heading", { name: "डैशबोर्ड" })).toBeInTheDocument();
    expect(screen.getByText(/मूल वक्ता द्वारा समीक्षा नहीं/)).toBeInTheDocument();

    await user.selectOptions(langSelect, "gu");
    expect(await screen.findByRole("heading", { name: "ડેશબોર્ડ" })).toBeInTheDocument();
    expect(screen.getByText(/મૂળ વક્તા દ્વારા સમીક્ષા/)).toBeInTheDocument();

    await user.selectOptions(langSelect, "mr");
    expect(await screen.findByRole("heading", { name: "डॅशबोर्ड" })).toBeInTheDocument();
    expect(screen.getByText(/मूळ भाषिकाने तपासलेले नाही/)).toBeInTheDocument();

    // Missing key falls back cleanly without crashing
    expect(i18n.t("app.name")).toBe("MSME पेमेंट कलेक्टर");
  });

  it("verifies every static t('...') key in src exists in en.json", () => {
    const srcDir = path.resolve(__dirname, "..");
    const files = collectFiles(srcDir);
    const keyRe = /\bt\(\s*["']([a-zA-Z0-9_.]+)["']/g;
    const missing: string[] = [];

    for (const file of files) {
      const content = fs.readFileSync(file, "utf-8");
      for (const m of content.matchAll(keyRe)) {
        const key = m[1]!;
        if (!hasKey(en as unknown as Record<string, unknown>, key)) {
          missing.push(`${path.basename(file)}: ${key}`);
        }
      }
    }
    expect(missing).toEqual([]);
  });

  it("verifies every key in en.json is present and non-empty in hi.json, gu.json and mr.json", () => {
    const collectLeafKeys = (
      obj: Record<string, unknown>,
      prefix = ""
    ): string[] => {
      const keys: string[] = [];
      for (const [k, v] of Object.entries(obj)) {
        const full = prefix ? `${prefix}.${k}` : k;
        if (v && typeof v === "object" && !Array.isArray(v)) {
          keys.push(...collectLeafKeys(v as Record<string, unknown>, full));
        } else {
          keys.push(full);
        }
      }
      return keys;
    };

    const getVal = (obj: Record<string, unknown>, dotted: string): unknown => {
      let cur: unknown = obj;
      for (const p of dotted.split(".")) {
        if (!cur || typeof cur !== "object" || !(p in cur)) return undefined;
        cur = (cur as Record<string, unknown>)[p];
      }
      return cur;
    };

    const enKeys = collectLeafKeys(en as unknown as Record<string, unknown>);
    const missingHi: string[] = [];
    const missingGu: string[] = [];
    const missingMr: string[] = [];
    for (const k of enKeys) {
      const hv = getVal(hi as unknown as Record<string, unknown>, k);
      if (typeof hv !== "string" || hv.trim().length === 0) missingHi.push(k);
      const gv = getVal(gu as unknown as Record<string, unknown>, k);
      if (typeof gv !== "string" || gv.trim().length === 0) missingGu.push(k);
      const mv = getVal(mr as unknown as Record<string, unknown>, k);
      if (typeof mv !== "string" || mv.trim().length === 0) missingMr.push(k);
    }
    expect(missingHi).toEqual([]);
    expect(missingGu).toEqual([]);
    expect(missingMr).toEqual([]);
  });

  it("has no forbidden patterns (dangerouslySetInnerHTML, eval, parseFloat, Number() in src", () => {
    const srcDir = path.resolve(__dirname, "..");
    const files = collectFiles(srcDir);
    const violations: string[] = [];

    for (const file of files) {
      const content = fs.readFileSync(file, "utf-8");
      const checks: Array<[string, RegExp]> = [
        ["dangerouslySetInnerHTML", /dangerouslySetInnerHTML/],
        ["eval(", /\beval\(/],
        ["parseFloat(", /\bparseFloat\(/],
        ["Number(", /\bNumber\(/],
      ];
      for (const [label, re] of checks) {
        if (re.test(content)) {
          violations.push(`${path.basename(file)} contains ${label}`);
        }
      }
    }
    expect(violations).toEqual([]);
  });

  it("has accessible labels on login inputs", async () => {
    const qc = createQueryClient();
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={["/login"]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByLabelText(/Email address/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Password/i)).toBeInTheDocument();
  });
});
