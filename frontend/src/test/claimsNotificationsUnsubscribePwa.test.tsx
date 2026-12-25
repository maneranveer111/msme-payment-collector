import fs from "node:fs";
import path from "node:path";
import { QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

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
  vi.useRealTimers();
  Object.defineProperty(document, "visibilityState", {
    configurable: true,
    value: "visible",
  });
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
    expect(screen.getByText(/MSME ODR portal \(odr\.msme\.gov\.in\)/i)).toBeInTheDocument();
  });

  it("blocks wizard on readiness blocker and checks claim detail polling, download auth, and owner-only filed/close", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    setStoredRefreshToken("rt-claim-detail");
    let claimFetchCount = 0;
    let downloadAuthHeader: string | null = null;
    let claimStatus = "generating";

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
          can_proceed: false,
          as_of: "2026-12-20",
          invoices: [
            {
              invoice_id: "inv-1",
              invoice_number: "INV-001",
              blockers: ["Invoice is not overdue"],
              warnings: [],
            },
          ],
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/claims/cl-2`, () => {
        claimFetchCount += 1;
        return HttpResponse.json({
          id: "cl-2",
          business_id: "b1",
          buyer_id: "buy-1",
          status: claimStatus,
          as_of: "2026-12-20",
          snapshot: {},
          pack_storage_key: claimStatus === "ready" ? "claims/cl-2.zip" : null,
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
        });
      }),
      http.get(`${API_BASE_URL}/businesses/b1/claims/cl-2/download`, ({ request }) => {
        downloadAuthHeader = request.headers.get("Authorization");
        return new HttpResponse(new Blob(["zip"]), { status: 200 });
      })
    );

    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const { unmount } = renderApp(["/claims/new"]);
    await screen.findByRole("option", { name: "Alpha Traders" });
    await user.selectOptions(screen.getByLabelText(/Buyer/i), "buy-1");
    await user.click(screen.getByRole("button", { name: /Next/i }));
    await user.click(await screen.findByLabelText(/INV-001/i));
    await user.click(screen.getByRole("button", { name: /Next/i }));
    expect(await screen.findByText(/Invoice is not overdue/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Next/i })).toBeDisabled();
    unmount();

    // Claim detail polling stops when hidden and after 3 minutes
    const d1 = renderApp(["/claims/cl-2"]);
    expect(await screen.findByText(/Building the pack/i)).toBeInTheDocument();
    const initialFetches = claimFetchCount;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(6000);
    });
    expect(claimFetchCount).toBeGreaterThan(initialFetches);

    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "hidden",
    });
    document.dispatchEvent(new Event("visibilitychange"));
    const hiddenCount = claimFetchCount;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(12000);
    });
    expect(claimFetchCount).toBe(hiddenCount);

    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "visible",
    });
    document.dispatchEvent(new Event("visibilitychange"));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(185_000);
    });
    const at3Min = claimFetchCount;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(12_000);
    });
    expect(claimFetchCount).toBe(at3Min);
    d1.unmount();

    // Download sends Authorization header; accountant cannot Mark as filed or Close claim
    claimStatus = "ready";
    currentRole = "accountant";
    const origCreateObjectUrl = URL.createObjectURL;
    const origRevokeObjectUrl = URL.revokeObjectURL;
    URL.createObjectURL = vi.fn(() => "blob:mock");
    URL.revokeObjectURL = vi.fn();
    renderApp(["/claims/cl-2"]);
    await user.click(await screen.findByRole("button", { name: /Download pack/i }));
    await waitFor(() => expect(downloadAuthHeader).toBe("Bearer jwt-token"));
    expect(screen.queryByRole("button", { name: /Mark as filed/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Close claim/i })).not.toBeInTheDocument();
    URL.createObjectURL = origCreateObjectUrl;
    URL.revokeObjectURL = origRevokeObjectUrl;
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

    server.use(
      http.get(`${API_BASE_URL}/public/unsubscribe/tok-429`, () =>
        HttpResponse.json({ detail: "Rate limit" }, { status: 429 })
      )
    );
    renderApp(["/unsubscribe/tok-429"]);
    expect(await screen.findByText(/Too many requests, try again later/i)).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: /Mobile navigation/i })).not.toBeInTheDocument();
  });

  it("shows offline banner on offline event and Install app button after beforeinstallprompt", async () => {
    setStoredRefreshToken("rt-pwa-ui");
    renderApp(["/notifications"]);
    expect(await screen.findByText(/Limitation warning/i)).toBeInTheDocument();

    act(() => {
      window.dispatchEvent(new Event("offline"));
    });
    expect(await screen.findByText(/You are offline/i)).toBeInTheDocument();

    expect(screen.queryByRole("button", { name: /Install app/i })).not.toBeInTheDocument();
    act(() => {
      const evt = new Event("beforeinstallprompt") as Event & {
        prompt: () => Promise<void>;
        userChoice: Promise<{ outcome: string }>;
      };
      evt.prompt = async () => {};
      evt.userChoice = Promise.resolve({ outcome: "accepted" });
      window.dispatchEvent(evt);
    });
    expect(await screen.findByRole("button", { name: /Install app/i })).toBeInTheDocument();
  });

  it("verifies built dist/sw.js uses NetworkOnly for API routes, NavigationRoute for app shell, and precaches no API paths", () => {
    const swPath = path.resolve(process.cwd(), "dist/sw.js");
    const sw = fs.readFileSync(swPath, "utf-8");
    expect(sw).toContain("NetworkOnly");
    expect(sw).not.toContain("NetworkFirst");
    expect(sw).not.toContain("CacheFirst");
    expect(sw).not.toContain("StaleWhileRevalidate");
    expect(sw).toContain("NavigationRoute");
    expect(sw).toContain('createHandlerBoundToURL("index.html")');

    const precacheMatch = /precacheAndRoute\(\[(.*?)\]/s.exec(sw);
    expect(precacheMatch).not.toBeNull();
    const precacheStr = precacheMatch![1]!;
    for (const forbidden of [
      "/businesses/",
      "/auth/",
      "/public/",
      "/accept/",
      "/unsubscribe/",
    ]) {
      expect(precacheStr).not.toContain(forbidden);
    }
  });
});
