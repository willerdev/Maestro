import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const desktopRoot = path.resolve(__dirname, "..");
const repoRoot = path.resolve(desktopRoot, "..");
const frontendRoot = path.join(repoRoot, "frontend");
const standaloneRoot = path.join(frontendRoot, ".next", "standalone");
const targetRoot = path.join(desktopRoot, "ui");

function mustExist(p, hint) {
  if (!fs.existsSync(p)) {
    throw new Error(`${hint}\nMissing: ${p}`);
  }
}

function copyDir(src, dest) {
  fs.mkdirSync(dest, { recursive: true });
  fs.cpSync(src, dest, { recursive: true, force: true });
}

mustExist(path.join(standaloneRoot, "server.js"), "Build the frontend first: cd frontend && npm run build");
mustExist(path.join(frontendRoot, ".next", "static"), "Frontend build is incomplete (missing .next/static).");

fs.rmSync(targetRoot, { recursive: true, force: true });
copyDir(standaloneRoot, targetRoot);

const staticDest = path.join(targetRoot, ".next", "static");
fs.mkdirSync(path.dirname(staticDest), { recursive: true });
copyDir(path.join(frontendRoot, ".next", "static"), staticDest);

const publicSrc = path.join(frontendRoot, "public");
if (fs.existsSync(publicSrc)) {
  copyDir(publicSrc, path.join(targetRoot, "public"));
}

// Ensure config example lands beside packaged resources for operators.
fs.copyFileSync(
  path.join(desktopRoot, "config.example.json"),
  path.join(targetRoot, "config.example.json"),
);

console.log(`Prepared desktop UI at ${targetRoot}`);
