import type { NextConfig } from "next";

const api = process.env.INTERNAL_API_URL || "http://127.0.0.1:8000";
const capacitor = process.env.CAPACITOR_BUILD === "1";

const nextConfig: NextConfig = capacitor
  ? {
      output: "export",
      trailingSlash: true,
      images: { unoptimized: true },
    }
  : {
      output: "standalone",
      outputFileTracingRoot: process.cwd(),
      async rewrites() {
        return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
      },
    };

export default nextConfig;
