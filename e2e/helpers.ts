import fs from "node:fs";
import path from "node:path";

export const API_BASE_URL = "http://127.0.0.1:8001";
export const APP_BASE_URL = "http://127.0.0.1:5173";
export const SCREENSHOTS_DIR = path.resolve(process.cwd(), "screenshots");

export function ensureScreenshotsDir(): string {
  fs.mkdirSync(SCREENSHOTS_DIR, { recursive: true });
  return SCREENSHOTS_DIR;
}

export function uniqueEmail(prefix = "e2e"): string {
  const rand = Math.random().toString(36).slice(2, 8);
  return `${prefix}_${Date.now()}_${rand}@example.com`;
}

export function todayIst(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(
    new Date()
  );
}

export function offsetDaysIst(deltaDays: number): string {
  const base = new Date(`${todayIst()}T00:00:00Z`);
  base.setUTCDate(base.getUTCDate() + deltaDays);
  return base.toISOString().slice(0, 10);
}

export function formatDdmmyyyy(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split("-");
  return `${d}/${m}/${y}`;
}

export async function runTick(): Promise<{
  scheduled: number;
  processed: number;
  succeeded: number;
  failed: number;
  dead: number;
  remaining_queued: number;
  elapsed_ms: number;
}> {
  const secretPath = path.resolve(process.cwd(), ".tick_secret");
  const secret = fs.readFileSync(secretPath, "utf-8").trim();
  const res = await fetch(`${API_BASE_URL}/internal/tick`, {
    method: "POST",
    headers: { "X-Tick-Secret": secret },
  });
  if (!res.ok) {
    throw new Error(`/internal/tick failed: ${res.status} ${await res.text()}`);
  }
  return (await res.json()) as {
    scheduled: number;
    processed: number;
    succeeded: number;
    failed: number;
    dead: number;
    remaining_queued: number;
    elapsed_ms: number;
  };
}

export async function drainTicks(maxRounds = 6): Promise<void> {
  for (let i = 0; i < maxRounds; i += 1) {
    const res = await runTick();
    if (res.remaining_queued === 0) {
      return;
    }
  }
}

export async function apiRequest<T>(
  apiPath: string,
  options: {
    method?: string;
    token?: string;
    body?: unknown;
  } = {}
): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`;
  }
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  const res = await fetch(`${API_BASE_URL}${apiPath}`, {
    method: options.method ?? "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });
  if (!res.ok) {
    throw new Error(`API ${apiPath} -> ${res.status}: ${await res.text()}`);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}
