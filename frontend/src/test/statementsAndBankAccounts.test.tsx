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
      email: "user@example.com",
      full_name: "Test User",
      created_at: "2026-12-20T00:00:00Z",
      memberships: [
        { business_id: "b1", business_name: "Ramesh Eng", role: currentRole },
      ],
    })
  ),
  http.get(`${API_BASE_URL}/notifications`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
  ),
  http.get(`${API_BASE_URL}/businesses/b1`, () =>
    HttpResponse.json({
      id: "b1",
      name: "Ramesh Eng",
      udyam_number: "UDYAM-MH-01-0000123",
      udyam_date: "2024-01-01",
      enterprise_class: "micro",
      activity: "manufacturing",
      contact_email: "owner@example.com",
      contact_phone: "+919876543210",
      reminder_language: "en",
      created_at: "2026-12-20T00:00:00Z",
      role: currentRole,
    })
  ),
  http.get(`${API_BASE_URL}/businesses/b1/members`, () => HttpResponse.json([])),
  http.get(`${API_BASE_URL}/businesses/b1/buyers`, () =>
    HttpResponse.json({
      items: [
        {
          id: "buy-1",
          business_id: "b1",
          name: "Alpha Traders",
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
        },
      ],
      total: 1,
      limit: 100,
      offset: 0,
    })
  ),
  http.get(`${API_BASE_URL}/businesses/b1/bank-accounts`, () =>
    HttpResponse.json([
      {
        id: "ba-1",
        business_id: "b1",
        label: "HDFC Current",
        bank_name: "HDFC Bank",
        account_last4: "4321",
        created_at: "2026-12-20T00:00:00Z",
        archived_at: null,
      },
    ])
  ),
  http.get(`${API_BASE_URL}/businesses/b1/statements`, () =>
    HttpResponse.json([
      {
        id: "up-1",
        business_id: "b1",
        bank_account_id: "ba-1",
        document_id: null,
        file_sha256: "abc",
        filename: "dec.csv",
        period_from: null,
        period_to: null,
        rows_total: 2,
        rows_new: 2,
        rows_duplicate: 0,
        rows_warning: 0,
        mapping: { date: "Date", credit: "Credit" },
        file_purged_at: null,
        created_at: "2026-12-20T00:00:00Z",
      },
    ])
  ),
  http.get(`${API_BASE_URL}/businesses/b1/statements/up-1/rows`, () =>
    HttpResponse.json({
      items: [
        {
          id: "row-1",
          upload_id: "up-1",
          row_no: 1,
          txn_date: "2026-12-20",
          narration: "NEFT/ALPHA/<b>x</b>/<script>alert(1)</script>",
          debit: "0.00",
          credit: "50000.00",
          balance: null,
          reference: "UTR123",
          extracted_refs: [],
          state: "unmatched",
          matched_payment_id: null,
          suggestions: [
            {
              payment_id: "pay-1",
              score: 95,
              reasons: ["Reference match", "Exact amount"],
              ambiguous: true,
              buyer_name: "Alpha Traders",
              mode: "neft",
              amount: "50000.00",
              effective_or_received_on: "2026-12-20",
            },
            {
              payment_id: "pay-2",
              score: 90,
              reasons: ["Exact amount"],
              ambiguous: true,
              buyer_name: "Alpha Traders",
              mode: "neft",
              amount: "50000.00",
              effective_or_received_on: "2026-12-20",
            },
          ],
        },
        {
          id: "row-2",
          upload_id: "up-1",
          row_no: 2,
          txn_date: "2026-12-21",
          narration: "BANK CHARGES",
          debit: "150.00",
          credit: "0.00",
          balance: null,
          reference: null,
          extracted_refs: [],
          state: "unmatched",
          matched_payment_id: null,
          suggestions: [],
        },
      ],
      total: 2,
      limit: 50,
      offset: 0,
    })
  )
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

