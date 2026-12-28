import * as SecureStore from "expo-secure-store";
import { File, Paths } from "expo-file-system";

const memory = new Map<string, string>();
const STORE_OPTIONS: SecureStore.SecureStoreOptions = {
  keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK,
};

function backupFile() {
  return new File(Paths.document, "maestro-session.json");
}

async function readBackup(): Promise<Record<string, string>> {
  try {
    const file = backupFile();
    if (!file.exists) return {};
    const parsed = JSON.parse(await file.text()) as Record<string, string>;
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

async function writeBackup(values: Record<string, string>) {
  try {
    const file = backupFile();
    await file.write(JSON.stringify(values));
  } catch {
    /* SecureStore remains the primary copy */
  }
}

async function remember(key: string, value: string) {
  memory.set(key, value);
  const backup = await readBackup();
  backup[key] = value;
  await writeBackup(backup);
}

export async function readStore(key: string): Promise<string> {
  try {
    const value = await SecureStore.getItemAsync(key, STORE_OPTIONS);
    if (value) {
      memory.set(key, value);
      return value;
    }
  } catch {
    /* secure store can be unavailable after an install or in a test shell */
  }
  if (memory.get(key)) return memory.get(key) || "";
  const backup = await readBackup();
  const restored = backup[key] || "";
  if (restored) {
    memory.set(key, restored);
    try {
      await SecureStore.setItemAsync(key, restored, STORE_OPTIONS);
    } catch {
      /* keep the durable file copy */
    }
  }
  return restored;
}

export async function writeStore(key: string, value: string): Promise<void> {
  await remember(key, value);
  try {
    await SecureStore.setItemAsync(key, value, STORE_OPTIONS);
  } catch {
    try {
      await SecureStore.setItemAsync(key, value, STORE_OPTIONS);
    } catch {
      /* the document backup still survives an app update */
    }
  }
}

export async function deleteStore(key: string): Promise<void> {
  memory.delete(key);
  const backup = await readBackup();
  delete backup[key];
  await writeBackup(backup);
  try {
    await SecureStore.deleteItemAsync(key, STORE_OPTIONS);
  } catch {
    /* ignore */
  }
}
