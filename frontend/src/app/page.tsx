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
      router.replace(ok ? "/dashboard" : "/login");
    })();
    return () => {
      cancelled = true;
    };
  }, [router]);
  return null;
}
