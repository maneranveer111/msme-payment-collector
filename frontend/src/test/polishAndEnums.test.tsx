import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";

import { AppRoutes } from "../App";
import {
  API_BASE_URL,
  setAccessToken,
  setStoredActiveBusinessId,
  setStoredRefreshToken,
} from "../api/client";
import { createQueryClient } from "../api/hooks";
import { AuthProvider } from "../auth/AuthContext";
import i18n from "../i18n";

const server = setupServer(
  http.get(`${API_BASE_URL}/notifications`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
  ),
  http.get(`${API_BASE_URL}/businesses`, () =>
    HttpResponse.json([
      {
        id: "b1",
        name: "Ramesh Eng",
        udyam_number: "UDYAM-MH-01-0000123",
        udyam_date: "2024-01-01",
        enterprise_class: "micro",
        activity: "manufacturing",
        role: "owner",
      },
    ])
  )
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  server.resetHandlers();
  setAccessToken(null);
  setStoredRefreshToken(null);
  setStoredActiveBusinessId(null);
  void i18n.changeLanguage("en");
});
afterAll(() => server.close());

function setupAuth() {
  setStoredRefreshToken("rt-owner");
  setStoredActiveBusinessId("b1");
  server.use(
    http.post(`${API_BASE_URL}/auth/refresh`, () =>
      HttpResponse.json({
        access_token: "owner-jwt",
        refresh_token: "rt-owner-2",
        token_type: "bearer",
      })
    ),
    http.get(`${API_BASE_URL}/me`, () =>
      HttpResponse.json({
        id: "u1",
        email: "owner@example.com",
        full_name: "Owner",
        created_at: "2026-10-20T00:00:00Z",
        memberships: [{ business_id: "b1", business_name: "Ramesh Eng", role: "owner" }],
      })
    )
  );
}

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

