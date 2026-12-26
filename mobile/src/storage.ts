import * as SecureStore from "expo-secure-store";

const memory = new Map<string, string>();

export async function readStore(key: string): Promise<string> {
  try {
    const value = await SecureStore.getItemAsync(key);
    if (value) return value;
  } catch {
    /* secure store can be unavailable in a test shell */
  }
  return memory.get(key) || "";
}

export async function writeStore(key: string, value: string): Promise<void> {
  memory.set(key, value);
  try {
    await SecureStore.setItemAsync(key, value);
  } catch {
    try {
      await SecureStore.setItemAsync(key, value);
    } catch {
      /* keep the in-memory copy */
    }
  }
}

export async function deleteStore(key: string): Promise<void> {
  memory.delete(key);
  try {
    await SecureStore.deleteItemAsync(key);
  } catch {
    /* ignore */
  }
}
