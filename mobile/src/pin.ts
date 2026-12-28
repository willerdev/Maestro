import { deleteStore, readStore, writeStore } from "./storage";

export const PIN_READY_KEY = "tg_pin_ready";
export const PIN_EMAIL_KEY = "tg_pin_email";

export async function pinLoginReady(): Promise<boolean> {
  return (await readStore(PIN_READY_KEY)) === "1";
}

export async function pinLoginEmail(): Promise<string> {
  return readStore(PIN_EMAIL_KEY);
}

export async function rememberPinLogin(email: string): Promise<void> {
  await writeStore(PIN_READY_KEY, "1");
  if (email) await writeStore(PIN_EMAIL_KEY, email);
}

export async function rememberLoginEmail(email: string): Promise<void> {
  if (email) await writeStore(PIN_EMAIL_KEY, email);
}

export async function forgetPinLogin(): Promise<void> {
  await deleteStore(PIN_READY_KEY);
  await deleteStore(PIN_EMAIL_KEY);
}
