import { QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import {
  API_BASE_URL,
  setAccessToken,
  setStoredActiveBusinessId,
  setStoredRefreshToken,
} from "../api/client";
import { createQueryClient } from "../api/hooks";
import { AuthProvider } from "../auth/AuthContext";
import { DateInput } from "../components/ui/DateInput";
import { InvoiceDetailPage } from "../pages/InvoiceDetailPage";

const server = setupServer();

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  vi.useRealTimers();
  server.resetHandlers();
  setAccessToken(null);
  setStoredRefreshToken(null);
  setStoredActiveBusinessId(null);
});
afterAll(() => server.close());

function makeSummaryPayload(asOf: string, balanceDue: string) {
  return {
    invoice: {
      id: "inv1",
      business_id: "b1",
      buyer_id: "buy1",
      buyer_name: "ABC Steels",
      invoice_number: "INV-001",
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
      confirmed_at: "2026-10-20T10:00:00Z",
      confirmed_by: "u1",
      cancelled_at: null,
      cancelled_reason: null,
      created_at: "2026-10-20T10:00:00Z",
      updated_at: "2026-10-20T10:00:00Z",
    },
    as_of: asOf,
    acceptance_date: "2026-10-20",
    appointed_day: "2026-12-04",
    interest_start_date: "2026-12-05",
    status: "OVERDUE",
    eligibility: { status: "ELIGIBLE", reasons: [] },
    gst_interest_included: false,
    principal_remaining: "100000.00",
    interest_charged_total: "3149.41",
    interest_paid_total: "0.00",
    interest_unpaid_total: "3149.41",
    balance_due: balanceDue,
    open_dispute_amount: "0.00",
    undisputed_amount: balanceDue,
    interest_working: [],
    interest_schedule: { rows: [], total_interest: "3149.41", closing_balance: balanceDue },
  };
}

