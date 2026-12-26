import { Platform } from "react-native";
import * as Notifications from "expo-notifications";
import { apiJson } from "./api";
import { installedVersion } from "./appUpdate";
import { readStore, writeStore } from "./storage";

let currentToken = "";
let listening = false;
const seen = new Map<string, string>();
let seenLoaded = false;

Notifications.setNotificationHandler({
  handleNotification: async (notification) => {
    const data = notification.request.content.data || {};
    const itemKey = String(data.item_key || "");
    const fingerprint = String(data.fingerprint || "");
    const show = await rememberPush(itemKey, fingerprint);
    return {
      shouldShowAlert: show,
      shouldPlaySound: show,
      shouldSetBadge: false,
      shouldShowBanner: show,
      shouldShowList: show,
    };
  },
});

export function currentPushToken() {
  return currentToken;
}

export async function registerPush(): Promise<string> {
  if (Platform.OS !== "android") return "";
  await Notifications.setNotificationChannelAsync("maestro", {
    name: "Maestro",
    importance: Notifications.AndroidImportance.HIGH,
    vibrationPattern: [0, 180, 120, 180],
    lightColor: "#33415C",
  });
  const existing = await Notifications.getPermissionsAsync();
  let status = existing.status;
  if (status !== "granted") {
    const asked = await Notifications.requestPermissionsAsync();
    status = asked.status;
  }
  if (status !== "granted") return "";
  const device = await Notifications.getDevicePushTokenAsync();
  const token = typeof device.data === "string" ? device.data.trim() : "";
  if (!token) return "";
  currentToken = token;
  await apiJson("/api/v1/notify/push-token", {
    method: "POST",
    body: JSON.stringify({ token, platform: "android" }),
  });
  await syncPushedItems();
  return token;
}

export async function unregisterPush(): Promise<void> {
  const token = currentToken;
  currentToken = "";
  if (!token) return;
  try {
    await apiJson(`/api/v1/notify/push-token?token=${encodeURIComponent(token)}`, { method: "DELETE" });
  } catch {
    /* sign-out still clears the phone session */
  }
}

export async function reportAppVersion(): Promise<void> {
  const installed = installedVersion();
  if (!installed.versionCode) return;
  await apiJson("/api/v1/notify/app-version", {
    method: "POST",
    body: JSON.stringify({
      version: installed.version,
      version_code: installed.versionCode,
      platform: Platform.OS,
    }),
  });
}

export function listenForPush(onNotice: () => void) {
  if (listening || Platform.OS !== "android") return () => undefined;
  listening = true;
  const received = Notifications.addNotificationReceivedListener(() => onNotice());
  const opened = Notifications.addNotificationResponseReceivedListener(() => onNotice());
  return () => {
    received.remove();
    opened.remove();
    listening = false;
  };
}

async function syncPushedItems(): Promise<void> {
  try {
    const rows = await apiJson<{ item_key?: string; fingerprint?: string }[]>("/api/v1/notify/pushed");
    await loadSeen();
    for (const row of rows || []) {
      const key = String(row.item_key || "");
      const fingerprint = String(row.fingerprint || "");
      if (key && fingerprint) seen.set(key, fingerprint);
    }
    await saveSeen();
  } catch {
    /* the phone still suppresses a repeat it has already shown */
  }
}

async function rememberPush(itemKey: string, fingerprint: string): Promise<boolean> {
  if (!itemKey || !fingerprint) return true;
  await loadSeen();
  if (seen.get(itemKey) === fingerprint) return false;
  seen.set(itemKey, fingerprint);
  await saveSeen();
  return true;
}

async function loadSeen(): Promise<void> {
  if (seenLoaded) return;
  seenLoaded = true;
  try {
    const raw = await readStore("maestro.pushed");
    const parsed = raw ? JSON.parse(raw) : {};
    if (parsed && typeof parsed === "object") {
      for (const [key, value] of Object.entries(parsed)) {
        if (typeof value === "string") seen.set(key, value);
      }
    }
  } catch {
    /* start with an empty list */
  }
}

async function saveSeen(): Promise<void> {
  const entries = [...seen.entries()].slice(-200);
  seen.clear();
  for (const [key, value] of entries) seen.set(key, value);
  await writeStore("maestro.pushed", JSON.stringify(Object.fromEntries(entries)));
}
