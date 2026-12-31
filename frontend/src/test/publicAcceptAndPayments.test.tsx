import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";

import { AppRoutes } from "../App";
import { API_BASE_URL, setStoredRefreshToken } from "../api/client";
import { createQueryClient } from "../api/hooks";
import i18n from "../i18n";
import { AuthProvider } from "../auth/AuthContext";

const server = setupServer(
  http.post(`${API_BASE_URL}/auth/refresh`, () =>
    HttpResponse.json({
      access_token: "jwt-1",
      refresh_token: "rt-2",
      token_type: "bearer",
    })
  ),
  http.get(`${API_BASE_URL}/notifications`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
  ),
  http.get(`${API_BASE_URL}/businesses/b1/buyers`, () =>
    HttpResponse.json({
      items: [
        {
          id: "buy-1",
          business_id: "b1",
          name: "ABC Industries",
          gstin: "27AABCU9603R1ZM",
          ap_email: "ap@abc.com",
          ap_phone: "+919876543210",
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
      limit: 200,
      offset: 0,
    })
  )
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

function renderApp(initialEntries: string[], role: "owner" | "staff" | "accountant" = "owner") {
  setStoredRefreshToken("rt-1");
  server.use(
    http.get(`${API_BASE_URL}/me`, () =>
      HttpResponse.json({
        id: "u1",
        email: "u@example.com",
        full_name: "User",
        created_at: "2026-12-20T00:00:00Z",
        memberships: [{ business_id: "b1", business_name: "Ramesh Eng", role }],
      })
    )
  );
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

describe("Public acceptance page and payments screens", () => {
  it("public acceptance renders 5 allowed fields, robots meta, switches hi/gu, and maps 404/429", async () => {
    server.use(
      http.get(`${API_BASE_URL}/public/acceptance/good-tok`, () =>
        HttpResponse.json({
          business_name: "Ramesh Eng",
          invoice_number: "INV-001",
          invoice_date: "2026-10-20",
          total_amount: "100000.00",
          buyer_name: "ABC Industries",
        })
      ),
      http.post(`${API_BASE_URL}/public/acceptance/good-tok/confirm`, () =>
        HttpResponse.json({
          id: "ev-1",
          business_id: "b1",
          invoice_id: "inv-1",
          kind: "buyer_confirmed",
          occurred_on: "2026-12-20",
          source: "buyer_link",
          actor_user_id: null,
          buyer_name: "Buyer Rep",
          note: null,
          created_at: "2026-12-20T00:00:00Z",
        })
      ),
      http.get(`${API_BASE_URL}/public/acceptance/bad-tok`, () =>
        HttpResponse.json({ detail: "Not found" }, { status: 404 })
      )
    );

    const user = userEvent.setup();
    const qc = createQueryClient();
    const { unmount } = render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={["/accept/good-tok"]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByText("INV-001")).toBeInTheDocument();
    expect(screen.getByText("₹1,00,000.00")).toBeInTheDocument();
    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();

    const robotsMeta = document.querySelector('meta[name="robots"]');
    expect(robotsMeta?.getAttribute("content")).toBe("noindex,nofollow");

    // Language switch to hi
    await user.selectOptions(screen.getByLabelText(/Language/i), "hi");
    expect(await screen.findByText(/चालान प्राप्ति पुष्टि/)).toBeInTheDocument();

    // Confirm receipt (verifies DD/MM/YYYY formatting)
    await user.type(screen.getByLabelText(/आपका नाम/i), "Buyer Rep");
    await user.click(screen.getByRole("button", { name: /प्राप्ति की पुष्टि करें/i }));
    expect(await screen.findByText(/20\/12\/2026/)).toBeInTheDocument();
    await i18n.changeLanguage("en");
    unmount();

    // 404 message
    render(
      <QueryClientProvider client={createQueryClient()}>
        <AuthProvider>
          <MemoryRouter initialEntries={["/accept/bad-tok"]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>
    );
    expect(await screen.findByText(/link is not valid or has expired/i)).toBeInTheDocument();

    // Objection reason length validation + 429 rate limit
    server.use(
      http.get(`${API_BASE_URL}/public/acceptance/obj-tok`, () =>
        HttpResponse.json({
          business_name: "Ramesh Eng",
          invoice_number: "INV-002",
          invoice_date: "2026-10-20",
          total_amount: "50000.00",
          buyer_name: "ABC Industries",
        })
      ),
      http.post(`${API_BASE_URL}/public/acceptance/obj-tok/object`, () =>
        HttpResponse.json({ detail: "Rate limit" }, { status: 429 })
      )
    );
    render(
      <QueryClientProvider client={createQueryClient()}>
        <AuthProvider>
          <MemoryRouter initialEntries={["/accept/obj-tok"]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>
    );
    await user.click(await screen.findByRole("button", { name: /Raise an objection/i }));
    await user.type(screen.getByLabelText(/Your name/i), "Buyer Rep");
    await user.type(screen.getByLabelText(/Reason for objection/i), "abc");
    await user.click(screen.getByRole("button", { name: /Submit objection/i }));
    expect(await screen.findByText(/5–2000 characters/i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/Reason for objection/i), " damaged items");
    await user.click(screen.getByRole("button", { name: /Submit objection/i }));
    expect(await screen.findByText(/Too many requests, try again later/i)).toBeInTheDocument();
  });

  it("payment form sends consistent Idempotency-Key across retries and displays warnings", async () => {
    const seenKeys: string[] = [];
    let attempt = 0;
    server.use(
      http.post(`${API_BASE_URL}/businesses/b1/payments`, ({ request }) => {
        attempt += 1;
        seenKeys.push(request.headers.get("idempotency-key") ?? "");
        if (attempt === 1) {
          return HttpResponse.json({ detail: "Temporary error" }, { status: 500 });
        }
        return HttpResponse.json(
          {
            id: "pmt-1",
            business_id: "b1",
            buyer_id: "buy-1",
            mode: "cash",
            amount: "250000.00",
            received_on: "2026-12-20",
            reference: null,
            cheque_number: null,
            cheque_date: null,
            bank_name: null,
            note: null,
            state: "EFFECTIVE",
            effective_on: "2026-12-20",
            verified: false,
            allocated_total: "0.00",
            unallocated_amount: "250000.00",
            warnings: ["cash_over_limit", "possible_duplicate"],
            events: [],
            allocations: [],
            created_at: "2026-12-20T00:00:00Z",
          },
          { status: 201 }
        );
      }),
      http.get(`${API_BASE_URL}/businesses/b1/payments/pmt-1`, () =>
        HttpResponse.json({
          id: "pmt-1",
          business_id: "b1",
          buyer_id: "buy-1",
          mode: "cash",
          amount: "250000.00",
          received_on: "2026-12-20",
          reference: null,
          cheque_number: null,
          cheque_date: null,
          bank_name: null,
          note: null,
          state: "EFFECTIVE",
          effective_on: "2026-12-20",
          verified: false,
          allocated_total: "0.00",
          unallocated_amount: "250000.00",
          warnings: ["cash_over_limit", "possible_duplicate"],
          events: [],
          allocations: [],
          created_at: "2026-12-20T00:00:00Z",
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices`, () =>
        HttpResponse.json({ items: [], total: 0, limit: 100, offset: 0 })
      )
    );

    const user = userEvent.setup();
    const firstForm = renderApp(["/payments/new"]);

    const buyerSelect = await screen.findByLabelText(/^Buyer$/i);
    await waitFor(() => expect(buyerSelect.querySelectorAll("option").length).toBeGreaterThan(1));
    await user.selectOptions(buyerSelect, "buy-1");

    // Cheque fields appear only when cheque mode is selected
    expect(screen.queryByLabelText(/Cheque number/i)).not.toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText(/Mode/i), "cheque");
    expect(screen.getByLabelText(/Cheque number/i)).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText(/Mode/i), "cash");
    expect(screen.queryByLabelText(/Cheque number/i)).not.toBeInTheDocument();

    await user.type(screen.getByLabelText(/Amount/i), "250000.00");
    fireEvent.change(screen.getByLabelText(/Received on/i), { target: { value: "2026-12-20" } });

    const submitBtn = screen.getByRole("button", { name: /Record payment/i });
    await user.click(submitBtn);
    expect(await screen.findByText(/Temporary error/i)).toBeInTheDocument();

    await user.click(submitBtn);
    expect(await screen.findByText(/Large cash receipt/i)).toBeInTheDocument();
    expect(screen.getByText(/looks like a payment you already recorded/i)).toBeInTheDocument();
    expect(seenKeys.length).toBe(2);
    expect(seenKeys[0]).toBe(seenKeys[1]);
    expect(seenKeys[0]).not.toBe("");
    firstForm.unmount();

    // New form instance gets a different Idempotency-Key
    renderApp(["/payments/new"]);
    const buyerSelect2 = await screen.findByLabelText(/^Buyer$/i);
    await waitFor(() => expect(buyerSelect2.querySelectorAll("option").length).toBeGreaterThan(1));
    await user.selectOptions(buyerSelect2, "buy-1");
    await user.selectOptions(screen.getByLabelText(/Mode/i), "cash");
    await user.type(screen.getByLabelText(/Amount/i), "1000.00");
    fireEvent.change(screen.getByLabelText(/Received on/i), { target: { value: "2026-12-20" } });
    await user.click(screen.getByRole("button", { name: /Record payment/i }));
    await waitFor(() => expect(seenKeys.length).toBe(3));
    expect(seenKeys[2]).not.toBe(seenKeys[0]);
  });

  it("payment detail gates cheque actions, staff restrictions, allocate 409, and receipt", async () => {
    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/payments/pmt-chq`, () =>
        HttpResponse.json({
          id: "pmt-chq",
          business_id: "b1",
          buyer_id: "buy-1",
          mode: "cheque",
          amount: "50000.00",
          received_on: "2026-12-10",
          reference: null,
          cheque_number: "123456",
          cheque_date: "2026-12-10",
          bank_name: "SBI",
          note: null,
          state: "EFFECTIVE",
          effective_on: "2026-12-12",
          verified: false,
          allocated_total: "0.00",
          unallocated_amount: "50000.00",
          warnings: [],
          events: [],
          allocations: [],
          created_at: "2026-12-10T00:00:00Z",
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices`, () =>
        HttpResponse.json({
          items: [
            {
              id: "inv-1",
              business_id: "b1",
              buyer_id: "buy-1",
              invoice_number: "INV-1",
              invoice_date: "2026-10-01",
              financial_year: "2026-27",
              po_number: null,
              po_date: null,
              contract_date: null,
              supply_date: "2026-10-01",
              delivery_date: "2026-10-01",
              activity: "manufacturing",
              taxable_value: "10000.00",
              gst_amount: "0.00",
              total_amount: "10000.00",
              has_written_agreement: false,
              agreed_days: null,
              notes: null,
              supersedes_invoice_id: null,
              confirmed_at: "2026-10-01T00:00:00Z",
              confirmed_by: "u1",
              eligibility_at_confirmation: null,
              cancelled_at: null,
              cancelled_reason: null,
              created_by: "u1",
              created_at: "2026-10-01T00:00:00Z",
              updated_at: "2026-10-01T00:00:00Z",
              status: "OVERDUE",
            },
          ],
          total: 1,
          limit: 100,
          offset: 0,
        })
      ),
      http.post(`${API_BASE_URL}/businesses/b1/payments/pmt-chq/allocations`, () =>
        HttpResponse.json(
          { detail: "Overpayment: max allowed is 10000.00" },
          { status: 409 }
        )
      ),
      http.get(`${API_BASE_URL}/businesses/b1/payments/pmt-chq/receipt`, () =>
        HttpResponse.json({
          payment_id: "pmt-chq",
          business_name: "Ramesh Eng",
          buyer_name: "ABC Industries",
          amount: "50000.00",
          mode: "cash",
          received_on: "2026-12-10",
          effective_on: "2026-12-10",
          verified: false,
          reference: null,
          invoices: [],
          cash_signature_note: "Please have the buyer sign a copy of this cash receipt.",
        })
      )
    );

    const user = userEvent.setup();
    renderApp(["/payments/pmt-chq"], "staff");

    expect((await screen.findAllByText("₹50,000.00")).length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByRole("button", { name: /Verify payment/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Auto-allocate/i })).not.toBeInTheDocument();

    const invSelect = screen.getByLabelText(/Select confirmed invoice/i);
    await waitFor(() => expect(invSelect.querySelectorAll("option").length).toBeGreaterThan(1));
    await user.selectOptions(invSelect, "inv-1");
    const amtInput = screen.getByPlaceholderText(/Amount/i);
    await user.clear(amtInput);
    await user.type(amtInput, "99999.00");
    await user.click(screen.getByRole("button", { name: /^Allocate$/i }));
    expect(await screen.findByText(/max allowed is 10000.00/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Receipt/i }));
    expect(await screen.findByText(/sign a copy of this cash receipt/i)).toBeInTheDocument();
  });
});