function renderInvoiceDetail() {
  setStoredRefreshToken("rt-1");
  setStoredActiveBusinessId("b1");
  const qc = createQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter initialEntries={["/invoices/inv1"]}>
          <Routes>
            <Route path="/invoices/:invoiceId" element={<InvoiceDetailPage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

describe("DateInput and InvoiceDetailPage as-of debouncing", () => {
  it("ignores partial years (0001, 0015, 0201) and commits 2027-02-15 once after 600ms typing debounce", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const summaryCalls: string[] = [];

    server.use(
      http.post(`${API_BASE_URL}/auth/refresh`, () =>
        HttpResponse.json({
          access_token: "jwt-1",
          refresh_token: "rt-2",
          token_type: "bearer",
        })
      ),
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({
          id: "u1",
          email: "owner@example.com",
          full_name: "Owner",
          created_at: "2026-10-20T00:00:00Z",
          memberships: [{ business_id: "b1", business_name: "Biz", role: "owner" }],
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv1/summary`, ({ request }) => {
        const asOf = new URL(request.url).searchParams.get("as_of") ?? "";
        summaryCalls.push(asOf);
        return HttpResponse.json(makeSummaryPayload(asOf, "103149.41"));
      })
    );

    renderInvoiceDetail();

    const input = await screen.findByLabelText(/As of date/i);
    const initialCalls = summaryCalls.length;
    expect(initialCalls).toBe(1);

    // Simulate typing "15022027" digit-by-digit where browser emits partial year states
    const partials = ["0001-02-15", "0015-02-15", "0201-02-15", "2027-02-15"];
    for (const val of partials) {
      fireEvent.keyDown(input, { key: "1" });
      fireEvent.change(input, { target: { value: val } });
    }

    // Before 600ms: no new request yet
    await act(async () => {
      await vi.advanceTimersByTimeAsync(400);
    });
    expect(summaryCalls.length).toBe(initialCalls);

    // After 600ms: exactly ONE request with as_of=2027-02-15
    await act(async () => {
      await vi.advanceTimersByTimeAsync(250);
    });
    expect(summaryCalls.length).toBe(initialCalls + 1);
    expect(summaryCalls[summaryCalls.length - 1]).toBe("2027-02-15");
  });

  it("rejects invalid dates (2027-02-31) and reverts on blur with localized hint", () => {
    const onChange = vi.fn();
    render(
      <label>
        As of date
        <DateInput value="2026-12-20" onChange={onChange} />
      </label>
    );

    const input = screen.getByLabelText(/As of date/i) as HTMLInputElement;
    fireEvent.keyDown(input, { key: "3" });
    fireEvent.change(input, { target: { value: "2027-02-31" } });
    expect(onChange).not.toHaveBeenCalled();

    fireEvent.blur(input);
    expect(onChange).not.toHaveBeenCalled();
    expect(input.value).toBe("2026-12-20");
    expect(screen.getByText(/Enter a complete date/i)).toBeInTheDocument();
  });

  it("commits picker single change after 150ms and commits immediately on blur and Enter", () => {
    vi.useFakeTimers();
    const onChange = vi.fn();
    render(
      <label>
        As of date
        <DateInput value="2026-12-20" onChange={onChange} />
      </label>
    );
    const input = screen.getByLabelText(/As of date/i);

    // Single change event without keydown (native picker) -> 150ms
    fireEvent.change(input, { target: { value: "2027-01-15" } });
    expect(onChange).not.toHaveBeenCalled();
    act(() => {
      vi.advanceTimersByTime(160);
    });
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenLastCalledWith("2027-01-15");

    // Enter commits immediately
    fireEvent.keyDown(input, { key: "2" });
    fireEvent.change(input, { target: { value: "2027-02-04" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onChange).toHaveBeenCalledTimes(2);
    expect(onChange).toHaveBeenLastCalledWith("2027-02-04");

    // Blur commits immediately
    fireEvent.keyDown(input, { key: "3" });
    fireEvent.change(input, { target: { value: "2027-03-10" } });
    fireEvent.blur(input);
    expect(onChange).toHaveBeenCalledTimes(3);
    expect(onChange).toHaveBeenLastCalledWith("2027-03-10");
  });

  it("keeps previous summary cards visible with Updating indicator while refetching", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let resolveDelayed: ((res: Response) => void) | null = null;

    server.use(
      http.post(`${API_BASE_URL}/auth/refresh`, () =>
        HttpResponse.json({
          access_token: "jwt-1",
          refresh_token: "rt-2",
          token_type: "bearer",
        })
      ),
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({
          id: "u1",
          email: "owner@example.com",
          full_name: "Owner",
          created_at: "2026-10-20T00:00:00Z",
          memberships: [{ business_id: "b1", business_name: "Biz", role: "owner" }],
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/invoices/inv1/summary`, ({ request }) => {
        const asOf = new URL(request.url).searchParams.get("as_of") ?? "";
        if (asOf === "2027-02-15") {
          return new Promise<Response>((resolve) => {
            resolveDelayed = resolve;
          });
        }
        return HttpResponse.json(makeSummaryPayload(asOf, "103149.41"));
      })
    );

    renderInvoiceDetail();

    expect((await screen.findAllByText(/1,03,149\.41/)).length).toBeGreaterThan(0);
    const input = screen.getByLabelText(/As of date/i);

    fireEvent.change(input, { target: { value: "2027-02-15" } });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(160);
    });

    // Previous card value stays visible while refetching + Updating indicator appears
    expect(screen.getAllByText(/1,03,149\.41/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Updating\.\.\./i)).toBeInTheDocument();

    // Resolve delayed response with new balance
    await act(async () => {
      resolveDelayed?.(HttpResponse.json(makeSummaryPayload("2027-02-15", "105000.00")));
    });
    expect((await screen.findAllByText(/1,05,000\.00/)).length).toBeGreaterThan(0);
  });
});
