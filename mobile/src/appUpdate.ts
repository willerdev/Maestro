import { Linking, Platform } from "react-native";
import * as Application from "expo-application";
import { File, Paths } from "expo-file-system";
import * as IntentLauncher from "expo-intent-launcher";
import { API_URL } from "./config";

export type AppUpdate = {
  version: string;
  version_code: number;
  min_version_code: number;
  released_at?: string;
  notes: string[];
  apk_url: string;
  download_url?: string;
  sha256?: string;
  size_bytes?: number;
  apk_available?: boolean;
};

const FLAG_GRANT_READ_URI_PERMISSION = 1;
const FLAG_ACTIVITY_NEW_TASK = 268435456;
const CHECK_TIMEOUT_MS = 8000;

export function installedVersion(): { version: string; versionCode: number } {
  return {
    version: Application.nativeApplicationVersion || "0.0.0",
    versionCode: Number(Application.nativeBuildVersion || 0) || 0,
  };
}

export function needsUpdate(update: AppUpdate | null, versionCode = installedVersion().versionCode): boolean {
  if (!update) return false;
  return Number(update.version_code || 0) > versionCode;
}

export function needsForceUpdate(update: AppUpdate | null, versionCode = installedVersion().versionCode): boolean {
  if (!update) return false;
  return Number(update.min_version_code || 0) > versionCode;
}

function asUpdate(body: Record<string, unknown>): AppUpdate {
  return {
    version: String(body.version || ""),
    version_code: Number(body.version_code || 0),
    min_version_code: Number(body.min_version_code || 0),
    released_at: body.released_at ? String(body.released_at) : "",
    notes: Array.isArray(body.notes) ? body.notes.map((note) => String(note)).filter(Boolean) : [],
    apk_url: String(body.apk_url || `${API_URL}/download/maestro.apk`),
    download_url: body.download_url ? String(body.download_url) : `${API_URL}/download`,
    sha256: String(body.sha256 || "").toLowerCase(),
    size_bytes: Number(body.size_bytes || 0),
    apk_available: body.apk_available !== false,
  };
}

/** Public version check. Kept off the signed-in API client so it stays quick. */
export async function fetchAppUpdate(): Promise<AppUpdate> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), CHECK_TIMEOUT_MS);
  try {
    const response = await fetch(`${API_URL}/api/v1/app/update?_=${Date.now()}`, {
      method: "GET",
      headers: { Accept: "application/json", "Cache-Control": "no-store" },
      signal: controller.signal,
    });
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
      const detail = typeof body.detail === "string" ? body.detail : "";
      if (response.status === 404) {
        throw new Error("Update listing is not available yet. Try again in a moment.");
      }
      throw new Error(detail || "Updates could not be loaded");
    }
    const update = asUpdate(body);
    if (!update.version || !update.version_code) {
      throw new Error("The update listing was incomplete.");
    }
    return update;
  } catch (err) {
    if (err instanceof Error && err.name === "AbortError") {
      throw new Error("Update check timed out. Try again.");
    }
    const message = err instanceof Error ? err.message : "Network request failed";
    if (/UnknownHost|Unable to resolve host|fetch failed|Network request failed/i.test(message)) {
      throw new Error("Can't reach Maestro right now. Check your connection and try again.");
    }
    throw err instanceof Error ? err : new Error(message);
  } finally {
    clearTimeout(timer);
  }
}

export async function installAppUpdate(
  update: AppUpdate,
  onProgress?: (ratio: number) => void,
): Promise<string> {
  const apkUrl = update.apk_url || `${API_URL}/download/maestro.apk`;
  if (Platform.OS !== "android") {
    await Linking.openURL(update.download_url || apkUrl);
    return "Opened the download page.";
  }
  try {
    const destination = new File(Paths.cache, `Maestro-${update.version_code || "latest"}.apk`);
    if (destination.exists) destination.delete();
    const file = await File.downloadFileAsync(`${apkUrl}${apkUrl.includes("?") ? "&" : "?"}_=${Date.now()}`, destination, {
      idempotent: true,
      onProgress: ({ bytesWritten, totalBytes }) => {
        if (!onProgress) return;
        const total = totalBytes > 0 ? totalBytes : update.size_bytes || 0;
        onProgress(total > 0 ? Math.min(1, bytesWritten / total) : 0);
      },
    });
    const expectedSize = Number(update.size_bytes || 0);
    if (expectedSize > 0 && file.size !== expectedSize) {
      if (file.exists) file.delete();
      throw new Error("The download stopped before the app file finished. Try again.");
    }
    const expected = String(update.sha256 || "").toLowerCase().replace(/^0x/, "");
    if (expected) {
      const digest = String(await file.digest("SHA-256")).toLowerCase().replace(/^0x/, "").trim();
      if (digest !== expected) {
        if (file.exists) file.delete();
        throw new Error("The downloaded app file did not match the published checksum.");
      }
    }
    const contentUri = file.contentUri;
    if (!contentUri) {
      throw new Error("The installer could not open the downloaded file.");
    }
    await IntentLauncher.startActivityAsync("android.intent.action.VIEW", {
      data: contentUri,
      flags: FLAG_GRANT_READ_URI_PERMISSION | FLAG_ACTIVITY_NEW_TASK,
      type: "application/vnd.android.package-archive",
    });
    return "Follow the install prompt to finish the update.";
  } catch (err) {
    await Linking.openURL(apkUrl);
    if (err instanceof Error && /checksum/i.test(err.message)) throw err;
    return "Opened the download so you can install the update.";
  }
}
