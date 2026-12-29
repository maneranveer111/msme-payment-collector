export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.trim() || "http://127.0.0.1:8001";

// VERIFY: move to httpOnly cookie if this ever holds real data
const REFRESH_TOKEN_KEY = "msme_refresh_token";
const ACTIVE_BUSINESS_KEY = "msme_active_business_id";

export const DEFAULT_TIMEOUT_MS = 100_000;
export const UPLOAD_TIMEOUT_MS = 180_000;

export type RefreshOutcome = "ok" | "invalid" | "unavailable";

// Access token lives ONLY in memory, never in localStorage or sessionStorage.
let inMemoryAccessToken: string | null = null;
let inflightRefresh: Promise<RefreshOutcome> | null = null;
let onSessionExpiredCallback: (() => void) | null = null;
let onServerUnavailableCallback: ((unavailable: boolean) => void) | null = null;

export interface ApiErrorShape {
  status: number;
  message: string;
  fieldErrors?: Record<string, string>;
}

export class ApiError extends Error implements ApiErrorShape {
  status: number;
  message: string;
  fieldErrors?: Record<string, string>;

  constructor(status: number, message: string, fieldErrors?: Record<string, string>) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.message = message;
    this.fieldErrors = fieldErrors;
  }
}

export function setAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
}

export function getAccessToken(): string | null {
  return inMemoryAccessToken;
}

export function getStoredRefreshToken(): string | null {
  return localStorage.getItem(REFRESH_TOKEN_KEY);
}

export function setStoredRefreshToken(token: string | null): void {
  if (token) {
    localStorage.setItem(REFRESH_TOKEN_KEY, token);
  } else {
    localStorage.removeItem(REFRESH_TOKEN_KEY);
  }
}

export function getStoredActiveBusinessId(): string | null {
  return localStorage.getItem(ACTIVE_BUSINESS_KEY);
}

export function setStoredActiveBusinessId(businessId: string | null): void {
  if (businessId) {
    localStorage.setItem(ACTIVE_BUSINESS_KEY, businessId);
  } else {
    localStorage.removeItem(ACTIVE_BUSINESS_KEY);
  }
}

export function setOnSessionExpired(cb: (() => void) | null): void {
  onSessionExpiredCallback = cb;
}

export function setOnServerUnavailable(cb: ((unavailable: boolean) => void) | null): void {
  onServerUnavailableCallback = cb;
}

export function clearAuthTokens(): void {
  inMemoryAccessToken = null;
  localStorage.removeItem(REFRESH_TOKEN_KEY);
}

export function parseFastApiError(status: number, body: unknown): ApiError {
  if (typeof body === "string" && body.trim()) {
    return new ApiError(status, body.trim());
  }
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") {
      return new ApiError(status, detail);
    }
    if (Array.isArray(detail)) {
      const fieldErrors: Record<string, string> = {};
      const messages: string[] = [];
      for (const item of detail) {
        if (item && typeof item === "object") {
          const msg =
            "msg" in item && typeof item.msg === "string" ? item.msg : "Invalid value";
          const loc =
            "loc" in item && Array.isArray(item.loc)
              ? item.loc
                  .filter((p: unknown) => p !== "body" && p !== "query" && p !== "path")
                  .map(String)
                  .join(".")
              : "";
          if (loc) {
            fieldErrors[loc] = msg;
          }
          messages.push(loc ? `${loc}: ${msg}` : msg);
        }
      }
      return new ApiError(
        status,
        messages.join("; ") || "Validation error",
        Object.keys(fieldErrors).length > 0 ? fieldErrors : undefined
      );
    }
    if (detail && typeof detail === "object") {
      const msg =
        "message" in detail && typeof detail.message === "string"
          ? detail.message
          : JSON.stringify(detail);
      return new ApiError(status, msg);
    }
  }
  return new ApiError(status, `Request failed (${status})`);
}

