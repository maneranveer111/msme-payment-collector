import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import {
  API_BASE_URL,
  ApiError,
  apiRequest,
  DEFAULT_TIMEOUT_MS,
  getAccessToken,
  getStoredRefreshToken,
  parseFastApiError,
  refreshSession,
  setAccessToken,
  setOnServerUnavailable,
  setOnSessionExpired,
  setStoredRefreshToken,
} from "../api/client";

const server = setupServer();

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  vi.useRealTimers();
  server.resetHandlers();
  setOnSessionExpired(null);
  setOnServerUnavailable(null);
  setAccessToken(null);
  setStoredRefreshToken(null);
});
afterAll(() => server.close());

describe("apiRequest client", () => {
  it("attaches in-memory access token and never writes it to Web Storage", async () => {
    setAccessToken("mem-secret-jwt");
    let seenAuth = "";
    server.use(
      http.get(`${API_BASE_URL}/me`, ({ request }) => {
        seenAuth = request.headers.get("authorization") ?? "";
        return HttpResponse.json({ id: "u1", email: "a@b.com", full_name: "A", memberships: [] });
      })
    );

    await apiRequest("/me");
    expect(seenAuth).toBe("Bearer mem-secret-jwt");
    expect(localStorage.getItem("access_token")).toBeNull();
    expect(sessionStorage.length).toBe(0);
    expect(JSON.stringify(localStorage)).not.toContain("mem-secret-jwt");
  });

  it("performs single-flight refresh on concurrent 401s and retries once", async () => {
    setAccessToken("expired-jwt");
    setStoredRefreshToken("rt-old");
    let refreshCount = 0;

    server.use(
      http.post(`${API_BASE_URL}/auth/refresh`, () => {
        refreshCount += 1;
        return HttpResponse.json({
          access_token: "fresh-jwt",
          refresh_token: "rt-new",
          token_type: "bearer",
        });
      }),
      http.get(`${API_BASE_URL}/businesses`, ({ request }) => {
        if (request.headers.get("authorization") === "Bearer fresh-jwt") {
          return HttpResponse.json([{ id: "b1" }]);
        }
        return HttpResponse.json({ detail: "Expired" }, { status: 401 });
      })
    );

    const [r1, r2] = await Promise.all([
      apiRequest("/businesses"),
      apiRequest("/businesses"),
    ]);

    expect(refreshCount).toBe(1);
    expect(r1).toEqual([{ id: "b1" }]);
    expect(r2).toEqual([{ id: "b1" }]);
    expect(getAccessToken()).toBe("fresh-jwt");
    expect(getStoredRefreshToken()).toBe("rt-new");
  });

  it("clears tokens and triggers session expired callback when refresh fails", async () => {
    setAccessToken("expired-jwt");
    setStoredRefreshToken("rt-revoked");
    const onExpired = vi.fn();
    setOnSessionExpired(onExpired);

    server.use(
      http.post(`${API_BASE_URL}/auth/refresh`, () =>
        HttpResponse.json({ detail: "Revoked" }, { status: 401 })
      ),
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({ detail: "Unauthorized" }, { status: 401 })
      )
    );

    await expect(apiRequest("/me")).rejects.toBeInstanceOf(ApiError);
    expect(onExpired).toHaveBeenCalledTimes(1);
    expect(getAccessToken()).toBeNull();
    expect(getStoredRefreshToken()).toBeNull();
  });

  it("normalizes string, list, and object FastAPI error details", () => {
    const strErr = parseFastApiError(409, { detail: "Duplicate GSTIN" });
    expect(strErr.status).toBe(409);
    expect(strErr.message).toBe("Duplicate GSTIN");

    const listErr = parseFastApiError(422, {
      detail: [
        { loc: ["body", "email"], msg: "value is not a valid email address" },
        { loc: ["body", "password"], msg: "String should have at least 10 characters" },
      ],
    });
    expect(listErr.status).toBe(422);
    expect(listErr.fieldErrors?.email).toBe("value is not a valid email address");
    expect(listErr.fieldErrors?.password).toBe("String should have at least 10 characters");

    const objErr = parseFastApiError(409, {
      detail: { message: "Claim readiness failed" },
    });
    expect(objErr.message).toBe("Claim readiness failed");
  });

  it("keeps tokens and notifies server unavailable on 503 during refresh", async () => {
    setAccessToken("expired-jwt");
    setStoredRefreshToken("rt-keep");
    const onExpired = vi.fn();
    const onUnavailable = vi.fn();
    setOnSessionExpired(onExpired);
    setOnServerUnavailable(onUnavailable);

    server.use(
      http.post(`${API_BASE_URL}/auth/refresh`, () =>
        HttpResponse.json({ detail: "Service Unavailable" }, { status: 503 })
      ),
      http.get(`${API_BASE_URL}/me`, () =>
        HttpResponse.json({ detail: "Unauthorized" }, { status: 401 })
      )
    );

    await expect(apiRequest("/me")).rejects.toMatchObject({ status: 503 });
    expect(onExpired).not.toHaveBeenCalled();
    expect(onUnavailable).toHaveBeenCalledWith(true);
    expect(getStoredRefreshToken()).toBe("rt-keep");
  });

  it("keeps tokens and returns unavailable on network error during refresh", async () => {
    setStoredRefreshToken("rt-net");
    const onUnavailable = vi.fn();
    setOnServerUnavailable(onUnavailable);

    server.use(
      http.post(`${API_BASE_URL}/auth/refresh`, () => HttpResponse.error())
    );

    const outcome = await refreshSession();
    expect(outcome).toBe("unavailable");
    expect(onUnavailable).toHaveBeenCalledWith(true);
    expect(getStoredRefreshToken()).toBe("rt-net");
  });

  it("aborts request on timeout and reports network error without clearing tokens", async () => {
    vi.useFakeTimers();
    setAccessToken("valid-jwt");
    setStoredRefreshToken("rt-stay");

    server.use(
      http.get(`${API_BASE_URL}/me`, async () => {
        await new Promise(() => {});
        return HttpResponse.json({});
      })
    );

    const reqPromise = apiRequest("/me").catch((err: unknown) => err);
    await vi.advanceTimersByTimeAsync(DEFAULT_TIMEOUT_MS + 50);
    const caught = await reqPromise;

    expect(caught).toBeInstanceOf(ApiError);
    expect((caught as ApiError).status).toBe(0);
    expect(getStoredRefreshToken()).toBe("rt-stay");
  });
});
