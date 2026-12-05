"use client";

import { useEffect, useState } from "react";
import { apiJson } from "@/lib/api";

export type RegisteredMiningServer = {
  id: string;
  label: string;
  ip_address: string;
  specs: string;
  expires_at: string;
  status: string;
  days_left: number;
  expiring_soon: boolean;
};

export function RegisteredServersPanel({ everyone = false }: { everyone?: boolean }) {
  const [rows, setRows] = useState<RegisteredMiningServer[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  function load() {
    const path = everyone ? "/api/v1/chain/mining/servers/registered?everyone=1" : "/api/v1/chain/mining/servers/registered";
    apiJson<{ servers: RegisteredMiningServer[] }>(path)
      .then((body) => {
        setRows(body.servers || []);
        setError("");
      })
      .catch((err: Error) => setError(err.message));
  }

  useEffect(() => {
    load();
    const timer = window.setInterval(load, 15000);
    return () => window.clearInterval(timer);
  }, [everyone]);

  async function addServer(form: FormData) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await apiJson("/api/v1/chain/mining/servers/registered", {
        method: "POST",
        body: JSON.stringify({
          ip_address: String(form.get("ip_address") || "").trim(),
          specs: String(form.get("specs") || "").trim(),
          expires_at: String(form.get("expires_at") || "").trim(),
          label: String(form.get("label") || "").trim(),
        }),
      });
      setNotice("Mining server saved.");
      load();
      (document.getElementById("register-server-form") as HTMLFormElement | null)?.reset();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Server was not saved");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="coin-panel overflow-x-auto">
      <h2 className="font-semibold mb-2">Registered mining servers</h2>
      <p className="text-sm text-muted mb-3">Servers Project Coin mines from. Expiring ones are flagged so you can renew before they go offline.</p>
      {error ? <p className="text-loss text-sm mb-2">{error}</p> : null}
      {notice ? <p className="text-profit text-sm mb-2">{notice}</p> : null}
      <table className="coin-table">
        <thead>
          <tr>
            <th>Server</th>
            <th>IP</th>
            <th>Specs</th>
            <th>Expires</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              <td>{row.label || row.ip_address}</td>
              <td className="num">{row.ip_address}</td>
              <td>{row.specs || "—"}</td>
              <td>{row.expires_at ? new Date(row.expires_at).toLocaleDateString() : "—"}</td>
              <td className={row.status === "expired" ? "text-loss" : row.expiring_soon ? "text-warn" : ""}>
                {row.status === "expired" ? "Expired" : row.expiring_soon ? `${row.days_left} days left` : `${row.days_left} days left`}
              </td>
            </tr>
          ))}
          {rows.length === 0 ? <tr><td colSpan={5}>No mining servers registered yet.</td></tr> : null}
        </tbody>
      </table>
      {!everyone ? (
        <form
          id="register-server-form"
          className="grid sm:grid-cols-2 gap-2 mt-4"
          onSubmit={(event) => {
            event.preventDefault();
            addServer(new FormData(event.currentTarget));
          }}
        >
          <input name="label" placeholder="Optional label" />
          <input name="ip_address" placeholder="Server IP address" required />
          <input name="specs" placeholder="Server specs" maxLength={400} required />
          <input name="expires_at" type="date" required />
          <button className="primary sm:col-span-2 justify-self-start" type="submit" disabled={busy}>
            {busy ? "Saving…" : "Add mining server"}
          </button>
        </form>
      ) : null}
    </section>
  );
}
