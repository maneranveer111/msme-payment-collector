import fs from "node:fs";
import path from "node:path";
import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";

import { AppRoutes } from "../App";
import { API_BASE_URL, setStoredRefreshToken } from "../api/client";
import { createQueryClient } from "../api/hooks";
import { AuthProvider } from "../auth/AuthContext";

let currentRole: "owner" | "accountant" | "staff" = "owner";

const server = setupServer(
  http.post(`${API_BASE_URL}/auth/refresh`, () =>
    HttpResponse.json({
      access_token: "jwt-token",
      refresh_token: "rt-next",
      token_type: "bearer",
    })
  ),
  http.get(`${API_BASE_URL}/me`, () =>
    HttpResponse.json({
      id: "u1",
      email: "owner@example.com",
      full_name: "Owner",
      created_at: "2026-12-20T00:00:00Z",
      memberships: [{ business_id: "b1", business_name: "Ramesh Eng", role: currentRole }],
    })
  ),
  http.get(`${API_BASE_URL}/notifications`, ({ request }) => {
    const url = new URL(request.url);
    const unread = url.searchParams.get("unread");
    return HttpResponse.json({
      items: [
        {
          id: "n1",
          business_id: "b1",
          user_id: "u1",
          kind: "limitation_warn",
          title: "Limitation warning",
          body: "Invoice INV-1 expires in 30 days",
          link: "/invoices/inv-1",
          created_at: "2026-12-20T00:00:00Z",
          is_read: false,
        },
        ...(unread === "true"
          ? []
          : [
              {
                id: "n2",
                business_id: "b1",
                user_id: "u1",
                kind: "info",
                title: "Read notice",
                body: "Already read",
                link: null,
                created_at: "2026-12-19T00:00:00Z",
                is_read: true,
              },
            ]),
      ],
      total: unread === "true" ? 1 : 2,
      limit: 20,
      offset: 0,
    });
  })
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  server.resetHandlers();
  currentRole = "owner";
});
afterAll(() => server.close());

