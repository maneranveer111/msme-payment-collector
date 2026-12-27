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
      memberships: [{ business_id: "b1", business_name: "Ramesh Eng", role: "owner" }],
    })
  ),
  http.get(`${API_BASE_URL}/notifications`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
  ),
  http.get(`${API_BASE_URL}/reminders/template-review`, () =>
    HttpResponse.json({ en: true, hi: false, gu: false })
  ),
  http.get(`${API_BASE_URL}/businesses/b1/buyers`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 100, offset: 0 })
  ),
  http.get(`${API_BASE_URL}/businesses/b1/invoices`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 100, offset: 0 })
  ),
  http.get(`${API_BASE_URL}/businesses/b1/reminders`, () =>
    HttpResponse.json({
      items: [
        {
          id: "rem-1",
          business_id: "b1",
          invoice_id: "inv-1",
          buyer_id: "buy-1",
          step: "OVERDUE_7",
          tone: "FIRM",
          language: "hi",
          channel: "whatsapp",
          status: "draft",
          subject: "Payment reminder",
          body_text: "Dear buyer, please pay.",
          body_html: null,
          amount_due: "50000.00",
          as_of: "2026-12-20",
          promise_id: null,
          recipient: "+919876543210",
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
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
    })
  )
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  server.resetHandlers();
  vi.useRealTimers();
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

describe("Reminders, promises, acknowledgements, write-off, and buyer opt-in", () => {
  it("lists reminders, shows unreviewed template banner for hi/gu, and generates drafts", async () => {
    setStoredRefreshToken("rt-rem");
    server.use(
      http.post(`${API_BASE_URL}/businesses/b1/reminders/generate`, () =>
        HttpResponse.json({ drafts_created: 0 })
      )
    );

    const user = userEvent.setup();
    renderApp(["/reminders"]);

    expect((await screen.findAllByText(/7\+ days overdue/i)).length).toBeGreaterThan(0);
    expect(
      screen.getByText(/This language is not yet reviewed by a native speaker/i)
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Create today's drafts/i }));
    expect(await screen.findByText(/Nothing due today/i)).toBeInTheDocument();

    server.use(
      http.post(`${API_BASE_URL}/businesses/b1/reminders/generate`, () =>
        HttpResponse.json({ drafts_created: 3 })
      )
    );
    await user.click(screen.getByRole("button", { name: /Create today's drafts/i }));
    expect(await screen.findByText(/Created 3 reminder drafts\./i)).toBeInTheDocument();
  });

  it("masks recipient, handles 409 on approve with one-click regenerate, and supports WhatsApp mark-sent", async () => {
    setStoredRefreshToken("rt-rem-detail");
    let status = "draft";
    let regenerated = false;
    let markedSent = false;

    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/reminders/rem-1`, () =>
        HttpResponse.json({
          id: "rem-1",
          business_id: "b1",
          invoice_id: "inv-1",
          buyer_id: "buy-1",
          step: "OVERDUE_7",
          tone: "FIRM",
          language: "en",
          channel: "whatsapp",
          status,
          subject: "Payment reminder",
          body_text: "Plain text body <b>pay</b>",
          body_html: null,
          amount_due: "50000.00",
          as_of: "2026-12-20",
          promise_id: null,
          recipient: "ap@buyer.com",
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
          wa_link: status === "approved" ? "https://wa.me/919876543210?text=hi" : null,
          events: [],
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv-1/documents`, () =>
        HttpResponse.json([])
      ),
      http.post(`${API_BASE_URL}/businesses/b1/reminders/rem-1/approve`, () => {
        if (!regenerated) {
          return HttpResponse.json(
            { detail: "Balance changed since the draft was created." },
            { status: 409 }
          );
        }
        status = "approved";
        return HttpResponse.json({ id: "rem-1", status: "approved" });
      }),
      http.post(`${API_BASE_URL}/businesses/b1/reminders/rem-1/regenerate`, () => {
        regenerated = true;
        return HttpResponse.json({ id: "rem-1", status: "draft" });
      }),
      http.post(`${API_BASE_URL}/businesses/b1/reminders/rem-1/mark-sent`, () => {
        markedSent = true;
        status = "sent";
        return HttpResponse.json({ id: "rem-1", status: "sent" });
      })
    );

    const user = userEvent.setup();
    renderApp(["/reminders/rem-1"]);

    expect(await screen.findByText(/\*\*\*@buyer\.com/i)).toBeInTheDocument();
    const bodyEl = screen.getByText(/Plain text body <b>pay<\/b>/i);
    expect(bodyEl).toBeInTheDocument();
    expect(bodyEl.querySelector("b")).toBeNull();
    expect(screen.getByRole("button", { name: /Edit draft/i })).toBeInTheDocument();

    // Approve hits 409 -> shows regenerate prompt
    await user.click(screen.getByRole("button", { name: /Approve/i }));
    const regenBtns = await screen.findAllByRole("button", { name: /Regenerate/i });
    await user.click(regenBtns[regenBtns.length - 1]!);
    await waitFor(() => expect(regenerated).toBe(true));

    await user.click(screen.getByRole("button", { name: /Approve/i }));
    expect(screen.queryByRole("button", { name: /Edit draft/i })).not.toBeInTheDocument();
    const waLink = await screen.findByRole("link", { name: /Open WhatsApp/i });
    expect(waLink).toHaveAttribute("rel", "noopener noreferrer");

    await user.click(screen.getByRole("button", { name: /I sent it/i }));
    await waitFor(() => expect(markedSent).toBe(true));
  });

  it("polls email reminder every 15s while visible and approved", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    setStoredRefreshToken("rt-rem-poll");
    let fetchCount = 0;
    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/reminders/rem-email`, () => {
        fetchCount += 1;
        return HttpResponse.json({
          id: "rem-email",
          business_id: "b1",
          invoice_id: "inv-1",
          buyer_id: "buy-1",
          step: "OVERDUE_1",
          tone: "POLITE",
          language: "en",
          channel: "email",
          status: "approved",
          subject: "Reminder",
          body_text: "Please pay",
          body_html: null,
          amount_due: "10000.00",
          as_of: "2026-12-20",
          promise_id: null,
          recipient: "ap@buyer.com",
          approved_by: "u1",
          approved_at: "2026-12-20T00:00:00Z",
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
        });
      })
    );

    renderApp(["/reminders/rem-email"]);
    expect(await screen.findByText(/Queued for sending/i)).toBeInTheDocument();
    const initialCount = fetchCount;

    await act(async () => {
      await vi.advanceTimersByTimeAsync(16_000);
    });
    expect(fetchCount).toBeGreaterThan(initialCount);

    // Pause when tab is hidden
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "hidden",
    });
    document.dispatchEvent(new Event("visibilitychange"));
    const countWhenHidden = fetchCount;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(32_000);
    });
    expect(fetchCount).toBe(countWhenHidden);

    // Resume when visible, then stop after 5 minutes
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "visible",
    });
    document.dispatchEvent(new Event("visibilitychange"));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(305_000);
    });
    const countAt5Min = fetchCount;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(32_000);
    });
    expect(fetchCount).toBe(countAt5Min);
  });

  it("hides Approve for staff, manages promises/acknowledgements, and gates write-off to owner", async () => {
    setStoredRefreshToken("rt-staff-rem");
    server.use(
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({
          id: "u2",
          email: "staff@example.com",
          full_name: "Staff",
          created_at: "2026-12-20T00:00:00Z",
          memberships: [{ business_id: "b1", business_name: "Ramesh Eng", role: "staff" }],
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/reminders/rem-1`, () =>
        HttpResponse.json({
          id: "rem-1",
          business_id: "b1",
          invoice_id: "inv-1",
          buyer_id: "buy-1",
          step: "OVERDUE_7",
          tone: "FIRM",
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
      )
    );
    const { unmount } = renderApp(["/reminders/rem-1"]);
    expect(await screen.findByText(/7\+ days overdue/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Approve/i })).not.toBeInTheDocument();
    unmount();

    // Owner on invoice detail: Promises, Acknowledgements, Write-off
    server.use(
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({
          id: "u1",
          email: "owner@example.com",
          full_name: "Owner",
          created_at: "2026-12-20T00:00:00Z",
          memberships: [{ business_id: "b1", business_name: "Ramesh Eng", role: "owner" }],
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv-1/summary`, () =>
        HttpResponse.json({
          invoice: {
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
          status: "OVERDUE",
          acceptance_date: "2026-10-01",
          appointed_day: "2026-10-16",
          interest_start: "2026-10-17",
          principal_remaining: "100000.00",
          interest_unpaid_total: "3149.41",
          balance_due: "103149.41",
          verified_paid_total: "0.00",
          unverified_paid_total: "0.00",
          open_disputed_amount: "0.00",
          undisputed_amount: "103149.41",
          eligibility: { eligibility: "ELIGIBLE", reasons: ["Valid Udyam"] },
          limitation: null,
          open_promise: null,
          interest_rows: [],
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv-1/promises`, () =>
        HttpResponse.json([
          {
            id: "pr-1",
            business_id: "b1",
            invoice_id: "inv-1",
            buyer_id: "buy-1",
            promised_on: "2026-12-28",
            promised_amount: "50000.00",
            balance_at_promise: "103149.41",
            source: "whatsapp",
            note: "Will pay",
            status: "OPEN",
            created_at: "2026-12-20T00:00:00Z",
          },
        ])
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv-1/acknowledgements`, () =>
        HttpResponse.json([
          {
            id: "ack-1",
            business_id: "b1",
            invoice_id: "inv-1",
            acknowledged_on: "2026-12-15",
            kind: "email",
            document_id: null,
            note: "Confirmed balance",
            recorded_by: "u1",
            created_at: "2026-12-15T00:00:00Z",
          },
        ])
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv-1/documents`, () =>
        HttpResponse.json([])
      )
    );

    const user = userEvent.setup();
    renderApp(["/invoices/inv-1"]);
    expect(await screen.findByText("INV-001")).toBeInTheDocument();

    // Promises tab + date validation
    await user.click(screen.getByRole("tab", { name: /Promises/i }));
    expect(await screen.findByText("OPEN")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Record promise/i }));
    const dateInput = screen.getByLabelText(/Promised date/i);
    await user.clear(dateInput);
    await user.type(dateInput, "2020-01-01");
    await user.click(screen.getByRole("button", { name: /^Save$/i }));
    expect(
      await screen.findByText(/Promised date cannot be more than 7 days in the past/i)
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Cancel$/i }));

    // Acknowledgements tab
    await user.click(screen.getByRole("tab", { name: /Acknowledgements/i }));
    expect(await screen.findByText(/Confirmed balance/i)).toBeInTheDocument();

    // Write-off dialog shows API balance without arithmetic
    await user.click(screen.getByRole("button", { name: /Write off/i }));
    expect(await screen.findByText(/₹1,03,149\.41/)).toBeInTheDocument();
  });

  it("allows owner to opt buyer back in with required note", async () => {
    setStoredRefreshToken("rt-optin");
    let optInNote: string | null = null;
    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/buyers/buy-1`, () =>
        HttpResponse.json({
          id: "buy-1",
          business_id: "b1",
          name: "Opted Out Buyer",
          gstin: null,
          ap_email: "ap@buyer.com",
          ap_phone: null,
          purchasing_contact_name: null,
          purchasing_email: null,
          purchasing_phone: null,
          relationship_sensitive: false,
          buyer_type: "company",
          reminders_opted_out: true,
          opted_out_at: "2026-12-19T00:00:00Z",
          notes: null,
          created_at: "2026-12-10T00:00:00Z",
          updated_at: "2026-12-19T00:00:00Z",
          archived_at: null,
        })
      ),
      http.post(
        `${API_BASE_URL}/businesses/b1/buyers/buy-1/reminders-opt-in`,
        async ({ request }) => {
          const body = (await request.json()) as { note: string };
          optInNote = body.note;
          return HttpResponse.json({ id: "buy-1", reminders_opted_out: false });
        }
      )
    );

    const user = userEvent.setup();
    renderApp(["/buyers/buy-1"]);

    await user.click(await screen.findByRole("button", { name: /Opt back in/i }));
    await user.type(
      screen.getByLabelText(/Reason \/ note from buyer/i),
      "Buyer requested via email"
    );
    await user.click(screen.getByRole("button", { name: /^Save$/i }));

    await waitFor(() => expect(optInNote).toBe("Buyer requested via email"));
  });
});
