import { File, Paths } from "expo-file-system";
import { apiJson } from "./api";

const memory = new Map<string, unknown>();
const inflight = new Map<string, Promise<unknown>>();
const stamps = new Map<string, number>();

function cacheFile() {
  return new File(Paths.document, "maestro-pages.json");
}

function same(left: unknown, right: unknown) {
  try {
    return JSON.stringify(left) === JSON.stringify(right);
  } catch {
    return false;
  }
}

async function readDisk(): Promise<Record<string, unknown>> {
  try {
    const file = cacheFile();
    if (!file.exists) return {};
    const parsed = JSON.parse(await file.text()) as Record<string, unknown>;
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

async function writeDisk() {
  try {
    const payload: Record<string, unknown> = {};
    for (const [path, value] of memory.entries()) payload[path] = value;
    await cacheFile().write(JSON.stringify(payload));
  } catch {
    /* memory still serves the open page */
  }
}

export function peekPageCache<T>(path: string): T | null {
  return memory.has(path) ? (memory.get(path) as T) : null;
}

export async function loadPageCache<T>(path: string): Promise<T | null> {
  if (memory.has(path)) return memory.get(path) as T;
  const disk = await readDisk();
  if (!(path in disk)) return null;
  memory.set(path, disk[path]);
  return disk[path] as T;
}

export async function savePageCache(path: string, data: unknown) {
  if (memory.has(path) && same(memory.get(path), data)) return false;
  memory.set(path, data);
  stamps.set(path, Date.now());
  await writeDisk();
  return true;
}

export async function fetchPage<T>(path: string, timeoutMs = 20000): Promise<T> {
  const pending = inflight.get(path) as Promise<T> | undefined;
  if (pending) return pending;
  const task = apiJson<T>(path, { timeoutMs })
    .then(async (body) => {
      await savePageCache(path, body);
      return body;
    })
    .finally(() => {
      if (inflight.get(path) === task) inflight.delete(path);
    });
  inflight.set(path, task);
  return task;
}

export function pageCacheAge(path: string) {
  const stamp = stamps.get(path);
  return stamp ? Date.now() - stamp : Number.POSITIVE_INFINITY;
}

export function prefetchPages(paths: string[]) {
  for (const path of paths) {
    loadPageCache(path)
      .then(() => fetchPage(path))
      .catch(() => undefined);
  }
}

export async function clearPageCache() {
  memory.clear();
  inflight.clear();
  stamps.clear();
  try {
    await cacheFile().write("{}");
  } catch {
    /* ignore */
  }
}
