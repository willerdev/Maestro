"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { ensureSession, hasAccessToken } from "@/lib/api";

export default function Home() {
  const router = useRouter();
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const ok = hasAccessToken() || (await ensureSession());
      if (cancelled) return;
      const path = window.location.pathname.replace(/\/$/, "") || "/";
      if (process.env.NEXT_PUBLIC_CAPACITOR === "1" && path !== "/") {
        router.replace(ok ? `${path}/` : "/login/");
        return;
      }
      router.replace(ok ? "/dashboard" : "/login");
    })();
    return () => {
      cancelled = true;
    };
  }, [router]);
  return null;
}