describe("Polish: translated enums, allocation picker, net allocations, long terms, and UI fixes", () => {
  it("translates all enum values in Hindi with zero raw enum tokens in DOM", async () => {
    setupAuth();
    await i18n.changeLanguage("hi");

    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/payments/p1`, () =>
        HttpResponse.json({
          id: "p1",
          business_id: "b1",
          buyer_id: "buy1",
          mode: "neft_rtgs",
          amount: "10000.00",
          received_on: "2026-12-10",
          reference: "UTR123",
          cheque_number: null,
          cheque_date: null,
          bank_name: null,
          note: null,
          state: "EFFECTIVE",
          effective_on: "2026-12-10",
          verified: true,
          allocated_total: "0.00",
          unallocated_amount: "10000.00",
          warnings: [],
          events: [
            {
              id: "pe1",
              payment_id: "p1",
              kind: "cleared",
              occurred_on: "2026-12-10",
              method: "bank_statement",
              reference: null,
              note: null,
              created_by: "u1",
              created_at: "2026-12-10T10:00:00Z",
            },
          ],
          allocations: [],
          created_at: "2026-12-10T10:00:00Z",
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices`, () =>
        HttpResponse.json({ items: [], total: 0, limit: 100, offset: 0 })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv1/summary`, () =>
        HttpResponse.json({
          invoice: {
            id: "inv1",
            business_id: "b1",
            buyer_id: "buy1",
            invoice_number: "INV-HI-1",
            invoice_date: "2026-10-20",
            financial_year: "2026-27",
            po_number: null,
            po_date: null,
            contract_date: null,
            supply_date: "2026-10-20",
            delivery_date: "2026-10-20",
            activity: "manufacturing",
            taxable_value: "100000.00",
            gst_amount: "0.00",
            total_amount: "100000.00",
            has_written_agreement: true,
            agreed_days: 60,
            notes: null,
            supersedes_invoice_id: null,
            confirmed_at: "2026-10-20T10:00:00Z",
            confirmed_by: "u1",
            eligibility_at_confirmation: null,
            cancelled_at: null,
            cancelled_reason: null,
            created_by: "u1",
            created_at: "2026-10-20T10:00:00Z",
            updated_at: "2026-10-20T10:00:00Z",
            status: "OVERDUE",
          },
          as_of: "2026-12-20",
          status: "OVERDUE",
          eligibility: { eligibility: "LIKELY_NOT_ELIGIBLE", reasons: [] },
          acceptance_date: "2026-10-20",
          appointed_day: "2026-12-04",
          agreed_days: 60,
          agreed_days_capped: true,
          interest_start: "2026-12-05",
          interest_principal: "100000.00",
          interest_includes_gst: false,
          partial_period_method: "PRO_RATA_ACTUAL_PERIOD",
          open_disputed_amount: "0.00",
          undisputed_amount: "100000.00",
          reminders_paused_for_disputed_amount: false,
          open_promise: null,
          reminders_paused_reasons: [],
          principal_remaining: "100000.00",
          interest_unpaid_total: "0.00",
          balance_due: "100000.00",
          total_paid: "0.00",
          verified_paid_total: "0.00",
          unverified_paid_total: "0.00",
          limitation: {
            start_date: "2026-12-04",
            expiry_date: "2029-12-04",
            days_left: 90,
            status: "EXPIRING_SOON",
          },
          interest_schedule: null,
          interest_working: [],
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv1/acceptance-events`, () =>
        HttpResponse.json([
          {
            id: "ae1",
            kind: "objection_raised",
            source: "buyer_link",
            occurred_on: "2026-10-25",
            note: null,
            created_at: "2026-10-25T10:00:00Z",
          },
        ])
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv1/acceptance-links`, () =>
        HttpResponse.json([])
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv1/disputes`, () =>
        HttpResponse.json([
          {
            id: "d1",
            business_id: "b1",
            invoice_id: "inv1",
            opened_on: "2026-10-25",
            source: "buyer_objection",
            disputed_amount: "5000.00",
            reason: "Quality",
            status: "resolved",
            resolved_on: "2026-10-28",
            resolution: "credit_note",
            resolution_note: null,
          },
        ])
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv1/adjustments`, () =>
        HttpResponse.json([
          {
            id: "adj1",
            business_id: "b1",
            invoice_id: "inv1",
            kind: "interest_waiver",
            amount: "500.00",
            effective_on: "2026-12-10",
            reason: "Goodwill",
            reference: null,
            voided: false,
            void_reason: null,
            created_by: "u1",
            created_at: "2026-12-10T10:00:00Z",
          },
        ])
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv1/documents`, () =>
        HttpResponse.json([
          {
            id: "doc1",
            business_id: "b1",
            invoice_id: "inv1",
            kind: "purchase_order",
            original_filename: "po.pdf",
            content_type: "application/pdf",
            size_bytes: 1000,
            sha256: "a".repeat(64),
            is_evidence: true,
            uploaded_at: "2026-10-20T10:00:00Z",
            deleted_at: null,
            deleted_reason: null,
          },
        ])
      ),
      http.get(`${API_BASE_URL}/businesses/b1/claims/c1`, () =>
        HttpResponse.json({
          id: "c1",
          business_id: "b1",
          buyer_id: "buy1",
          status: "filed",
          as_of: "2026-12-20",
          snapshot: {
            totals: {
              invoice_count: 1,
              total_balance_due: "100000.00",
              total_interest_unpaid: "5000.00",
            },
            invoices: [{ invoice_number: "INV-HI-1", balance_due: "100000.00" }],
          },
          rates_used: [],
          portal_reference: "ODR-1",
          council_name: "MSEFC",
          filed_on: "2026-12-21",
          closed_reason: null,
          generation_error: null,
          manifest_sha256: null,
          has_zip: false,
          claim_invoices: [],
          events: [
            {
              id: "ce1",
              kind: "hearing",
              occurred_on: "2026-12-28",
              note: "First",
              created_at: "2026-12-28T10:00:00Z",
            },
          ],
          created_at: "2026-12-20T10:00:00Z",
        })
      )
    );

    const rawEnumRe =
      /\b(neft_rtgs|LIKELY_NOT_ELIGIBLE|EXPIRING_SOON|objection_raised|buyer_link|buyer_objection|credit_note|interest_waiver|purchase_order)\b/;

    const pmtView = renderApp(["/payments/p1"]);
    await screen.findByText(/एनईएफटी \/ आरटीजीएस/);
    expect(pmtView.container.textContent).not.toMatch(rawEnumRe);
    pmtView.unmount();

    const user = userEvent.setup();
    const invView = renderApp(["/invoices/inv1"]);
    await screen.findByText("INV-HI-1");
    expect(invView.container.textContent).not.toMatch(rawEnumRe);

    await user.click(screen.getByRole("tab", { name: /^स्वीकृति$/ }));
    await screen.findByText(/आपत्ति दर्ज/);
    expect(invView.container.textContent).not.toMatch(rawEnumRe);

    await user.click(screen.getByRole("tab", { name: /^विवाद$/ }));
    await screen.findByText("Quality");
    expect(invView.container.textContent).not.toMatch(rawEnumRe);

    await user.click(screen.getByRole("tab", { name: /^समायोजन$/ }));
    await screen.findByText("Goodwill");
    expect(invView.container.textContent).not.toMatch(rawEnumRe);

    await user.click(screen.getByRole("tab", { name: /^दस्तावेज़$/ }));
    await screen.findByText(/po\.pdf/);
    expect(invView.container.textContent).not.toMatch(rawEnumRe);
    invView.unmount();

    const claimView = renderApp(["/claims/c1"]);
    await screen.findByText("ODR-1");
    expect(claimView.container.textContent).not.toMatch(rawEnumRe);
    expect(claimView.container.textContent).not.toMatch(/\bhearing\b/);
    claimView.unmount();
  }, 15_000);

  it("allocation picker filters settled invoices, shows balance due, defaults min amount, and groups net allocations", async () => {
    setupAuth();
    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/payments/p2`, () =>
        HttpResponse.json({
          id: "p2",
          business_id: "b1",
          buyer_id: "buy1",
          mode: "upi",
          amount: "1000.00",
          received_on: "2026-12-10",
          reference: "UPI-1",
          cheque_number: null,
          cheque_date: null,
          bank_name: null,
          note: null,
          state: "EFFECTIVE",
          effective_on: "2026-12-10",
          verified: false,
          allocated_total: "600.00",
          unallocated_amount: "400.00",
          warnings: [],
          events: [],
          allocations: [
            {
              id: "a1",
              payment_id: "p2",
              invoice_id: "inv-open",
              invoice_number: "INV-2026-001",
              amount: "600.00",
              created_by: "u1",
              created_at: "2026-12-10T10:00:00Z",
            },
            {
              id: "a2",
              payment_id: "p2",
              invoice_id: "inv-released",
              invoice_number: "INV-2026-002",
              amount: "500.00",
              created_by: "u1",
              created_at: "2026-12-10T10:00:00Z",
            },
            {
              id: "a3",
              payment_id: "p2",
              invoice_id: "inv-released",
              invoice_number: "INV-2026-002",
              amount: "-500.00",
              created_by: "u1",
              created_at: "2026-12-11T10:00:00Z",
            },
          ],
          created_at: "2026-12-10T10:00:00Z",
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices`, () =>
        HttpResponse.json({
          items: [
            {
              id: "inv-open",
              business_id: "b1",
              buyer_id: "buy1",
              invoice_number: "INV-2026-001",
              invoice_date: "2026-10-20",
              financial_year: "2026-27",
              supply_date: "2026-10-20",
              activity: "manufacturing",
              taxable_value: "100000.00",
              gst_amount: "0.00",
              total_amount: "100000.00",
              balance_due: "80153.06",
              has_written_agreement: false,
              agreed_days: null,
              confirmed_at: "2026-10-20T10:00:00Z",
              cancelled_at: null,
              created_at: "2026-10-20T10:00:00Z",
              updated_at: "2026-10-20T10:00:00Z",
              status: "OVERDUE",
            },
            {
              id: "inv-settled",
              business_id: "b1",
              buyer_id: "buy1",
              invoice_number: "INV-SETTLED",
              invoice_date: "2026-10-20",
              financial_year: "2026-27",
              supply_date: "2026-10-20",
              activity: "manufacturing",
              taxable_value: "5000.00",
              gst_amount: "0.00",
              total_amount: "5000.00",
              balance_due: "0.00",
              has_written_agreement: false,
              agreed_days: null,
              confirmed_at: "2026-10-20T10:00:00Z",
              cancelled_at: null,
              created_at: "2026-10-20T10:00:00Z",
              updated_at: "2026-10-20T10:00:00Z",
              status: "SETTLED",
            },
          ],
          total: 2,
          limit: 100,
          offset: 0,
        })
      )
    );

    const user = userEvent.setup();
    renderApp(["/payments/p2"]);

    const select = await screen.findByLabelText(/Select confirmed invoice/i);
    expect(select.textContent).toContain("INV-2026-001 - balance due ₹80,153.06");
    expect(select.textContent).not.toContain("INV-SETTLED");

    await user.selectOptions(select, "inv-open");
    const amtInput = screen.getByLabelText(/Amount/i) as HTMLInputElement;
    expect(amtInput.value).toBe("400.00");

    // Net allocations: INV-2026-001 has Release button, INV-2026-002 net 0 has NO Release button
    expect(screen.getAllByRole("button", { name: /^Release$/i })).toHaveLength(1);
    expect(screen.getByText(/History \(2\)/i)).toBeInTheDocument();
    expect(screen.getAllByText(/^Allocated/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/^Released/).length).toBeGreaterThanOrEqual(1);
  });

  it("shows empty state in allocation picker when buyer has no open invoices", async () => {
    setupAuth();
    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/payments/p3`, () =>
        HttpResponse.json({
          id: "p3",
          business_id: "b1",
          buyer_id: "buy1",
          mode: "cash",
          amount: "500.00",
          received_on: "2026-12-10",
          reference: null,
          cheque_number: null,
          cheque_date: null,
          bank_name: null,
          note: null,
          state: "EFFECTIVE",
          effective_on: "2026-12-10",
          verified: false,
          allocated_total: "0.00",
          unallocated_amount: "500.00",
          warnings: [],
          events: [],
          allocations: [],
          created_at: "2026-12-10T10:00:00Z",
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices`, () =>
        HttpResponse.json({ items: [], total: 0, limit: 100, offset: 0 })
      )
    );

    renderApp(["/payments/p3"]);
    expect(
      await screen.findByText(/No open invoices for this buyer/i)
    ).toBeInTheDocument();
  });

  it("handles buyer search trailing dot/clear and agreed_days 60/366 validation and capped note", async () => {
    setupAuth();
    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/buyers`, () =>
        HttpResponse.json({
          items: [
            {
              id: "buy1",
              business_id: "b1",
              name: "Ramesh Eng.",
              gstin: null,
              ap_email: "ap@ramesh.in",
              ap_phone: null,
              archived_at: null,
            },
          ],
          total: 1,
          limit: 200,
          offset: 0,
        })
      )
    );

    const user = userEvent.setup();
    renderApp(["/invoices/new"]);

    const searchInput = await screen.findByPlaceholderText(/Search/i);
    await user.type(searchInput, "NoSuchBuyer");
    expect(
      await screen.findByText(/No buyer found\. Clear the search or add the buyer first\./i)
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /^Clear$/i }));
    await waitFor(() => {
      expect(screen.getByRole("option", { name: /Ramesh Eng\./ })).toBeInTheDocument();
    });

    await user.type(searchInput, "Ramesh Eng.");
    expect(screen.getByRole("option", { name: /Ramesh Eng\./ })).toBeInTheDocument();

    // Written agreement validation
    await user.click(screen.getByLabelText(/Has written payment agreement/i));
    expect(
      screen.getByText(/The law limits the payment period to 45 days/i)
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Save|Create/i }));
    expect(await screen.findByText(/Enter the agreed days/i)).toBeInTheDocument();

    const daysInput = screen.getByLabelText(/Agreed payment days/i);
    await user.type(daysInput, "366");
    await user.click(screen.getByRole("button", { name: /Save|Create/i }));
    expect(await screen.findByText(/Enter a whole number of days/i)).toBeInTheDocument();
  });
});
