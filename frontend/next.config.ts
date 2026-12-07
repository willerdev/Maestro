import type { NextConfig } from "next";

// Desk on Render still points INTERNAL_API_URL at maestro-vt98, which is an old
// deploy without Flash Yield. Prefer a current API upstream until vt98 is
// redeployed from main (Manual Deploy on the Python service).
const configured = process.env.INTERNAL_API_URL || "";
const staleVt98 = !configured || configured.includes("maestro-vt98.onrender.com");
const api = staleVt98
  ? process.env.MAESTRO_API_UPSTREAM || "https://8aa2af530ad5f2.app.lhr.life"
  : configured;

const nextConfig: NextConfig = {
  output: "standalone",
  outputFileTracingRoot: process.cwd(),
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
  },
};

export default nextConfig;
