"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { apiJson, ensureSession, hasAccessToken, saveSession } from "@/lib/api";
import { homeFor } from "@/components/Shell";
import { AuthCard } from "@/components/AuthCard";

async function withRetry<T>(run: () => Promise<T>, attempts = 3): Promise<T> {
  let last: unknown;
  for (let i = 0; i < attempts; i += 1) {
    try {
      return await run();
    } catch (err) {
      last = err;
      const message = err instanceof Error ? err.message.toLowerCase() : "";
      const transient = message.includes("waking up") || message.includes("temporary") || message.includes("try again") || message.includes("request failed");
      if (!transient || i === attempts - 1) throw err;
      await new Promise((resolve) => setTimeout(resolve, 600 * (i + 1)));
    }
  }
  throw last instanceof Error ? last : new Error("Login failed");
}

export default function LoginPage() {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [mfaToken, setMfaToken] = useState("");
  const [registerOpen, setRegisterOpen] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const ok = hasAccessToken() || (await ensureSession());
      if (!cancelled && ok) router.replace("/dashboard");
    })();
    apiJson<{ open: boolean }>("/api/v1/auth/register-open")
      .then((body) => setRegisterOpen(Boolean(body.open)))
      .catch(() => setRegisterOpen(false));
    return () => {
      cancelled = true;
    };
  }, [router]);

  async function finishLogin(accessToken: string, roles: string[]) {
    saveSession(accessToken);
    try {
      const status = await withRetry(() => apiJson<{ licensed: boolean }>("/api/v1/licenses/status"));
      if (!status.licensed) {
        router.push("/activate-license");
        return;
      }
      if (typeof window !== "undefined" && window.maestroDesktop?.markLicensed) {
        await window.maestroDesktop.markLicensed();
      }
    } catch {
      router.push("/activate-license");
      return;
    }
    router.push(homeFor(roles));
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      if (mfaToken) {
        const body = await withRetry(() =>
          apiJson<{ access_token: string }>("/api/v1/auth/mfa", {
            method: "POST",
            body: JSON.stringify({ mfa_token: mfaToken, code: form.get("code") }),
          }),
        );
        await finishLogin(body.access_token, []);
        return;
      }
      const body = await withRetry(() =>
        apiJson<{ access_token?: string; mfa_required?: boolean; mfa_token?: string; user?: { roles: string[] } }>("/api/v1/auth/login", {
          method: "POST",
          body: JSON.stringify({ email: form.get("email"), password: form.get("password") }),
        }),
      );
      if (body.mfa_required && body.mfa_token) {
        setMfaToken(body.mfa_token);
        return;
      }
      if (!body.access_token) {
        setError("Sign-in did not return a session. Try again.");
        return;
      }
      await finishLogin(body.access_token, body.user?.roles || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title="Sign in" error={error}>
      <form className="flex flex-col gap-3" onSubmit={onSubmit}>
        {mfaToken ? (
          <>
            <p className="text-sm text-muted">Password accepted. Enter the Google Authenticator code.</p>
            <input name="code" inputMode="numeric" autoComplete="one-time-code" placeholder="Google Authenticator code" required />
          </>
        ) : (
          <>
            <input name="email" type="email" placeholder="Email" required />
            <input name="password" type="password" placeholder="Password" required />
          </>
        )}
        <button className="primary" type="submit" disabled={busy}>
          {busy ? "Signing in…" : mfaToken ? "Confirm code" : "Enter desk"}
        </button>
      </form>
      <p className="text-sm text-muted mt-3">
        Phone wallet: <Link href="/m/">open /m/</Link>
      </p>
      <div className="text-sm text-muted mt-4 flex flex-wrap gap-3 justify-between">
        {registerOpen ? <Link href="/register">Create a firm</Link> : null}
        <Link href="/join">Apply to join</Link>
        <Link href="/forgot-password">Reset password</Link>
        <Link href="/account-recovery">Lost the account</Link>
      </div>
    </AuthCard>
  );
}