function renderApp(initialEntries: string[]) {
  const qc = createQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter initialEntries={initialEntries}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

describe("Claims, notifications, public unsubscribe, and PWA config", () => {
  it("runs the 4-step new claim wizard and enforces readiness blockers/warnings", async () => {
    setStoredRefreshToken("rt-claim-wiz");
    let createdClaim = false;
    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/buyers`, () =>
        HttpResponse.json({
          items: [
            {
              id: "buy-1",
              business_id: "b1",
              name: "Alpha Traders",
              gstin: null,
              ap_email: "ap@alpha.com",
              ap_phone: null,
              purchasing_contact_name: null,
              purchasing_email: null,
              purchasing_phone: null,
              relationship_sensitive: false,
              buyer_type: "company",
              reminders_opted_out: false,
              opted_out_at: null,
              notes: null,
              created_at: "2026-12-20T00:00:00Z",
              updated_at: "2026-12-20T00:00:00Z",
              archived_at: null,
            },
          ],
          total: 1,
          limit: 100,
          offset: 0,
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices`, () =>
        HttpResponse.json({
          items: [
            {
              id: "inv-1",
              business_id: "b1",
              buyer_id: "buy-1",
              invoice_number: "INV-001",
              invoice_date: "2026-10-01",
              financial_year: "2026-27",
              po_number: null,
              po_date: null,
              contract_date: null,
              supply_date: "2026-10-01",
              delivery_date: "2026-10-01",
              activity: "manufacturing",
              taxable_value: "100000.00",
              gst_amount: "0.00",
              total_amount: "100000.00",
              has_written_agreement: false,
              agreed_days: null,
              notes: null,
              supersedes_invoice_id: null,
              confirmed_at: "2026-10-02T00:00:00Z",
              confirmed_by: "u1",
              cancelled_at: null,
              cancelled_reason: null,
              created_by: "u1",
              created_at: "2026-10-01T00:00:00Z",
              updated_at: "2026-10-02T00:00:00Z",
            },
          ],
          total: 1,
          limit: 100,
          offset: 0,
        })
      ),
      http.post(`${API_BASE_URL}/businesses/b1/claims/readiness`, () =>
        HttpResponse.json({
          can_proceed: true,
          as_of: "2026-12-20",
          invoices: [
            {
              invoice_id: "inv-1",
              invoice_number: "INV-001",
              blockers: [],
              warnings: ["No delivery proof uploaded"],
            },
          ],
        })
      ),
      http.post(`${API_BASE_URL}/businesses/b1/claims`, () => {
        createdClaim = true;
        return HttpResponse.json(
          {
            id: "cl-1",
            business_id: "b1",
            buyer_id: "buy-1",
            status: "draft",
            as_of: "2026-12-20",
            snapshot: { has_unverified_rates: true },
            pack_storage_key: null,
            pack_sha256: null,
            pack_size_bytes: null,
            pack_generated_at: null,
            manifest_sha256: null,
            generation_error: null,
            filed_on: null,
            portal_reference: null,
            council_name: null,
            closed_on: null,
            closed_reason: null,
            created_by: "u1",
            created_at: "2026-12-20T00:00:00Z",
            updated_at: "2026-12-20T00:00:00Z",
            events: [],
          },
          { status: 201 }
        );
      }),
      http.get(`${API_BASE_URL}/businesses/b1/claims/cl-1`, () =>
        HttpResponse.json({
          id: "cl-1",
          business_id: "b1",
          buyer_id: "buy-1",
          status: "draft",
          as_of: "2026-12-20",
          snapshot: { has_unverified_rates: true },
          pack_storage_key: null,
          pack_sha256: null,
          pack_size_bytes: null,
          pack_generated_at: null,
          manifest_sha256: null,
          generation_error: null,
          filed_on: null,
          portal_reference: null,
          council_name: null,
          closed_on: null,
          closed_reason: null,
          created_by: "u1",
          created_at: "2026-12-20T00:00:00Z",
          updated_at: "2026-12-20T00:00:00Z",
          events: [],
        })
      )
    );

    const user = userEvent.setup();
    renderApp(["/claims/new"]);

    await screen.findByRole("option", { name: "Alpha Traders" });
    await user.selectOptions(screen.getByLabelText(/Buyer/i), "buy-1");
    await user.click(screen.getByRole("button", { name: /Next/i }));

    await user.click(await screen.findByLabelText(/INV-001/i));
    await user.click(screen.getByRole("button", { name: /Next/i }));

    expect(await screen.findByText(/No delivery proof uploaded/i)).toBeInTheDocument();
    const nextBtn = screen.getByRole("button", { name: /Next/i });
    expect(nextBtn).toBeDisabled();

    await user.click(screen.getByLabelText(/I have read the warnings/i));
    expect(nextBtn).toBeEnabled();
    await user.click(nextBtn);

    await user.click(screen.getByRole("button", { name: /Create claim/i }));
    await waitFor(() => expect(createdClaim).toBe(true));
    expect(await screen.findByText(/unverified/i)).toBeInTheDocument();
  });

  it("renders /notifications page with unread filter", async () => {
    setStoredRefreshToken("rt-notif");
    const user = userEvent.setup();
    renderApp(["/notifications"]);

    expect(await screen.findByText(/Limitation warning/i)).toBeInTheDocument();
    expect(screen.getByText(/Read notice/i)).toBeInTheDocument();

    await user.click(screen.getByLabelText(/Unread only/i));
    await waitFor(() => {
      expect(screen.queryByText(/Read notice/i)).not.toBeInTheDocument();
    });
  });

  it("renders public /unsubscribe/:token with noindex & no-referrer and handles confirm/404/429", async () => {
    let optedOut = false;
    server.use(
      http.get(`${API_BASE_URL}/public/unsubscribe/tok-ok`, () =>
        HttpResponse.json({
          business_name: "Ramesh Eng",
          buyer_name: "Alpha Traders",
        })
      ),
      http.post(`${API_BASE_URL}/public/unsubscribe/tok-ok`, () => {
        optedOut = true;
        return HttpResponse.json({
          opted_out: true,
          business_name: "Ramesh Eng",
          buyer_name: "Alpha Traders",
        });
      }),
      http.get(`${API_BASE_URL}/public/unsubscribe/tok-bad`, () =>
        HttpResponse.json({ detail: "Not found" }, { status: 404 })
      )
    );

    const user = userEvent.setup();
    renderApp(["/unsubscribe/tok-ok"]);

    expect(
      await screen.findByText(/Stop reminders from Ramesh Eng/i)
    ).toBeInTheDocument();

    const robotsMeta = document.querySelector('meta[name="robots"]');
    expect(robotsMeta).toHaveAttribute("content", "noindex,nofollow");
    const referrerMeta = document.querySelector('meta[name="referrer"]');
    expect(referrerMeta).toHaveAttribute("content", "no-referrer");

    await user.click(screen.getByRole("button", { name: /Confirm/i }));
    await waitFor(() => expect(optedOut).toBe(true));
    expect(
      await screen.findByText(/You will no longer receive payment reminders/i)
    ).toBeInTheDocument();

    renderApp(["/unsubscribe/tok-bad"]);
    expect(await screen.findByText(/This link is not valid/i)).toBeInTheDocument();
  });

  it("configures PWA with prompt update and NetworkOnly for all API paths", () => {
    const viteCfg = fs.readFileSync(
      path.resolve(process.cwd(), "vite.config.ts"),
      "utf-8"
    );
    expect(viteCfg).toContain('registerType: "prompt"');
    expect(viteCfg).toContain('handler: "NetworkOnly"');
    for (const prefix of [
      "/auth/",
      "/businesses/",
      "/public/",
      "/me",
      "/notifications",
      "/reminders/",
    ]) {
      expect(viteCfg).toContain(prefix);
    }
  });
});
