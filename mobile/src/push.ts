import { Platform } from "react-native";
import * as Notifications from "expo-notifications";
import { apiJson } from "./api";
import { installedVersion } from "./appUpdate";

let currentToken = "";
let listening = false;

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowAlert: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
    shouldShowBanner: true,
    shouldShowList: true,
  }),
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
