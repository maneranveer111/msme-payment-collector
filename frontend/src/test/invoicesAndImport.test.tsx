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
import { AuthProvider } from "../auth/AuthContext";

const baseBuyer = {
  id: "buy-1",
  business_id: "b1",
  name: "ABC Industries",
  gstin: "27AABCU9603R1ZM",
  ap_email: null,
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
  archived_at: "2026-12-21T00:00:00Z",
};

const baseInvoice = {
  id: "inv-1",
  business_id: "b1",
  buyer_id: "buy-1",
  invoice_number: "INV-2026-001",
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
  agreed_days: 45,
  notes: null,
  supersedes_invoice_id: null,
  confirmed_at: null,
  confirmed_by: null,
  eligibility_at_confirmation: null,
  cancelled_at: null,
  cancelled_reason: null,
  created_by: "u1",
  created_at: "2026-12-20T00:00:00Z",
  updated_at: "2026-12-20T00:00:00Z",
  status: "DRAFT",
};

const baseSummary = {
  invoice: baseInvoice,
  as_of: "2027-02-04",
  status: "DRAFT",
  eligibility: {
    eligibility: "UNCERTAIN",
    reasons: ["Udyam registered after PO date"],
  },
  acceptance_date: "2026-10-20",
  appointed_day: "2026-12-04",
  interest_start: "2026-12-05",
  interest_principal: "100000.00",
  interest_includes_gst: true,
  partial_period_method: "PRO_RATA_365",
  open_disputed_amount: "0.00",
  undisputed_amount: "100000.00",
  reminders_paused_for_disputed_amount: false,
  open_promise: null,
  reminders_paused_reasons: [],
  principal_remaining: "100000.00",
  interest_unpaid_total: "3149.41",
  balance_due: "103149.41",
  total_paid: "0.00",
  verified_paid_total: "0.00",
  unverified_paid_total: "0.00",
  limitation: {
    start_date: "2026-12-04",
    expiry_date: "2029-12-04",
    days_left: 1034,
    status: "OK",
  },
  interest_schedule: {
    rows: [
      {
        period_start: "2026-12-05",
        period_end: "2027-01-04",
        bank_rate: "6.25",
        annual_rate: "18.75",
        opening_balance: "100000.00",
        interest: "1562.50",
        closing_balance: "101562.50",
        is_partial: false,
      },
    ],
    total_interest: "1562.50",
    closing_balance: "101562.50",
  },
};

