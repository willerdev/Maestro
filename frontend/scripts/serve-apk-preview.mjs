import fs from "fs";
import http from "http";
import path from "path";
import { fileURLToPath } from "url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "out");
const port = Number(process.env.PORT || 4173);
const types = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json",
  ".txt": "text/plain; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".ico": "image/x-icon",
  ".woff2": "font/woff2",
};

function mapDynamic(urlPath) {
  return urlPath
    .replace(/^\/accounts\/(?!new(?:\/|$)|_(?:\/|$))[^/]+/, "/accounts/_")
    .replace(/^\/funds\/(?!_(?:\/|$))[^/]+/, "/funds/_")
    .replace(/^\/pass-props\/(?!_(?:\/|$))[^/]+/, "/pass-props/_");
}

function resolveFile(urlPath) {
  const mapped = mapDynamic(urlPath);
  const candidates = [mapped, mapped.endsWith("/") ? `${mapped}index.html` : `${mapped}/index.html`, `${mapped}.html`];
  for (const candidate of candidates) {
    const file = path.normalize(path.join(root, candidate));
    if (!file.startsWith(root)) continue;
    if (fs.existsSync(file) && fs.statSync(file).isFile()) return file;
  }
  return path.join(root, "index.html");
}

http
  .createServer((req, res) => {
    const urlPath = decodeURIComponent((req.url || "/").split("?")[0]);
    const file = resolveFile(urlPath === "/" ? "/index.html" : urlPath);
    const ext = path.extname(file);
    res.writeHead(200, { "Content-Type": types[ext] || "application/octet-stream", "Cache-Control": "no-store" });
    fs.createReadStream(file).pipe(res);
  })
  .listen(port, "127.0.0.1", () => {
    console.log(`Maestro APK preview http://127.0.0.1:${port}`);
  });
