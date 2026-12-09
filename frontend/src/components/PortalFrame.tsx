"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, clearSession } from "@/lib/api";
import { ThemeToggle } from "@/components/ThemeToggle";

export function PortalFrame({ title, children }: { title: string; children: React.ReactNode }) {
  const router = useRouter();
  const [email, setEmail] = useState("");

  useEffect(() => {
    let cancelled = false;
    api("/api/v1/portal/home")
      .then(async (response) => {
        if (cancelled) return;
        if (response.status === 401) {
          router.replace("/login");
          return;
        }
        if (!response.ok) return;
        const body = await response.json();
        if (!cancelled) setEmail(body.email || "");
      })
      .catch(() => {
        /* keep portal chrome up on transient network errors */
      });
    return () => {
      cancelled = true;
    };
  }, [router]);

  async function logout() {
    await api("/api/v1/auth/logout", { method: "POST" });
    clearSession();
    router.replace("/login");
  }

  return (
    <div className="min-h-screen">
      <header className="h-[52px] bg-panel border-b border-line px-5 flex items-center justify-between">
        <div className="font-semibold">{title}</div>
        <div className="flex items-center gap-3 text-sm text-muted">
          <span>{email}</span>
          <ThemeToggle />
          <button className="ghost" type="button" onClick={logout}>Log out</button>
        </div>
      </header>
      <main className="max-w-4xl mx-auto p-6">{children}</main>
    </div>
  );
}