async function fetchWithTimeout(
  input: string,
  init: RequestInit,
  timeoutMs: number
): Promise<Response> {
  const controller = new AbortController();
  let canPassSignal = true;
  try {
    new Request("http://127.0.0.1", { signal: controller.signal });
  } catch {
    canPassSignal = false;
  }

  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeoutPromise = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      controller.abort();
      reject(new DOMException("Request timed out", "AbortError"));
    }, timeoutMs);
  });

  try {
    const fetchPromise = fetch(
      input,
      canPassSignal ? { ...init, signal: controller.signal } : init
    );
    return await Promise.race([fetchPromise, timeoutPromise]);
  } finally {
    if (timer !== undefined) {
      clearTimeout(timer);
    }
  }
}

async function performSingleFlightRefresh(): Promise<RefreshOutcome> {
  if (inflightRefresh) {
    return inflightRefresh;
  }
  const refreshToken = getStoredRefreshToken();
  if (!refreshToken) {
    return "invalid";
  }

  inflightRefresh = (async (): Promise<RefreshOutcome> => {
    try {
      const res = await fetchWithTimeout(
        `${API_BASE_URL}/auth/refresh`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: refreshToken }),
        },
        DEFAULT_TIMEOUT_MS
      );
      if (res.status === 400 || res.status === 401 || res.status === 403) {
        clearAuthTokens();
        onServerUnavailableCallback?.(false);
        return "invalid";
      }
      if (!res.ok) {
        onServerUnavailableCallback?.(true);
        return "unavailable";
      }
      const data = (await res.json()) as {
        access_token: string;
        refresh_token: string;
      };
      setAccessToken(data.access_token);
      setStoredRefreshToken(data.refresh_token);
      onServerUnavailableCallback?.(false);
      return "ok";
    } catch {
      onServerUnavailableCallback?.(true);
      return "unavailable";
    } finally {
      inflightRefresh = null;
    }
  })();

  return inflightRefresh;
}

export async function refreshSession(): Promise<RefreshOutcome> {
  return performSingleFlightRefresh();
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  formData?: FormData;
  headers?: Record<string, string>;
  skipAuth?: boolean;
  responseType?: "json" | "blob";
}

async function executeFetch(
  path: string,
  options: RequestOptions,
  isRetry: boolean
): Promise<Response> {
  const headers = new Headers(options.headers);
  if (!options.skipAuth && inMemoryAccessToken) {
    headers.set("Authorization", `Bearer ${inMemoryAccessToken}`);
  }
  let fetchBody: BodyInit | undefined;
  if (options.formData) {
    fetchBody = options.formData;
  } else if (options.body !== undefined) {
    headers.set("Content-Type", "application/json");
    fetchBody = JSON.stringify(options.body);
  }

  const timeoutMs = options.formData ? UPLOAD_TIMEOUT_MS : DEFAULT_TIMEOUT_MS;
  const res = await fetchWithTimeout(
    `${API_BASE_URL}${path}`,
    {
      method: options.method ?? "GET",
      headers,
      body: fetchBody,
    },
    timeoutMs
  );

  if (
    res.status === 401 &&
    !isRetry &&
    !options.skipAuth &&
    path !== "/auth/refresh" &&
    path !== "/auth/login"
  ) {
    const outcome = await performSingleFlightRefresh();
    if (outcome === "ok") {
      return executeFetch(path, options, true);
    }
    if (outcome === "invalid") {
      clearAuthTokens();
      onSessionExpiredCallback?.();
    } else {
      throw new ApiError(
        503,
        "The server is waking up. This can take up to a minute..."
      );
    }
  }

  return res;
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {}
): Promise<T> {
  let res: Response;
  try {
    res = await executeFetch(path, options, false);
  } catch (err) {
    if (err instanceof ApiError) {
      throw err;
    }
    throw new ApiError(0, "Network error. Please check your connection.");
  }

  if (!res.ok) {
    let parsed: unknown = null;
    try {
      const text = await res.text();
      if (text) {
        try {
          parsed = JSON.parse(text);
        } catch {
          parsed = text;
        }
      }
    } catch {
      parsed = null;
    }
    throw parseFastApiError(res.status, parsed);
  }

  if (options.responseType === "blob") {
    return (await res.blob()) as T;
  }
  if (res.status === 204) {
    return undefined as T;
  }
  const text = await res.text();
  if (!text) {
    return undefined as T;
  }
  return JSON.parse(text) as T;
}
