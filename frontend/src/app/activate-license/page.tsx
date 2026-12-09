"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { api, apiJson, clearSession, deviceId } from "@/lib/api";
import { AuthCard } from "@/components/AuthCard";
import { homeFor } from "@/components/Shell";

type LicenseStatus = {
  licensed: boolean;
  required: boolean;
  status: string;
  detail: string;
};

export default function ActivateLicensePage() {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);
  const [detail, setDetail] = useState("Enter a license key to unlock this computer.");

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const me = await api("/api/v1/auth/me");
      if (cancelled) return;
      if (me.status === 401) {
        router.replace("/login");
        return;
      }
      if (!me.ok) {
        setError("Could not verify the session. Refresh and try again.");
        setReady(true);
        return;
      }
      const body = await me.json();
      try {
        const status = await apiJson<LicenseStatus>("/api/v1/licenses/status");
        if (cancelled) return;
        if (status.licensed) {
          if (typeof window !== "undefined" && window.maestroDesktop?.markLicensed) {
            await window.maestroDesktop.markLicensed();
          }
          router.replace(homeFor(body.roles || []));
          return;
        }
        setDetail(status.detail || detail);
        setReady(true);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "License status unavailable");
          setReady(true);
        }
      }
    })().catch(() => {
      if (!cancelled) {
        setError("Could not reach the desk. Refresh and try again.");
        setReady(true);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [router]);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const code = String(new FormData(form).get("code") || "").trim();
    setBusy(true);
    setError("");
    try {
      await apiJson("/api/v1/licenses/activate", {
        method: "POST",
        body: JSON.stringify({ code, device_id: deviceId() }),
      });
      if (typeof window !== "undefined" && window.maestroDesktop?.markLicensed) {
        await window.maestroDesktop.markLicensed();
      }
      const me = await apiJson<{ roles: string[] }>("/api/v1/auth/me");
      router.replace(homeFor(me.roles || []));
    } catch (err) {
      setError(err instanceof Error ? err.message : "License could not be activated");
    } finally {
      setBusy(false);
    }
  }

  async function logout() {
    await api("/api/v1/auth/logout", { method: "POST" });
    clearSession();
    if (typeof window !== "undefined" && window.maestroDesktop?.clearLicensed) {
      await window.maestroDesktop.clearLicensed();
    }
    router.replace("/login");
  }

  if (!ready) {
    return (
      <AuthCard title="Checking license">
        <p className="text-sm text-muted">Checking whether this computer is licensed…</p>
      </AuthCard>
    );
  }

  return (
    <AuthCard title="Activate license" error={error}>
      <p className="text-sm text-muted mb-3">{detail}</p>
      <form className="flex flex-col gap-3" onSubmit={onSubmit}>
        <input name="code" autoComplete="off" placeholder="MAE-XXXX-XXXX-XXXX" required />
        <button className="primary" type="submit" disabled={busy}>
          {busy ? "Activating…" : "Activate and continue"}
        </button>
      </form>
      <div className="text-sm text-muted mt-4 flex flex-wrap gap-3 justify-between">
        <button type="button" className="text-accent" onClick={logout}>
          Sign out
        </button>
        <Link href="/login">Back to sign in</Link>
      </div>
    </AuthCard>
  );
}