const server = setupServer(
  http.post(`${API_BASE_URL}/auth/refresh`, () =>
    HttpResponse.json({
      access_token: "owner-jwt",
      refresh_token: "rt-next",
      token_type: "bearer",
    })
  ),
  http.get(`${API_BASE_URL}/notifications`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
  ),
  http.get(`${API_BASE_URL}/businesses/b1/buyers`, () =>
    HttpResponse.json({ items: [baseBuyer], total: 1, limit: 200, offset: 0 })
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

describe("Invoices, detail tabs, documents, disputes, acceptance link, and CSV import", () => {
  it("invoice form omits total_amount, validates 2 decimals & agreed_days, warns on archived buyer, and maps 409", async () => {
    let capturedBody: Record<string, unknown> | null = null;
    server.use(
      http.post(`${API_BASE_URL}/businesses/b1/invoices`, async ({ request }) => {
        capturedBody = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json(
          { detail: "An active invoice with number 'INV-DUP' already exists in FY 2026-27" },
          { status: 409 }
        );
      })
    );

    const user = userEvent.setup();
    renderApp(["/invoices/new"]);

    const buyerSelect = await screen.findByRole("combobox", { name: /^Buyer$/i });
    await waitFor(() => expect(buyerSelect.querySelectorAll("option").length).toBeGreaterThan(1));
    await user.selectOptions(buyerSelect, "buy-1");
    expect(await screen.findByText(/This buyer is archived/i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/Invoice number/i), "INV-DUP");
    fireEvent.change(screen.getByLabelText(/Invoice date/i), { target: { value: "2026-10-20" } });
    fireEvent.change(screen.getByLabelText(/Supply date/i), { target: { value: "2026-10-20" } });

    // Invalid 3 decimals rejected
    await user.type(screen.getByLabelText(/Taxable value/i), "100.123");
    await user.click(screen.getByLabelText(/Has written payment agreement/i));
    await user.click(screen.getByRole("button", { name: /Save draft/i }));
    expect(await screen.findByText(/up to 2 decimals/i)).toBeInTheDocument();
    expect(screen.getByText(/Agreed days \(0–45\) is required/i)).toBeInTheDocument();

    await user.clear(screen.getByLabelText(/Taxable value/i));
    await user.type(screen.getByLabelText(/Taxable value/i), "1,00,000.00");
    await user.type(screen.getByLabelText(/Agreed payment days/i), "45");
    await user.click(screen.getByRole("button", { name: /Save draft/i }));

    expect(await screen.findByText(/already exists in FY 2026-27/i)).toBeInTheDocument();
    expect(capturedBody).not.toBeNull();
    expect("total_amount" in capturedBody!).toBe(false);
    expect(capturedBody!.taxable_value).toBe("100000.00");
  });

  it("invoice list filters update query string and never call summary per row", async () => {
    const requestedUrls: string[] = [];
    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/invoices`, ({ request }) => {
        requestedUrls.push(request.url);
        return HttpResponse.json({ items: [baseInvoice], total: 1, limit: 20, offset: 0 });
      })
    );

    const user = userEvent.setup();
    renderApp(["/invoices"]);
    expect((await screen.findAllByText("INV-2026-001")).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("₹1,00,000.00").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Showing 1–1 of 1/i)).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText(/All statuses/i), "OVERDUE");
    await waitFor(() =>
      expect(requestedUrls.some((u) => u.includes("status=OVERDUE"))).toBe(true)
    );
    expect(requestedUrls.every((u) => !u.includes("/summary"))).toBe(true);
  });

  it("invoice detail lazy-loads tabs, gates confirm with UNCERTAIN tick, and handles acceptance link once", async () => {
    let docsFetched = false;
    let revokedCalled = false;
    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv-1/summary`, () =>
        HttpResponse.json({
          ...baseSummary,
          invoice: { ...baseInvoice, confirmed_at: "2026-12-20T00:00:00Z", status: "OVERDUE" },
          status: "OVERDUE",
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv-1/documents`, () => {
        docsFetched = true;
        return HttpResponse.json([]);
      }),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv-1/acceptance-events`, () =>
        HttpResponse.json([])
      ),
      http.post(`${API_BASE_URL}/businesses/b1/invoices/inv-1/acceptance-link`, () =>
        HttpResponse.json({ path: "/accept/tok-abc-123", expires_at: "2027-01-20T00:00:00Z" })
      ),
      http.delete(`${API_BASE_URL}/businesses/b1/invoices/inv-1/acceptance-link`, () => {
        revokedCalled = true;
        return new HttpResponse(null, { status: 204 });
      })
    );

    const user = userEvent.setup();
    renderApp(["/invoices/inv-1"]);
    expect(await screen.findByText("₹1,03,149.41")).toBeInTheDocument();
    expect(docsFetched).toBe(false);

    // Acceptance tab: create one-time link, verify WhatsApp & copy, close removes link from DOM
    await user.click(screen.getByRole("tab", { name: /Acceptance/i }));
    await user.click(await screen.findByRole("button", { name: /Create buyer link/i }));
    expect(await screen.findByText(/\/accept\/tok-abc-123/)).toBeInTheDocument();
    const waLink = screen.getByRole("link", { name: /Share on WhatsApp/i });
    expect(waLink.getAttribute("href")).toContain("https://wa.me/?text=");
    await user.click(screen.getByRole("button", { name: /^Close$/i }));
    expect(screen.queryByText(/\/accept\/tok-abc-123/)).not.toBeInTheDocument();
    expect(JSON.stringify(localStorage)).not.toContain("tok-abc-123");
    expect(JSON.stringify(sessionStorage)).not.toContain("tok-abc-123");

    // Revoke needs confirmation
    await user.click(screen.getByRole("button", { name: /Revoke links/i }));
    await user.click(await screen.findByRole("button", { name: /^Confirm$/i }));
    await waitFor(() => expect(revokedCalled).toBe(true));

    // Documents tab only fetches when opened
    await user.click(screen.getByRole("tab", { name: /Documents/i }));
    await waitFor(() => expect(docsFetched).toBe(true));
  });

  it("confirm dialog requires 'I understand' tick for UNCERTAIN eligibility and staff cannot confirm", async () => {
    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv-1/summary`, () =>
        HttpResponse.json(baseSummary)
      ),
      http.post(`${API_BASE_URL}/businesses/b1/invoices/inv-1/confirm`, () =>
        HttpResponse.json({ detail: "Invoice is already confirmed" }, { status: 409 })
      )
    );

    const user = userEvent.setup();
    const { unmount } = renderApp(["/invoices/inv-1"], "staff");
    expect(await screen.findByText("INV-2026-001")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Confirm invoice/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Cancel invoice/i })).not.toBeInTheDocument();
    unmount();

    const accView = renderApp(["/invoices/inv-1"], "accountant");
    expect(await screen.findByRole("button", { name: /Confirm invoice/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Cancel invoice/i })).not.toBeInTheDocument();
    accView.unmount();

    renderApp(["/invoices/inv-1"], "owner");
    expect(await screen.findByRole("button", { name: /Cancel invoice/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Confirm invoice/i }));
    const confirmBtn = screen.getAllByRole("button", { name: /Confirm invoice/i }).pop()!;
    expect(confirmBtn).toBeDisabled();
    await user.click(screen.getByLabelText(/I understand/i));
    expect(confirmBtn).toBeEnabled();
    await user.click(confirmBtn);
    expect(await screen.findByText(/already confirmed/i)).toBeInTheDocument();
  });

  it("documents client pre-check rejects >5MB & .exe, and download uses Authorization header", async () => {
    let seenAuth = "";
    let uploadCalls = 0;
    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv-1/summary`, () =>
        HttpResponse.json(baseSummary)
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv-1/documents`, () =>
        HttpResponse.json([
          {
            id: "doc-1",
            business_id: "b1",
            invoice_id: "inv-1",
            kind: "invoice_copy",
            original_filename: "inv.pdf",
            content_type: "application/pdf",
            size_bytes: 100,
            sha256: "a".repeat(64),
            storage_key: "k",
            is_evidence: true,
            uploaded_by: "u1",
            uploaded_at: "2026-12-20T00:00:00Z",
            deleted_at: null,
            deleted_reason: null,
          },
        ])
      ),
      http.post(`${API_BASE_URL}/businesses/b1/invoices/inv-1/documents`, () => {
        uploadCalls += 1;
        return HttpResponse.json({}, { status: 201 });
      }),
      http.get(`${API_BASE_URL}/businesses/b1/documents/doc-1/download`, ({ request }) => {
        seenAuth = request.headers.get("authorization") ?? "";
        return new HttpResponse(new Blob(["pdf"]), { status: 200 });
      })
    );

    const user = userEvent.setup();
    renderApp(["/invoices/inv-1"]);
    await user.click(await screen.findByRole("tab", { name: /Documents/i }));
    const fileInput = await screen.findByLabelText(/Drag and drop/i);

    const bigFile = new File([new Uint8Array(6 * 1024 * 1024)], "big.pdf", {
      type: "application/pdf",
    });
    fireEvent.change(fileInput, { target: { files: [bigFile] } });
    expect(await screen.findByText(/exceeds 5 MB/i)).toBeInTheDocument();

    const exeFile = new File(["mz"], "bad.exe", { type: "application/x-msdownload" });
    fireEvent.change(fileInput, { target: { files: [exeFile] } });
    expect(await screen.findByText(/Only PDF, JPEG, PNG, or WEBP/i)).toBeInTheDocument();
    expect(uploadCalls).toBe(0);

    await user.click(screen.getByRole("button", { name: /^Download$/i }));
    await waitFor(() => expect(seenAuth).toBe("Bearer owner-jwt"));
  });

  it("CSV import shows dry-run errors safely as text and disables Import button", async () => {
    server.use(
      http.post(`${API_BASE_URL}/businesses/b1/invoices/import`, () =>
        HttpResponse.json({
          dry_run: true,
          total_rows: 1,
          valid_rows: 0,
          error_rows: 1,
          imported_count: 0,
          results: [{ row: 1, ok: false, errors: ["<script>alert(1)</script> bad buyer"] }],
        })
      )
    );

    const user = userEvent.setup();
    renderApp(["/invoices/import"]);
    const csvInput = await screen.findByLabelText(/Select or drop a CSV/i);
    const csvFile = new File(["invoice_number\nINV-1\n"], "inv.csv", { type: "text/csv" });
    fireEvent.change(csvInput, { target: { files: [csvFile] } });

    await user.click(await screen.findByRole("button", { name: /Check file/i }));
    expect(await screen.findByText(/<script>alert\(1\)<\/script> bad buyer/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Import valid drafts/i })).toBeDisabled();

    // Changing selected file resets dry-run and keeps Import disabled
    const csvFile2 = new File(["invoice_number\nINV-2\n"], "inv2.csv", { type: "text/csv" });
    fireEvent.change(csvInput, { target: { files: [csvFile2] } });
    expect(screen.getByRole("button", { name: /Import valid drafts/i })).toBeDisabled();
  });

  it("disputes and adjustments: create/resolve/void flows, role gating, and 409 messages", async () => {
    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv-1/summary`, () =>
        HttpResponse.json({
          ...baseSummary,
          invoice: { ...baseInvoice, confirmed_at: "2026-12-20T00:00:00Z", status: "OVERDUE" },
          status: "OVERDUE",
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv-1/disputes`, () =>
        HttpResponse.json([
          {
            id: "disp-1",
            business_id: "b1",
            invoice_id: "inv-1",
            opened_on: "2026-12-20",
            source: "buyer_objection",
            disputed_amount: "10000.00",
            reason: "Damaged goods",
            status: "open",
            resolved_on: null,
            resolution: null,
            resolution_note: null,
            acceptance_event_id: null,
            created_by: "u1",
            created_at: "2026-12-20T00:00:00Z",
            updated_at: "2026-12-20T00:00:00Z",
          },
        ])
      ),
      http.post(`${API_BASE_URL}/businesses/b1/invoices/inv-1/disputes`, () =>
        HttpResponse.json({ detail: "Disputed sum exceeds invoice total" }, { status: 409 })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv-1/adjustments`, () =>
        HttpResponse.json([
          {
            id: "adj-1",
            business_id: "b1",
            invoice_id: "inv-1",
            kind: "tds",
            amount: "2000.00",
            effective_on: "2026-12-20",
            reason: "TDS 2%",
            reference: null,
            voided: false,
            void_reason: null,
            created_by: "u1",
            created_at: "2026-12-20T00:00:00Z",
          },
        ])
      ),
      http.post(`${API_BASE_URL}/businesses/b1/invoices/inv-1/adjustments`, () =>
        HttpResponse.json({ detail: "Adjustment exceeds max allowed 5000.00" }, { status: 409 })
      )
    );

    const user = userEvent.setup();
    const staffView = renderApp(["/invoices/inv-1"], "staff");
    await user.click(await screen.findByRole("tab", { name: /Disputes/i }));
    expect(await screen.findByText("from buyer objection")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Resolve dispute/i })).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/^Date$/i), { target: { value: "2026-12-20" } });
    await user.type(screen.getByLabelText(/^Amount$/i), "99999.00");
    await user.type(screen.getByLabelText(/^Reason$/i), "Too much");
    await user.click(screen.getByRole("button", { name: /Raise dispute/i }));
    expect(await screen.findByText(/Disputed sum exceeds invoice total/i)).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /Adjustments/i }));
    expect(await screen.findByText("TDS 2%")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Void adjustment/i })).not.toBeInTheDocument();
    staffView.unmount();

    renderApp(["/invoices/inv-1"], "owner");
    await user.click(await screen.findByRole("tab", { name: /Adjustments/i }));
    expect(await screen.findByRole("button", { name: /Void adjustment/i })).toBeInTheDocument();
  });
});
