import { cpSync, existsSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const source = join(root, "..", "backend", "app", "mobile");
const target = join(root, "public", "m");

if (!existsSync(join(source, "index.html"))) {
  if (existsSync(join(target, "index.html"))) {
    console.log("Phone UI already present in frontend/public/m");
    process.exit(0);
  }
  console.warn("backend/app/mobile not found; skipping phone UI sync");
  process.exit(0);
}

mkdirSync(target, { recursive: true });
for (const name of ["index.html", "app.css", "app.js"]) {
  cpSync(join(source, name), join(target, name));
}
const agentSource = join(source, "agent");
const agentTarget = join(target, "agent");
if (existsSync(agentSource)) {
  mkdirSync(agentTarget, { recursive: true });
  for (const name of ["maestro_mining_agent.py", "README.md"]) {
    const file = join(agentSource, name);
    if (existsSync(file)) cpSync(file, join(agentTarget, name));
  }
}
console.log("Synced phone wallet UI into frontend/public/m");