describe("Bank accounts and statements", () => {
  it("validates 4-digit account number on Settings -> Bank accounts", async () => {
    setStoredRefreshToken("rt-bank");
    let createdPayload: unknown = null;
    server.use(
      http.post(`${API_BASE_URL}/businesses/b1/bank-accounts`, async ({ request }) => {
        createdPayload = await request.json();
        return HttpResponse.json(
          {
            id: "ba-2",
            business_id: "b1",
            label: "ICICI",
            bank_name: "ICICI Bank",
            account_last4: "9876",
            created_at: "2026-12-20T00:00:00Z",
            archived_at: null,
          },
          { status: 201 }
        );
      })
    );

    const user = userEvent.setup();
    renderApp(["/settings"]);

    await user.click(await screen.findByRole("tab", { name: /Bank accounts/i }));
    expect(await screen.findByText(/HDFC Current/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Add bank account/i }));
    expect(screen.getByText(/never enter the full account number/i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/Account label/i), "ICICI");
    await user.type(screen.getByLabelText(/Last 4 digits/i), "12");
    await user.click(screen.getByRole("button", { name: /^Save$/i }));
    expect(createdPayload).toBeNull();

    const last4Input = screen.getByLabelText(/Last 4 digits/i);
    await user.clear(last4Input);
    await user.type(last4Input, "12345");
    expect(last4Input).toHaveValue("1234");
    await user.clear(last4Input);
    await user.type(last4Input, "9876");
    await user.click(screen.getByRole("button", { name: /^Save$/i }));

    await waitFor(() => {
      expect(createdPayload).toEqual({
        label: "ICICI",
        bank_name: null,
        account_last4: "9876",
      });
    });
  });

  it("blocks staff from /statements and hides nav link", async () => {
    currentRole = "staff";
    setStoredRefreshToken("rt-staff");
    renderApp(["/statements"]);

    expect(await screen.findByRole("heading", { name: /No access/i })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Statements/i })).not.toBeInTheDocument();
  });

  it("previews, imports, renders narration as text, shows ambiguous warning without auto-select, and matches", async () => {
    setStoredRefreshToken("rt-stmt");
    let matchedId: string | null = null;
    server.use(
      http.post(`${API_BASE_URL}/businesses/b1/statements/preview`, () =>
        HttpResponse.json({
          detected_mapping: { date: "Date", credit: "Credit" },
          warnings: ["Sample warning"],
          rows: [
            {
              row_no: 1,
              txn_date: "2026-12-20",
              narration: "NEFT/ALPHA",
              debit: "0.00",
              credit: "50000.00",
              balance: null,
              reference: "UTR123",
              extracted_refs: [],
            },
          ],
        })
      ),
      http.post(`${API_BASE_URL}/businesses/b1/statements/import`, () =>
        HttpResponse.json(
          { detail: "This statement file was already imported." },
          { status: 409 }
        )
      ),
      http.post(`${API_BASE_URL}/businesses/b1/statement-rows/row-1/match`, () => {
        return HttpResponse.json(
          { detail: "Amount mismatch with selected payment." },
          { status: 409 }
        );
      }),
      http.get(`${API_BASE_URL}/businesses/b1/statements/up-2/rows`, () =>
        HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
      )
    );

    const user = userEvent.setup();
    renderApp(["/statements"]);

    expect(
      await screen.findByText(/Only credits you match become part of your records/i)
    ).toBeInTheDocument();

    await screen.findByText(/4321/);
    await user.selectOptions(
      await screen.findByLabelText(/Select bank account/i),
      "ba-1"
    );

    // Import disabled until preview of same file
    const csvFile = new File(["Date,Credit\n2026-12-20,50000.00"], "jan.csv", {
      type: "text/csv",
    });
    const fileInput = screen.getByLabelText(/Choose CSV statement/i);
    await user.upload(fileInput, csvFile);
    expect(screen.getByRole("button", { name: /Import statement/i })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: /Preview/i }));
    expect(await screen.findByText(/Sample warning/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Import statement/i })).toBeEnabled();

    // Changing file disables Import again until re-previewed
    const csvFile2 = new File(["Date,Credit\n2026-12-21,1000.00"], "feb.csv", {
      type: "text/csv",
    });
    await user.upload(fileInput, csvFile2);
    expect(screen.getByRole("button", { name: /Import statement/i })).toBeDisabled();

    await user.upload(fileInput, csvFile);
    await user.click(screen.getByRole("button", { name: /Preview/i }));
    await screen.findByText(/Sample warning/i);

    // 409 same file already imported
    await user.click(screen.getByRole("button", { name: /Import statement/i }));
    expect(
      await screen.findByText(/This statement file was already imported/i)
    ).toBeInTheDocument();

    // Now allow import to succeed
    server.use(
      http.post(`${API_BASE_URL}/businesses/b1/statements/import`, () =>
        HttpResponse.json(
          {
            id: "up-2",
            business_id: "b1",
            bank_account_id: "ba-1",
            document_id: null,
            file_sha256: "def",
            filename: "jan.csv",
            period_from: null,
            period_to: null,
            rows_total: 1,
            rows_new: 1,
            rows_duplicate: 0,
            rows_warning: 0,
            mapping: {},
            file_purged_at: null,
            created_at: "2026-12-21T00:00:00Z",
          },
          { status: 201 }
        )
      )
    );
    await user.click(screen.getByRole("button", { name: /Import statement/i }));
    expect(await screen.findByText(/Imported: 1 new, 0 duplicate, 0 warnings/i)).toBeInTheDocument();

    // Select upload and verify rows, plain-text XSS + <b>x</b>, ambiguous warning, debit row
    await user.click(screen.getByRole("button", { name: /dec\.csv/i }));
    const narrationEl = await screen.findByText(/<script>alert\(1\)<\/script>/i);
    expect(narrationEl).toBeInTheDocument();
    expect(narrationEl.querySelector("b")).toBeNull();
    expect(screen.getByText(/not applicable/i)).toBeInTheDocument();
    expect(screen.getAllByText(/AMBIGUOUS/i).length).toBeGreaterThan(0);
    expect(
      screen.getByText(/Two payments look the same: check before matching/i)
    ).toBeInTheDocument();

    // Explicit click required to match -> first test 409 amount mismatch
    const matchButtons = screen.getAllByRole("button", { name: /Match this payment/i });
    expect(matchedId).toBeNull();
    await user.click(matchButtons[0]!);
    await user.click(await screen.findByRole("button", { name: /^Confirm$/i }));
    expect(await screen.findByText(/Amount mismatch with selected payment/i)).toBeInTheDocument();

    // Now test successful match
    server.use(
      http.post(`${API_BASE_URL}/businesses/b1/statement-rows/row-1/match`, () => {
        matchedId = "pay-1";
        return HttpResponse.json({ status: "matched" });
      })
    );
    await user.click(screen.getAllByRole("button", { name: /Match this payment/i })[0]!);
    await user.click(await screen.findByRole("button", { name: /^Confirm$/i }));
    await waitFor(() => expect(matchedId).toBe("pay-1"));
  });

  it("requires reason for purge and gates redact unmatched to owner with confirmation", async () => {
    setStoredRefreshToken("rt-stmt-ops");
    let purged = false;
    let redacted = false;
    server.use(
      http.delete(`${API_BASE_URL}/businesses/b1/statements/up-1/file`, () => {
        purged = true;
        return HttpResponse.json({ status: "purged" });
      }),
      http.post(`${API_BASE_URL}/businesses/b1/statements/up-1/redact-unmatched`, () => {
        redacted = true;
        return HttpResponse.json({ status: "redacted" });
      })
    );

    const user = userEvent.setup();
    const { unmount } = renderApp(["/statements"]);

    await user.click(await screen.findByRole("button", { name: /dec\.csv/i }));
    await user.click(await screen.findByRole("button", { name: /Delete the stored file/i }));
    // Submit without reason does not call API
    const purgeSubmitBtns = screen.getAllByRole("button", { name: /Delete the stored file/i });
    await user.click(purgeSubmitBtns[purgeSubmitBtns.length - 1]!);
    expect(purged).toBe(false);

    await user.type(screen.getByLabelText(/Reason/i), "Cleanup");
    await user.click(purgeSubmitBtns[purgeSubmitBtns.length - 1]!);
    await waitFor(() => expect(purged).toBe(true));

    // Owner sees redact unmatched + strong confirmation
    await user.click(screen.getByRole("button", { name: /Remove unmatched transactions' text/i }));
    expect(
      await screen.findByText(/permanently replaced with \[removed\]/i)
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Confirm$/i }));
    await waitFor(() => expect(redacted).toBe(true));

    // Accountant does not see redact unmatched
    unmount();
    currentRole = "accountant";
    renderApp(["/statements"]);
    await user.click(await screen.findByRole("button", { name: /dec\.csv/i }));
    expect(
      screen.queryByRole("button", { name: /Remove unmatched transactions' text/i })
    ).not.toBeInTheDocument();
  });
});
