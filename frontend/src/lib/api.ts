import { beginRequest } from "@/lib/busy";

declare global {
  interface Window {
    maestroDesktop?: {
      apiBase?: string;
      isDesktop?: boolean;
      markLicensed?: () => Promise<boolean> | boolean;
      clearLicensed?: () => Promise<boolean> | boolean;
      isLicensedLocally?: () => boolean;
    };
    MAESTRO_API_URL?: string;
    Capacitor?: {
      isNativePlatform?: () => boolean;
      getPlatform?: () => string;
    };
  }
}

const ACCESS_KEY = "tg_access";

function nativeAndroid(): boolean {
  if (typeof window === "undefined") return false;
  return window.Capacitor?.getPlatform?.() === "android";
}

function rewriteDeviceHost(url: string): string {
  const trimmed = url.replace(/\/$/, "");
  if (!nativeAndroid()) return trimmed;
  try {
    const parsed = new URL(trimmed);
    if (parsed.hostname === "localhost" || parsed.hostname === "127.0.0.1") {
      parsed.hostname = "10.0.2.2";
      return parsed.toString().replace(/\/$/, "");
    }
  } catch {
    /* keep the configured URL */
  }
  return trimmed;
}

function configuredApi(): string {
  if (typeof window !== "undefined") {
    const runtime = window.MAESTRO_API_URL?.trim();
    if (runtime) return rewriteDeviceHost(runtime);
    try {
      const stored = window.localStorage.getItem("maestro_api_url")?.trim();
      if (stored) return rewriteDeviceHost(stored);
    } catch {
      /* private mode */
    }
  }
  if (process.env.NEXT_PUBLIC_API_URL) return rewriteDeviceHost(process.env.NEXT_PUBLIC_API_URL);
  return "";
}

function apiBase(): string {
  if (typeof window !== "undefined") {
    const desktopBase = window.maestroDesktop?.apiBase?.trim();
    if (desktopBase) return desktopBase.replace(/\/$/, "");
  }
  const configured = configuredApi();
  if (configured) return configured;
  if (process.env.NEXT_PUBLIC_CAPACITOR === "1") return rewriteDeviceHost("http://10.0.2.2:8000");
  if (typeof window !== "undefined") {
    const { protocol, hostname, port } = window.location;
    if (port === "3000") {
      return `${protocol}//${hostname}:8000`;
    }
    return window.location.origin;
  }
  return "http://127.0.0.1:8000";
}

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

export function isSystemAdmin(roles?: string[]) {
  return Boolean(roles?.includes("SUPER_ADMIN") || roles?.includes("ADMIN"));
}

function readStorage(storage: Storage | undefined, key: string): string | null {
  if (!storage) return null;
  try {
    return storage.getItem(key);
  } catch {
    return null;
  }
}

function writeStorage(storage: Storage | undefined, key: string, value: string) {
  if (!storage) return;
  try {
    storage.setItem(key, value);
  } catch {
    /* private mode / quota */
  }
}

function removeStorage(storage: Storage | undefined, key: string) {
  if (!storage) return;
  try {
    storage.removeItem(key);
  } catch {
    /* ignore */
  }
}

function accessToken(): string | null {
  if (typeof window === "undefined") return null;
  return readStorage(window.localStorage, ACCESS_KEY) || readStorage(window.sessionStorage, ACCESS_KEY);
}

export function hasAccessToken(): boolean {
  return Boolean(accessToken());
}

export function deviceId(): string {
  if (typeof window === "undefined") return "";
  const key = "tg_device";
  try {
    let id = window.localStorage.getItem(key);
    if (!id) {
      id = window.crypto?.randomUUID?.() || `d${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`;
      window.localStorage.setItem(key, id);
    }
    return id;
  } catch {
    return "";
  }
}

export function saveSession(token: string) {
  if (typeof window === "undefined") return;
  writeStorage(window.localStorage, ACCESS_KEY, token);
  writeStorage(window.sessionStorage, ACCESS_KEY, token);
}

export function clearSession() {
  if (typeof window === "undefined") return;
  removeStorage(window.localStorage, ACCESS_KEY);
  removeStorage(window.sessionStorage, ACCESS_KEY);
}

let refreshTask: Promise<boolean> | null = null;

function refreshAccess(): Promise<boolean> {
  if (refreshTask) return refreshTask;
  refreshTask = fetch(`${apiBase()}/api/v1/auth/refresh`, {
    method: "POST",
    credentials: "include",
    cache: "no-store",
    headers: { "X-Tradeguard-Request": "1" },
  })
    .then(async (refreshed) => {
      if (!refreshed.ok) return false;
      const body = await refreshed.json().catch(() => ({}));
      if (typeof body.access_token === "string") {
        saveSession(body.access_token);
        return true;
      }
      return false;
    })
    .catch(() => false)
    .finally(() => {
      refreshTask = null;
    });
  return refreshTask;
}

/** Restore a session from the httpOnly refresh cookie when local access is missing/expired. */
export async function ensureSession(): Promise<boolean> {
  if (accessToken()) return true;
  return refreshAccess();
}

export async function api(path: string, options: RequestInit = {}, retry = true): Promise<Response> {
  const headers = new Headers(options.headers);
  headers.set("X-Tradeguard-Request", "1");
  headers.set("Cache-Control", "no-store");
  const device = deviceId();
  if (device) headers.set("X-Device-Id", device);
  if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const token = accessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const method = (options.method || "GET").toUpperCase();
  const done = beginRequest(method);
  try {
    const freshPath = method === "GET" ? `${path}${path.includes("?") ? "&" : "?"}_=${Date.now()}` : path;
    const response = await fetch(`${apiBase()}${freshPath}`, { ...options, headers, credentials: "include", cache: "no-store" });
    if (response.status === 402 && typeof window !== "undefined") {
      try {
        await window.maestroDesktop?.clearLicensed?.();
      } catch {
        /* ignore */
      }
      if (!window.location.pathname.startsWith("/activate-license") && !path.startsWith("/api/v1/licenses/")) {
        window.location.href = "/activate-license";
      }
    }
    if (response.status === 401 && retry && !path.startsWith("/api/v1/auth/login") && !path.startsWith("/api/v1/auth/refresh")) {
      const refreshed = await refreshAccess();
      if (refreshed) return api(path, options, false);
    }
    return response;
  } finally {
    done();
  }
}

export async function apiJson<T>(path: string, options: RequestInit = {}): Promise<T> {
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
          ? "The desk is waking up. Wait a moment and try again."
          : raw.trim() && raw.length < 180
            ? raw.trim()
            : "Request failed";
    throw new Error(detail);
  }
  return body as T;
}
