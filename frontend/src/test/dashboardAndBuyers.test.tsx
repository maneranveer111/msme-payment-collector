import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";

import { AppRoutes } from "../App";
import { API_BASE_URL, setStoredRefreshToken } from "../api/client";
import { createQueryClient } from "../api/hooks";
import { AuthProvider } from "../auth/AuthContext";

const server = setupServer(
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
      created_at: "2026-12-20T00:00:00Z",
      memberships: [
        { business_id: "b1", business_name: "Ramesh Eng", role: "owner" },
      ],
    })
  ),
  http.get(`${API_BASE_URL}/notifications`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
  )
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

function renderApp(initialEntries: string[]) {
  setStoredRefreshToken("rt-owner");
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

describe("dashboard and buyers pages", () => {
  it("renders dashboard sections using exact server-formatted strings and truncated notice", async () => {
    server.use(
      http.get(`${API_BASE_URL}/businesses/b1/dashboard`, () =>
        HttpResponse.json({
          as_of: "2027-02-04",
          truncated: true,
          totals: {
            principal_outstanding: "100000.00",
            interest_unpaid: "3149.41",
            balance_due: "103149.41",
            overdue_amount: "103149.41",
            due_next_7_days: "0.00",
            due_next_30_days: "0.00",
          },
          ageing_buckets: [
            { bucket: "NOT_DUE", amount: "0.00", count: 0 },
            { bucket: "D1_30", amount: "0.00", count: 0 },
            { bucket: "D31_60", amount: "0.00", count: 0 },
            { bucket: "D61_90", amount: "103149.41", count: 1 },
            { bucket: "D90_PLUS", amount: "0.00", count: 0 },
          ],
          received_last_30_days: {
            verified: "25000.00",
            unverified: "5000.00",
            total: "30000.00",
          },
          pending_realisation: { count: 1, amount: "15000.00" },
          open_disputes: { count: 1, amount: "10000.00" },
          promises_due_next_7_days: 1,
          missed_promises: 2,
          limitation_warnings: [
            {
              invoice_id: "inv-1",
              invoice_number: "INV-2026-001",
              buyer_name: "ABC Industries",
              expiry_date: "2027-03-01",
              days_left: 25,
              status: "WARN_30",
              balance_due: "103149.41",
            },
          ],
          buyers: [
            {
              buyer_id: "buy-1",
              buyer_name: "ABC Industries",
              pending: "103149.41",
              overdue: "103149.41",
              oldest_days_overdue: 62,
              average_actual_delay: "20.0",
              delay_sample_count: 3,
              relationship_sensitive: true,
            },
          ],
          expected_incoming_next_30_days: "50000.00",
          excluded_unknown_delay_amount: "12000.00",
        })
      )
    );

    renderApp(["/dashboard"]);
    expect(await screen.findByText(/first 1,000 active invoices/i)).toBeInTheDocument();
    expect(screen.getAllByText("₹1,03,149.41").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("₹3,149.41")).toBeInTheDocument();
    expect(screen.getByText("₹15,000.00")).toBeInTheDocument();
    expect(screen.getByText("₹50,000.00")).toBeInTheDocument();
    expect(screen.getByText("₹12,000.00")).toBeInTheDocument();
    expect(screen.getByText("WARN_30")).toBeInTheDocument();
    expect(screen.getByText("Sensitive")).toBeInTheDocument();
    expect(screen.getByText(/Not legal advice/i)).toBeInTheDocument();
  });

  it("renders dashboard empty state with Add your first buyer CTA", async () => {
    server.use(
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

    renderApp(["/dashboard"]);
    expect(await screen.findByRole("link", { name: /Add your first buyer/i })).toBeInTheDocument();
  });

  it("validates GSTIN, maps 409 to field error, and archives with confirmation", async () => {
    let archivedCalled = false;
    server.use(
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
              reminders_opted_out: true,
              opted_out_at: "2026-12-10T00:00:00Z",
              notes: null,
              created_at: "2026-12-20T00:00:00Z",
              updated_at: "2026-12-20T00:00:00Z",
              archived_at: null,
            },
          ],
          total: 1,
          limit: 20,
          offset: 0,
        })
      ),
      http.post(`${API_BASE_URL}/businesses/b1/buyers`, () =>
        HttpResponse.json(
          { detail: "Buyer with this GSTIN already exists in this business" },
          { status: 409 }
        )
      ),
      http.delete(`${API_BASE_URL}/businesses/b1/buyers/buy-1`, () => {
        archivedCalled = true;
        return new HttpResponse(null, { status: 204 });
      })
    );

    const user = userEvent.setup();
    renderApp(["/buyers"]);
    expect(await screen.findByText(/Opted out of reminders/i)).toBeInTheDocument();

    // Open Add buyer dialog and test invalid GSTIN + 409 field mapping
    await user.click(screen.getByRole("button", { name: /Add buyer/i }));
    const dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText(/Buyer name/i), "Dup Buyer");
    await user.type(within(dialog).getByLabelText(/GSTIN/i), "BADGSTIN");
    await user.click(within(dialog).getByRole("button", { name: /Save buyer/i }));
    expect(await screen.findByText(/Enter a valid 15-character GSTIN/i)).toBeInTheDocument();

    await user.clear(within(dialog).getByLabelText(/GSTIN/i));
    await user.type(within(dialog).getByLabelText(/GSTIN/i), "27AABCU9603R1ZM");
    await user.click(within(dialog).getByRole("button", { name: /Save buyer/i }));
    expect(
      await screen.findByText(/Buyer with this GSTIN already exists/i)
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Cancel/i }));

    // Archive confirmation
    await user.click(screen.getByRole("button", { name: /^Archive$/i }));
    expect(await screen.findByText(/Archive buyer\?/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Yes, archive/i }));
    expect(archivedCalled).toBe(true);
  });
});
