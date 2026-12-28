import { AppState, type AppStateStatus } from "react-native";
import { apiJson } from "./api";
import { readStore, writeStore } from "./storage";

export type CachedAccount = {
  id: string;
  display_name: string;
  connection_method: string;
  status: string;
  broker?: string;
  server?: string;
  account_number?: string;
  balance?: string;
  equity?: string;
  currency?: string;
  last_sync_at?: string | null;
  sync_error?: string;
};

export type CachedTrade = {
  account_id: string;
  account_name?: string;
  ticket: string;
  symbol: string;
  direction: string;
  lot: string;
  entry: string;
  current_price: string;
  stop_loss?: string | null;
  take_profit?: string | null;
  floating_pl: string;
  swap?: string;
  commission?: string;
  duration?: string;
  strategy?: string;
};

export type CachedBook = {
  trades: CachedTrade[];
  errors: { account_id?: string; account: string; detail: string }[];
  synced_at?: string | null;
  accounts?: CachedAccount[];
};

type Snapshot = {
  accounts: CachedAccount[];
  book: CachedBook | null;
};

const STORE_KEY = "maestro_trades_book";
const listeners = new Set<(snapshot: Snapshot) => void>();

let memory: Snapshot | null = null;
let watchers = 0;
let timer: ReturnType<typeof setInterval> | null = null;
let appState: { remove: () => void } | null = null;
let inflight: Promise<Snapshot | null> | null = null;

function emit() {
  if (!memory) return;
  for (const listener of listeners) listener(memory);
}

export function peekTradesCache(): Snapshot | null {
  return memory;
}

export function subscribeTradesCache(listener: (snapshot: Snapshot) => void) {
  listeners.add(listener);
  if (memory) listener(memory);
  return () => {
    listeners.delete(listener);
  };
}

export async function loadTradesCache(): Promise<Snapshot | null> {
  if (memory) return memory;
  try {
    const raw = await readStore(STORE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Snapshot;
    if (!parsed || !Array.isArray(parsed.accounts)) return null;
    memory = { accounts: parsed.accounts, book: parsed.book || null };
    emit();
    return memory;
  } catch {
    return memory;
  }
}

export async function saveTradesCache(accounts: CachedAccount[], book: CachedBook | null) {
  memory = { accounts, book };
  emit();
  try {
    await writeStore(STORE_KEY, JSON.stringify(memory));
  } catch {
    /* the in-memory book still resumes the Trades page */
  }
}

async function pull(path: string, timeoutMs: number, method: "GET" | "POST" = "GET"): Promise<Snapshot | null> {
  const book = await apiJson<CachedBook>(path, { method, timeoutMs });
  const accounts = book.accounts?.length ? book.accounts : memory?.accounts || [];
  await saveTradesCache(accounts, book);
  return memory;
}

export async function refreshTradesBook(force = false): Promise<Snapshot | null> {
  if (inflight && !force) return inflight;
  const task = pull(force ? "/api/v1/trades/refresh" : "/api/v1/trades", force ? 90000 : 20000, force ? "POST" : "GET")
    .catch(() => memory)
    .finally(() => {
      if (inflight === task) inflight = null;
    });
  inflight = task;
  return task;
}

export async function refreshTradesLive(): Promise<Snapshot | null> {
  try {
    return await pull("/api/v1/trades/live", 8000);
  } catch {
    try {
      return await refreshTradesBook(false);
    } catch {
      return memory;
    }
  }
}

function tick() {
  refreshTradesLive().catch(() => undefined);
}

function onAppState(status: AppStateStatus) {
  if (status === "active") tick();
}

export function startTradesWatch() {
  watchers += 1;
  if (watchers > 1) return;
  loadTradesCache()
    .then(() => refreshTradesBook())
    .catch(() => undefined);
  timer = setInterval(tick, 2000);
  appState = AppState.addEventListener("change", onAppState);
}

export function stopTradesWatch() {
  watchers = Math.max(0, watchers - 1);
  if (watchers > 0) return;
  if (timer) clearInterval(timer);
  timer = null;
  appState?.remove();
  appState = null;
}

export async function clearTradesCache() {
  memory = null;
  try {
    await writeStore(STORE_KEY, "");
  } catch {
    /* ignore */
  }
}
