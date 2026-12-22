import { Linking, Platform } from "react-native";
import * as Application from "expo-application";
import { File, Paths } from "expo-file-system";
import * as IntentLauncher from "expo-intent-launcher";
import { API_URL } from "./config";
import { apiJson } from "./api";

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

export async function fetchAppUpdate(): Promise<AppUpdate> {
  const body = await apiJson<AppUpdate>("/api/v1/app/update");
  return {
    version: String(body.version || ""),
    version_code: Number(body.version_code || 0),
    min_version_code: Number(body.min_version_code || 0),
    released_at: body.released_at,
    notes: Array.isArray(body.notes) ? body.notes.map((note) => String(note)) : [],
    apk_url: String(body.apk_url || `${API_URL}/download/maestro.apk`),
    download_url: body.download_url,
    sha256: String(body.sha256 || "").toLowerCase(),
    size_bytes: Number(body.size_bytes || 0),
    apk_available: body.apk_available !== false,
  };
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
    const destination = new File(Paths.cache, "Maestro.apk");
    const file = await File.downloadFileAsync(apkUrl, destination, {
      idempotent: true,
      onProgress: ({ bytesWritten, totalBytes }) => {
        if (!onProgress) return;
        const total = totalBytes > 0 ? totalBytes : update.size_bytes || 0;
        onProgress(total > 0 ? Math.min(1, bytesWritten / total) : 0);
      },
    });
    const expected = String(update.sha256 || "").toLowerCase();
    if (expected) {
      const digest = String(await file.digest("SHA-256")).toLowerCase();
      if (digest !== expected) {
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
