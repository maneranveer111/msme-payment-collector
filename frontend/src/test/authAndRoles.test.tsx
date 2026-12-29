import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "../App";
import {
  API_BASE_URL,
  getAccessToken,
  getStoredRefreshToken,
  setAccessToken,
  setStoredRefreshToken,
} from "../api/client";
import { createQueryClient } from "../api/hooks";
import { AuthProvider } from "../auth/AuthContext";

const server = setupServer(
  http.get(`${API_BASE_URL}/notifications`, () =>
    HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 })
  )
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  vi.useRealTimers();
  server.resetHandlers();
  setAccessToken(null);
  setStoredRefreshToken(null);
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

describe("auth guards, login, session restore, and role gating", () => {
  it("redirects unauthenticated user on protected route to /login and validates login form", async () => {
    const user = userEvent.setup();
    renderApp(["/dashboard"]);

    expect(await screen.findByRole("heading", { name: /Sign in/i })).toBeInTheDocument();

    await user.type(screen.getByLabelText(/Email address/i), "bad-email");
    await user.type(screen.getByLabelText(/Password/i), "short");
    await user.click(screen.getByRole("button", { name: /Sign in/i }));

    expect(await screen.findByText(/Enter a valid email address/i)).toBeInTheDocument();
    expect(screen.getByText(/at least 10 characters/i)).toBeInTheDocument();
  });

  it("shows loading screen during refresh restore and redirects user without business to /onboarding", async () => {
    setStoredRefreshToken("rt-valid");
    server.use(
      http.post(`${API_BASE_URL}/auth/refresh`, async () => {
        await new Promise((r) => setTimeout(r, 40));
        return HttpResponse.json({
          access_token: "restored-jwt",
          refresh_token: "rt-2",
          token_type: "bearer",
        });
      }),
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({
          id: "u1",
          email: "owner@example.com",
          full_name: "Owner",
          created_at: "2026-12-20T00:00:00Z",
          memberships: [],
        })
      )
    );

    renderApp(["/dashboard"]);
    expect(screen.getByText(/Loading/i)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /Sign in/i })).not.toBeInTheDocument();

    expect(
      await screen.findByRole("heading", { name: /Set up your business/i })
    ).toBeInTheDocument();
  });

  it("gates archive button and member management by role (staff/accountant vs owner)", async () => {
    setStoredRefreshToken("rt-staff");
    server.use(
      http.post(`${API_BASE_URL}/auth/refresh`, () =>
        HttpResponse.json({
          access_token: "staff-jwt",
          refresh_token: "rt-staff-2",
          token_type: "bearer",
        })
      ),
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({
          id: "u2",
          email: "staff@example.com",
          full_name: "Staff",
          created_at: "2026-12-20T00:00:00Z",
          memberships: [
            { business_id: "b1", business_name: "Ramesh Eng", role: "staff" },
          ],
        })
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
          limit: 20,
          offset: 0,
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1`, () =>
        HttpResponse.json({
          id: "b1",
          name: "Ramesh Eng",
          udyam_number: "UDYAM-MH-01-0000123",
          udyam_date: "2024-01-01",
          enterprise_class: "micro",
          activity: "manufacturing",
          contact_email: null,
          contact_phone: null,
          reminder_language: "en",
          created_at: "2026-12-20T00:00:00Z",
          role: "staff",
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/members`, () =>
        HttpResponse.json([
          {
            user_id: "u1",
            email: "owner@example.com",
            full_name: "Owner",
            role: "owner",
            created_at: "2026-12-20T00:00:00Z",
          },
        ])
      )
    );

    const user = userEvent.setup();
    renderApp(["/buyers"]);
    expect(await screen.findByText("ABC Industries")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Archive$/i })).not.toBeInTheDocument();

    await user.click(screen.getAllByRole("link", { name: /Settings/i })[0]!);
    await user.click(await screen.findByRole("tab", { name: /Members/i }));
    await waitFor(() => {
      expect(screen.getByText("owner@example.com")).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /Add member/i })).not.toBeInTheDocument();
  });

  it("shows waking screen on 503 during app-start restore, keeps token, and recovers on retry", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    setStoredRefreshToken("rt-cold");
    let attempts = 0;

    server.use(
      http.post(`${API_BASE_URL}/auth/refresh`, () => {
        attempts += 1;
        if (attempts === 1) {
          return HttpResponse.json({ detail: "Waking" }, { status: 503 });
        }
        return HttpResponse.json({
          access_token: "warm-jwt",
          refresh_token: "rt-warm",
          token_type: "bearer",
        });
      }),
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({
          id: "u1",
          email: "owner@example.com",
          full_name: "Owner",
          created_at: "2026-12-20T00:00:00Z",
          memberships: [],
        })
      )
    );

    renderApp(["/dashboard"]);
    expect(
      await screen.findByText(/The server is waking up/i)
    ).toBeInTheDocument();
    expect(getStoredRefreshToken()).toBe("rt-cold");
    expect(screen.queryByRole("heading", { name: /Sign in/i })).not.toBeInTheDocument();

    await vi.advanceTimersByTimeAsync(5_100);
    expect(
      await screen.findByRole("heading", { name: /Set up your business/i })
    ).toBeInTheDocument();
    expect(getStoredRefreshToken()).toBe("rt-warm");
  });

  it("shows invite code input only when invite_required is true and maps 403", async () => {
    server.use(
      http.get(`${API_BASE_URL}/auth/registration-info`, () =>
        HttpResponse.json({ mode: "invite", invite_required: true })
      ),
      http.post(`${API_BASE_URL}/auth/register`, () =>
        HttpResponse.json(
          { detail: "Registration is by invitation only" },
          { status: 403 }
        )
      )
    );

    const user = userEvent.setup();
    renderApp(["/register"]);

    const inviteInput = await screen.findByLabelText(/Invite code/i);
    await user.type(screen.getByLabelText(/Full name/i), "Test Owner");
    await user.type(screen.getByLabelText(/Email address/i), "owner@test.com");
    await user.type(screen.getByLabelText(/^Password$/i), "StrongPass123!");
    await user.type(inviteInput, "wrong-invite-code");
    await user.click(screen.getByRole("button", { name: /Create account/i }));

    expect(
      await screen.findByText(/Registration is by invitation only/i)
    ).toBeInTheDocument();
  });

  it("allows changing password in Settings Account tab and updates tokens", async () => {
    setStoredRefreshToken("rt-owner");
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
          created_at: "2026-12-20T00:00:00Z",
          memberships: [
            { business_id: "b1", business_name: "Ramesh Eng", role: "owner" },
          ],
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1`, () =>
        HttpResponse.json({
          id: "b1",
          name: "Ramesh Eng",
          udyam_number: "UDYAM-MH-01-0000123",
          udyam_date: "2024-01-01",
          enterprise_class: "micro",
          activity: "manufacturing",
          contact_email: null,
          contact_phone: null,
          reminder_language: "en",
          created_at: "2026-12-20T00:00:00Z",
          role: "owner",
        })
      ),
      http.get(`${API_BASE_URL}/businesses/b1/members`, () => HttpResponse.json([])),
      http.post(`${API_BASE_URL}/auth/change-password`, () =>
        HttpResponse.json({
          access_token: "pw-changed-jwt",
          refresh_token: "rt-pw-changed",
          token_type: "bearer",
        })
      )
    );

    const user = userEvent.setup();
    renderApp(["/settings"]);

    await user.click(
      await screen.findByRole("tab", { name: /^Account$/i }, { timeout: 5000 })
    );
    await user.type(await screen.findByLabelText(/Current password/i), "OldPassword123!");
    await user.type(screen.getByLabelText(/^New password$/i), "BrandNewPass123!");
    await user.type(screen.getByLabelText(/Confirm new password/i), "BrandNewPass123!");
    await user.click(screen.getByRole("button", { name: /Update password/i }));

    expect(
      await screen.findByText(/Password updated successfully/i)
    ).toBeInTheDocument();
    expect(getAccessToken()).toBe("pw-changed-jwt");
    expect(getStoredRefreshToken()).toBe("rt-pw-changed");
  });
});
