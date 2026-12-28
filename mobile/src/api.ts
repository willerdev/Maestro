import { API_URL } from "./config";
import { deleteStore, readStore, writeStore } from "./storage";

export type FlashYieldAccess = {
  visible?: boolean;
  can_trade?: boolean;
  can_share?: boolean;
  view_grant?: boolean;
  wallet_unlock?: boolean;
  wallet_usdt?: string;
  view_wallet_min?: string;
  owns_active?: boolean;
  reason?: string;
};

export type User = {
  id: string;
  email: string;
  full_name: string;
  organization_id: string;
  roles: string[];
  licensed?: boolean;
  flash_yield_view?: boolean;
  flash_yield?: FlashYieldAccess;
  rewards?: { visible?: boolean };
};

const ACCESS_KEY = "tg_access";
const REFRESH_KEY = "tg_refresh";
const DEVICE_KEY = "tg_device";

let accessToken = "";
let refreshToken = "";
let device = "";
let refreshTask: Promise<RefreshResult> | null = null;
let onLicense: (() => void) | null = null;
let onSignedOut: (() => void) | null = null;

export function setAuthHandlers(handlers: { license?: () => void; signedOut?: () => void }) {
  onLicense = handlers.license || null;
  onSignedOut = handlers.signedOut || null;
}

export function isSystemAdmin(roles?: string[]) {
  return Boolean(roles?.includes("SUPER_ADMIN") || roles?.includes("ADMIN"));
}

export function flashYieldVisible(user: User | null) {
  return Boolean(user && (isSystemAdmin(user.roles) || user.flash_yield?.visible));
}

function randomId() {
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (char) => {
    const n = Math.floor(Math.random() * 16);
    const v = char === "x" ? n : (n & 0x3) | 0x8;
    return v.toString(16);
  });
}

export async function bootSession() {
  accessToken = await readStore(ACCESS_KEY);
  refreshToken = await readStore(REFRESH_KEY);
  device = await readStore(DEVICE_KEY);
  if (!device) {
    device = randomId();
    await writeStore(DEVICE_KEY, device);
  }
  return Boolean(accessToken || refreshToken);
}

export function hasRefreshToken() {
  return Boolean(refreshToken);
}

export function deviceId() {
  return device;
}

export async function saveSession(access: string, refresh?: string) {
  accessToken = access;
  await writeStore(ACCESS_KEY, access);
  if (refresh) {
    refreshToken = refresh;
    await writeStore(REFRESH_KEY, refresh);
  }
}

export async function clearSession() {
  accessToken = "";
  refreshToken = "";
  await deleteStore(ACCESS_KEY);
  await deleteStore(REFRESH_KEY);
}

export function hasAccessToken() {
  return Boolean(accessToken);
}

function cookieValue(header: string | null, name: string) {
  if (!header) return "";
  const match = header.match(new RegExp(`${name}=([^;]+)`));
  return match ? decodeURIComponent(match[1]) : "";
}

async function rememberCookies(response: Response) {
  const header = response.headers.get("set-cookie") || response.headers.get("Set-Cookie");
  const access = cookieValue(header, "tg_access");
  const refresh = cookieValue(header, "tg_refresh");
  if (access) await saveSession(access, refresh || undefined);
  else if (refresh) {
    refreshToken = refresh;
    await writeStore(REFRESH_KEY, refresh);
  }
}

type RefreshResult = "ok" | "rejected" | "unavailable";

async function refreshAccess(): Promise<RefreshResult> {
  if (refreshTask) return refreshTask;
  refreshTask = (async () => {
    try {
      const headers: Record<string, string> = {
        "X-Tradeguard-Request": "1",
        "Content-Type": "application/json",
      };
      if (device) headers["X-Device-Id"] = device;
      if (refreshToken) headers.Cookie = `tg_refresh=${refreshToken}`;
      const response = await fetch(`${API_URL}/api/v1/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers,
        body: JSON.stringify(refreshToken ? { refresh_token: refreshToken } : {}),
      });
      await rememberCookies(response);
      if (response.status === 401 || response.status === 403) return "rejected";
      if (!response.ok) return "unavailable";
      const body = (await response.json().catch(() => ({}))) as { access_token?: string; refresh_token?: string };
      if (body.access_token) {
        await saveSession(body.access_token, body.refresh_token);
        return "ok";
      }
      return accessToken ? "ok" : "unavailable";
    } catch {
      return "unavailable";
    } finally {
      refreshTask = null;
    }
  })();
  return refreshTask;
}

export async function restoreSession(): Promise<boolean> {
  if (accessToken) return true;
  if (!refreshToken) return false;
  return (await refreshAccess()) === "ok";
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function api(path: string, options: RequestInit & { timeoutMs?: number } = {}, retry = true): Promise<Response> {
  const headers = new Headers(options.headers);
  headers.set("X-Tradeguard-Request", "1");
  headers.set("Cache-Control", "no-store");
  if (device) headers.set("X-Device-Id", device);
  if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  if (refreshToken && !headers.has("Cookie")) headers.set("Cookie", `tg_refresh=${refreshToken}`);
  const method = (options.method || "GET").toUpperCase();
  const fresh = method === "GET" ? `${path}${path.includes("?") ? "&" : "?"}_=${Date.now()}` : path;
  const { timeoutMs, ...fetchOptions } = options;
  const controller = timeoutMs ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
  let response: Response;
  try {
    response = await fetch(`${API_URL}${fresh}`, {
      ...fetchOptions,
      headers,
      credentials: "include",
      signal: controller?.signal || fetchOptions.signal,
    });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Network request failed";
    if (controller?.signal.aborted) {
      throw new Error("Maestro is still working on that request. Wait a moment and check again.");
    }
    if (/UnknownHost|Unable to resolve host|fetch failed/i.test(message)) {
      throw new Error("Can't reach Maestro right now. Check your connection and try again.");
    }
    throw err instanceof Error ? err : new Error(message);
  } finally {
    if (timer) clearTimeout(timer);
  }
  await rememberCookies(response);
  if (response.status === 402 && !path.startsWith("/api/v1/licenses/")) onLicense?.();
  if (response.status === 401 && retry && !path.startsWith("/api/v1/auth/login") && !path.startsWith("/api/v1/auth/pin/login") && !path.startsWith("/api/v1/auth/refresh")) {
    const refreshed = await refreshAccess();
    if (refreshed === "ok") return api(path, options, false);
    if (refreshed === "rejected") {
      await clearSession();
      onSignedOut?.();
    }
  }
  return response;
}

export async function apiJson<T>(path: string, options: RequestInit & { timeoutMs?: number } = {}): Promise<T> {
  const response = await api(path, options);
  const raw = await response.text();
  let body: Record<string, unknown> = {};
  if (raw) {
    try {
      body = JSON.parse(raw) as Record<string, unknown>;
    } catch {
      body = {};
    }
  }
  if (!response.ok) {
    const detail =
      typeof body.detail === "string"
        ? body.detail
        : response.status >= 500
          ? "Maestro is still starting. Wait a moment and try again."
          : raw.trim() && raw.length < 180
            ? raw.trim()
            : "Something went wrong. Please try again.";
    throw new ApiError(response.status, detail);
  }
  if (typeof body.access_token === "string") {
    await saveSession(body.access_token, typeof body.refresh_token === "string" ? body.refresh_token : undefined);
  }
  return body as T;
}

export async function apiText(path: string): Promise<string> {
  const response = await api(path);
  const raw = await response.text();
  if (!response.ok) throw new ApiError(response.status, raw.slice(0, 180) || "Request failed");
  return raw;
}
