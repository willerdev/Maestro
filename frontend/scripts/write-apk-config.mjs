import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const api = (process.env.NEXT_PUBLIC_API_URL || process.env.MAESTRO_APK_API_URL || "http://10.0.2.2:8000").replace(/\/$/, "");
const body = `window.MAESTRO_API_URL = ${JSON.stringify(api)};\n`;

fs.writeFileSync(path.join(root, "public", "maestro-config.js"), body);
const outDir = path.join(root, "out");
if (fs.existsSync(outDir)) {
  fs.writeFileSync(path.join(outDir, "maestro-config.js"), body);
}
console.log(`APK API URL: ${api}`);
