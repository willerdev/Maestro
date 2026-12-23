"use client";

import { useCallback, useEffect, useState, type ReactNode } from "react";
import { apiJson } from "@/lib/api";

export type HistoryRow = { id: string; kind: string; points: number; balance_after: number; description: string; created_at: string };

export const KIND_LABELS: Record<string, string> = {
  earn: "Earned",
  redeem: "Redeemed",
  adjust: "Adjusted",
  reversal: "Reversed",
  refund: "Returned",
};

export function points(value: number) {
  return `${value.toLocaleString()} MP`;
}

export function signed(value: number) {
  return `${value > 0 ? "+" : ""}${value.toLocaleString()} MP`;
}

export function day(value: string) {
  return value ? new Date(value).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "";
}

export function moment(value: string) {
  return value ? new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "";
}

export function money(cents: number) {
  return (cents / 100).toLocaleString(undefined, { style: "currency", currency: "USD" });
}

export function useRemote<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const reload = useCallback(
    () =>
      apiJson<T>(path)
        .then((body) => {
          setData(body);
          setError("");
        })
        .catch((reason: Error) => setError(reason.message)),
    [path],
  );
  useEffect(() => {
    reload();
  }, [reload]);
  return { data, error, reload };
}

export function Meter({ value, label }: { value: number; label: string }) {
  const share = Math.max(0, Math.min(100, value));
  return (
    <div className="meter" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={share}>
      <i style={{ width: `${share}%` }} />
    </div>
  );
}

export function Metric({ label, value, note, tone = "" }: { label: string; value: ReactNode; note?: ReactNode; tone?: string }) {
  return (
    <div className={`metric ${tone}`}>
      <div className="label">{label}</div>
      <div className="value num">{value}</div>
      {note ? <div className="mt-1 text-xs text-muted">{note}</div> : null}
    </div>
  );
}

export function Status({ error, message }: { error?: string; message?: string }) {
  if (!error && !message) return null;
  return (
    <p className={`mb-3 text-sm ${error ? "text-loss" : "text-profit"}`} role={error ? "alert" : "status"}>
      {error || message}
    </p>
  );
}

/** Tabs remembered in the address, so a reload or a shared link opens the same section. */
export function useTab<T extends string>(tabs: readonly (readonly [T, string])[]) {
  const [tab, setTab] = useState<T>(tabs[0][0]);
  useEffect(() => {
    function read() {
      const wanted = window.location.hash.slice(1);
      setTab(tabs.find(([key]) => key === wanted)?.[0] ?? tabs[0][0]);
    }
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, [tabs]);
  function choose(next: T) {
    window.history.replaceState(null, "", `#${next}`);
    setTab(next);
  }
  return [tab, choose] as const;
}

export function Tabs<T extends string>({ tabs, tab, choose, label }: { tabs: readonly (readonly [T, string])[]; tab: T; choose: (next: T) => void; label: string }) {
  return (
    <nav className="tab-row" aria-label={label}>
      {tabs.map(([key, text]) => (
        <button key={key} type="button" className={key === tab ? "on" : ""} aria-current={key === tab ? "page" : undefined} onClick={() => choose(key)}>
          {text}
        </button>
      ))}
    </nav>
  );
}
