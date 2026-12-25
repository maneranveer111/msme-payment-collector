import { QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "../App";
import {
  API_BASE_URL,
  getStoredActiveBusinessId,
  setStoredRefreshToken,
} from "../api/client";
import { createQueryClient } from "../api/hooks";
import { AuthProvider } from "../auth/AuthContext";
import i18n, { LANGUAGE_STORAGE_KEY, setAppLanguage } from "../i18n";

const emptyDashboard = {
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
};

const server = setupServer(
  http.post(`${API_BASE_URL}/auth/refresh`, () =>
    HttpResponse.json({
      access_token: "jwt-token",
      refresh_token: "rt-next",
      token_type: "bearer",
    })
  ),
  http.get(`${API_BASE_URL}/notifications`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
  ),
  http.get(`${API_BASE_URL}/businesses/:bizId/dashboard`, () =>
    HttpResponse.json(emptyDashboard)
  ),
  http.get(`${API_BASE_URL}/businesses/:bizId/buyers`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
  ),
  http.get(`${API_BASE_URL}/businesses/:bizId/invoices`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
  ),
  http.get(`${API_BASE_URL}/businesses/:bizId/payments`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
  ),
  http.get(`${API_BASE_URL}/businesses/:bizId/buyers/:buyerId`, () =>
    HttpResponse.json({
      id: "buy-1",
      business_id: "b1",
      name: "Sample Buyer",
      gstin: null,
      ap_email: null,
      ap_phone: null,
      purchasing_contact_name: null,
      purchasing_email: null,
      purchasing_phone: null,
      relationship_sensitive: false,
      buyer_type: "unknown",
      reminders_opted_out: false,
      opted_out_at: null,
      notes: null,
      created_at: "2026-12-20T00:00:00Z",
      updated_at: "2026-12-20T00:00:00Z",
      archived_at: null,
    })
  ),
  http.get(`${API_BASE_URL}/businesses/:bizId`, ({ params }) =>
    HttpResponse.json({
      id: params.bizId,
      name: "Ramesh Eng",
      udyam_number: "UDYAM-MH-01-0000123",
      udyam_date: "2024-01-01",
      enterprise_class: "micro",
      activity: "manufacturing",
      contact_email: "owner@example.com",
      contact_phone: "+919876543210",
      reminder_language: "en",
      created_at: "2026-12-20T00:00:00Z",
      role: "owner",
    })
  ),
  http.get(`${API_BASE_URL}/businesses/:bizId/members`, () =>
    HttpResponse.json([
      {
        user_id: "u1",
        email: "owner@example.com",
        full_name: "Owner",
        role: "owner",
        created_at: "2026-12-20T00:00:00Z",
      },
    ])
  ),
  http.get(`${API_BASE_URL}/businesses/:bizId/bank-accounts`, () => HttpResponse.json([])),
  http.get(`${API_BASE_URL}/businesses/:bizId/statements`, () => HttpResponse.json([])),
  http.get(`${API_BASE_URL}/businesses/:bizId/reminders`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
  ),
  http.get(`${API_BASE_URL}/businesses/:bizId/reminders/:remId`, () =>
    HttpResponse.json({
      id: "rem-1",
      business_id: "b1",
      invoice_id: "inv-1",
      buyer_id: "buy-1",
      step: "OVERDUE_1",
      tone: "POLITE",
      language: "en",
      channel: "email",
      status: "draft",
      subject: "S",
      body_text: "B",
      body_html: null,
      amount_due: "100.00",
      as_of: "2026-12-20",
      promise_id: null,
      recipient: "a@b.com",
      approved_by: null,
      approved_at: null,
      sent_at: null,
      owner_confirmed_sent_at: null,
      proof_document_id: null,
      send_attempts: 0,
      last_error: null,
      provider_message_id: null,
      created_by: "u1",
      created_at: "2026-12-20T00:00:00Z",
      updated_at: "2026-12-20T00:00:00Z",
      events: [],
    })
  ),
  http.get(`${API_BASE_URL}/reminders/template-review`, () =>
    HttpResponse.json({ en: true, hi: false, gu: false })
  ),
  http.get(`${API_BASE_URL}/businesses/:bizId/claims`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
  ),
  http.get(`${API_BASE_URL}/businesses/:bizId/claims/:claimId`, () =>
    HttpResponse.json({
      id: "cl-1",
      business_id: "b1",
      buyer_id: "buy-1",
      status: "draft",
      as_of: "2026-12-20",
      snapshot: {},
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
  ),
  http.get(`${API_BASE_URL}/public/unsubscribe/:token`, () =>
    HttpResponse.json({ business_name: "Ramesh Eng", buyer_name: "Alpha Traders" })
  )
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  server.resetHandlers();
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

describe("Prompt 10 gap closure tests", () => {
  it("validates onboarding Udyam/required fields, shows medium/trading warning, and navigates to dashboard", async () => {
    setStoredRefreshToken("rt-onboard");
    let hasBiz = false;
    server.use(
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({
          id: "u1",
          email: "owner@example.com",
          full_name: "Owner",
          created_at: "2026-12-20T00:00:00Z",
          memberships: hasBiz
            ? [{ business_id: "b-new", business_name: "My MSME", role: "owner" }]
            : [],
        })
      ),
      http.post(`${API_BASE_URL}/businesses`, () => {
        hasBiz = true;
        return HttpResponse.json(
          {
            id: "b-new",
            name: "My MSME",
            udyam_number: "UDYAM-MH-01-0000123",
            udyam_date: "2024-01-01",
            enterprise_class: "micro",
            activity: "manufacturing",
            contact_email: null,
            contact_phone: null,
            reminder_language: "en",
            created_at: "2026-12-20T00:00:00Z",
            role: "owner",
          },
          { status: 201 }
        );
      })
    );

    const user = userEvent.setup();
    renderApp(["/onboarding"]);

    expect(
      await screen.findByRole("heading", { name: /Set up your business/i })
    ).toBeInTheDocument();

    // Required name + invalid Udyam format
    await user.type(screen.getByLabelText(/Udyam registration number/i), "INVALID");
    await user.click(screen.getByRole("button", { name: /Create business/i }));
    expect(await screen.findByText(/Business name is required/i)).toBeInTheDocument();
    expect(screen.getByText(/Must match UDYAM-XX-00-0000000/i)).toBeInTheDocument();

    // Medium / trading inline warning
    await user.selectOptions(screen.getByLabelText(/Enterprise class/i), "medium");
    expect(
      await screen.findByText(/usually not covered by the MSME delayed payment rules/i)
    ).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText(/Enterprise class/i), "micro");
    await user.selectOptions(screen.getByLabelText(/Primary activity/i), "trading");
    expect(
      screen.getByText(/usually not covered by the MSME delayed payment rules/i)
    ).toBeInTheDocument();

    // Valid submission navigates to dashboard
    await user.selectOptions(screen.getByLabelText(/Primary activity/i), "manufacturing");
    await user.type(screen.getByLabelText(/Business legal name/i), "My MSME");
    await user.clear(screen.getByLabelText(/Udyam registration number/i));
    await user.type(
      screen.getByLabelText(/Udyam registration number/i),
      "UDYAM-MH-01-0000123"
    );
    await user.click(screen.getByRole("button", { name: /Create business/i }));

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
  });

  it("notification bell shows unread count, marks read/all read, and pauses polling when hidden", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    setStoredRefreshToken("rt-notif");
    let notifCalls = 0;
    let markedOne = false;
    let markedAll = false;

    server.use(
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({
          id: "u1",
          email: "owner@example.com",
          full_name: "Owner",
          created_at: "2026-12-20T00:00:00Z",
          memberships: [{ business_id: "b1", business_name: "Biz 1", role: "owner" }],
        })
      ),
      http.get(`${API_BASE_URL}/notifications`, () => {
        notifCalls += 1;
        return HttpResponse.json({
          items: [
            {
              id: "n1",
              business_id: "b1",
              user_id: null,
              kind: "limitation",
              title: "Invoice due soon",
              body: "INV-001 due in 3 days",
              link: null,
              created_at: "2026-12-20T09:00:00Z",
              is_read: markedOne || markedAll,
            },
            {
              id: "n2",
              business_id: "b1",
              user_id: null,
              kind: "promise",
              title: "Promise missed",
              body: "Buyer missed promise",
              link: null,
              created_at: "2026-12-20T08:00:00Z",
              is_read: markedAll,
            },
          ],
          total: 2,
          limit: 20,
          offset: 0,
        });
      }),
      http.post(`${API_BASE_URL}/notifications/n1/read`, () => {
        markedOne = true;
        return new HttpResponse(null, { status: 204 });
      }),
      http.post(`${API_BASE_URL}/notifications/read-all`, () => {
        markedAll = true;
        return new HttpResponse(null, { status: 204 });
      })
    );

    const user = userEvent.setup();
    renderApp(["/dashboard"]);

    const bell = await screen.findByRole("button", { name: /Notifications/i });
    expect(await screen.findByText("2")).toBeInTheDocument();

    await user.click(bell);
    expect(await screen.findByText("Invoice due soon")).toBeInTheDocument();

    const markButtons = screen.getAllByRole("button", { name: /^Mark read$/i });
    await user.click(markButtons[0]!);
    await waitFor(() => expect(markedOne).toBe(true));

    await user.click(screen.getByRole("button", { name: /Mark all read/i }));
    await waitFor(() => expect(markedAll).toBe(true));

    // Verify no polling when document is hidden, and 5-minute interval when visible
    const callsBeforeHidden = notifCalls;
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "hidden",
    });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(310_000);
    });
    expect(notifCalls).toBe(callsBeforeHidden);

    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "visible",
    });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(305_000);
    });
    expect(notifCalls).toBeGreaterThan(callsBeforeHidden);
  });

  it("shows business switcher only for >=2 businesses, updates API URLs, and persists selection", async () => {
    setStoredRefreshToken("rt-multi");
    const requestedDashBizIds: string[] = [];

    server.use(
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({
          id: "u1",
          email: "owner@example.com",
          full_name: "Owner",
          created_at: "2026-12-20T00:00:00Z",
          memberships: [
            { business_id: "b1", business_name: "Alpha Works", role: "owner" },
            { business_id: "b2", business_name: "Beta Exports", role: "owner" },
          ],
        })
      ),
      http.get(`${API_BASE_URL}/businesses/:bizId/dashboard`, ({ params }) => {
        requestedDashBizIds.push(String(params.bizId));
        return HttpResponse.json(emptyDashboard);
      })
    );

    const user = userEvent.setup();
    renderApp(["/dashboard"]);

    const switcher = await screen.findByLabelText(/Active business/i);
    await waitFor(() => expect(requestedDashBizIds).toContain("b1"));

    await user.selectOptions(switcher, "b2");
    await waitFor(() => expect(requestedDashBizIds).toContain("b2"));
    expect(getStoredActiveBusinessId()).toBe("b2");
  });

  it("handles Settings member 404/400 errors, role gating for accountant, and contact email/phone validation", async () => {
    setStoredRefreshToken("rt-settings");
    let role: "owner" | "accountant" = "owner";

    server.use(
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({
          id: "u1",
          email: "owner@example.com",
          full_name: "Owner",
          created_at: "2026-12-20T00:00:00Z",
          memberships: [{ business_id: "b1", business_name: "Ramesh Eng", role }],
        })
      ),
      http.post(`${API_BASE_URL}/businesses/b1/members`, () =>
        HttpResponse.json({ detail: "User is not registered" }, { status: 404 })
      ),
      http.delete(`${API_BASE_URL}/businesses/b1/members/u1`, () =>
        HttpResponse.json(
          { detail: "Cannot remove the last owner of a business" },
          { status: 400 }
        )
      )
    );

    const user = userEvent.setup();
    const { unmount } = renderApp(["/settings"]);

    // Contact email & phone validation on Profile tab
    const emailInput = await screen.findByLabelText(/Contact email/i);
    await waitFor(() => expect(emailInput).toHaveValue("owner@example.com"));
    await user.clear(emailInput);
    await user.type(emailInput, "not-an-email");
    await user.click(screen.getByRole("button", { name: /Save profile/i }));
    expect(await screen.findByText(/Enter a valid email address/i)).toBeInTheDocument();

    await user.clear(emailInput);
    await user.type(emailInput, "valid@example.com");
    const phoneInput = screen.getByLabelText(/Contact phone/i);
    await user.clear(phoneInput);
    await user.type(phoneInput, "123");
    await user.click(screen.getByRole("button", { name: /Save profile/i }));
    expect(await screen.findByText(/8–15 digits/i)).toBeInTheDocument();

    // Members tab: 404 not registered & 400 last owner
    await user.click(screen.getByRole("tab", { name: /Members/i }));
    await user.type(await screen.findByPlaceholderText(/User email/i), "missing@example.com");
    await user.click(screen.getByRole("button", { name: /Add member/i }));
    expect(await screen.findByText(/User is not registered/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Remove/i }));
    expect(await screen.findByText(/Cannot remove the last owner/i)).toBeInTheDocument();

    // Accountant cannot see add/remove member controls
    unmount();
    role = "accountant";
    renderApp(["/settings"]);
    await user.click(await screen.findByRole("tab", { name: /Members/i }));
    expect(await screen.findByText("owner@example.com")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add member/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Remove/i })).not.toBeInTheDocument();

    // Account tab: Daily summary email switch wired to PATCH /me/preferences
    let digestEnabled = true;
    server.use(
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({
          id: "u1",
          email: "owner@example.com",
          full_name: "Owner",
          digest_enabled: digestEnabled,
          created_at: "2026-12-20T00:00:00Z",
          memberships: [{ business_id: "b1", business_name: "Ramesh Eng", role: "owner" }],
        })
      ),
      http.patch(`${API_BASE_URL}/me/preferences`, async ({ request }) => {
        const body = (await request.json()) as { digest_enabled: boolean };
        digestEnabled = body.digest_enabled;
        return HttpResponse.json({
          id: "u1",
          email: "owner@example.com",
          full_name: "Owner",
          digest_enabled: digestEnabled,
          created_at: "2026-12-20T00:00:00Z",
          memberships: [{ business_id: "b1", business_name: "Ramesh Eng", role: "owner" }],
        });
      })
    );
    await user.click(screen.getByRole("tab", { name: /^Account$/i }));
    const digestSwitch = await screen.findByRole("switch", {
      name: /Daily summary email/i,
    });
    expect(digestSwitch).toBeChecked();
    await user.click(digestSwitch);
    await waitFor(() => expect(digestEnabled).toBe(false));
    expect(await screen.findByText(/Email preference updated/i)).toBeInTheDocument();
  });

  it("persists language choice in localStorage and shows unreviewed banner for hi/gu", async () => {
    setAppLanguage("hi");
    expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe("hi");
    expect(i18n.language).toBe("hi");

    setStoredRefreshToken("rt-lang");
    server.use(
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({
          id: "u1",
          email: "owner@example.com",
          full_name: "Owner",
          created_at: "2026-12-20T00:00:00Z",
          memberships: [{ business_id: "b1", business_name: "Ramesh Eng", role: "owner" }],
        })
      )
    );

    renderApp(["/dashboard"]);
    expect(await screen.findByRole("heading", { name: "डैशबोर्ड" })).toBeInTheDocument();
    expect(screen.getByText(/मूल वक्ता द्वारा समीक्षा नहीं/)).toBeInTheDocument();
  });

  it("smoke-renders every existing route without throwing", async () => {
    setStoredRefreshToken("rt-smoke");
    server.use(
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({
          id: "u1",
          email: "owner@example.com",
          full_name: "Owner",
          created_at: "2026-12-20T00:00:00Z",
          memberships: [{ business_id: "b1", business_name: "Ramesh Eng", role: "owner" }],
        })
      )
    );

    for (const route of [
      "/dashboard",
      "/buyers",
      "/buyers/buy-1",
      "/invoices",
      "/invoices/new",
      "/invoices/import",
      "/payments",
      "/payments/new",
      "/statements",
      "/reminders",
      "/reminders/rem-1",
      "/claims",
      "/claims/new",
      "/claims/cl-1",
      "/notifications",
      "/unsubscribe/tok-1",
      "/settings",
      "/does-not-exist",
    ]) {
      const { unmount } = renderApp([route]);
      await waitFor(() => expect(document.body.textContent?.trim().length).toBeGreaterThan(0));
      unmount();
    }
  });
});
