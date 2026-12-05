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
  online?: boolean;
  hostname?: string;
  cpu_percent?: number;
  ram_percent?: number;
  hashrate?: number;
  mining_active?: boolean;
  last_seen?: string;
  agent_token?: string;
  agent_command_pending?: boolean;
};

export function RegisteredServersPanel({ everyone = false }: { everyone?: boolean }) {
  const [rows, setRows] = useState<RegisteredMiningServer[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [tokenNote, setTokenNote] = useState("");
  const [selected, setSelected] = useState<string>("");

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
    const timer = window.setInterval(load, 10000);
    return () => window.clearInterval(timer);
  }, [everyone]);

  async function addServer(form: FormData) {
    setBusy(true);
    setError("");
    setNotice("");
    setTokenNote("");
    try {
      const created = await apiJson<RegisteredMiningServer>("/api/v1/chain/mining/servers/registered", {
        method: "POST",
        body: JSON.stringify({
          ip_address: String(form.get("ip_address") || "").trim(),
          specs: String(form.get("specs") || "").trim(),
          expires_at: String(form.get("expires_at") || "").trim(),
          label: String(form.get("label") || "").trim(),
        }),
      });
      setNotice("Mining server saved.");
      if (created.agent_token) {
        setTokenNote(`Agent token (save now): ${created.agent_token}`);
        try {
          await navigator.clipboard.writeText(String(created.agent_token));
        } catch {
          /* ignore */
        }
      }
      load();
      (document.getElementById("register-server-form") as HTMLFormElement | null)?.reset();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Server was not saved");
    } finally {
      setBusy(false);
    }
  }

  async function showToken(id: string) {
    setBusy(true);
    setError("");
    setSelected(id);
    try {
      const row = await apiJson<RegisteredMiningServer>(`/api/v1/chain/mining/servers/registered/${id}/reveal-token`, { method: "POST" });
      setTokenNote(`Agent token for ${row.label || row.ip_address}: ${row.agent_token}`);
      try {
        await navigator.clipboard.writeText(String(row.agent_token || ""));
        setNotice("Agent token copied. Paste it into the Windows agent config.json.");
      } catch {
        setNotice("Copy the agent token below into the Windows agent config.json.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Token could not be shown");
    } finally {
      setBusy(false);
    }
  }

  async function rotateToken(id: string) {
    setBusy(true);
    setError("");
    try {
      const row = await apiJson<RegisteredMiningServer>(`/api/v1/chain/mining/servers/registered/${id}/rotate-token`, { method: "POST" });
      setTokenNote(`New agent token for ${row.label || row.ip_address}: ${row.agent_token}`);
      setNotice("Token rotated. Update config.json on the server.");
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Token was not rotated");
    } finally {
      setBusy(false);
    }
  }

  async function restartAgent(id: string) {
    setBusy(true);
    setError("");
    try {
      const row = await apiJson<{ detail?: string; label?: string; ip_address?: string }>(
        `/api/v1/chain/mining/servers/registered/${id}/restart-agent`,
        { method: "POST" },
      );
      setNotice(row.detail || `Restart queued for ${row.label || row.ip_address}.`);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Restart was not queued");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="coin-panel overflow-x-auto">
      <h2 className="font-semibold mb-2">Registered mining servers</h2>
      <p className="text-sm text-muted mb-3">
        Click a server to show its agent token. Use Restart agent to queue a remote restart (agent picks it up on the next heartbeat). Download the agent from API <code>/m/agent/</code>.
      </p>
      {error ? <p className="text-loss text-sm mb-2">{error}</p> : null}
      {notice ? <p className="text-profit text-sm mb-2">{notice}</p> : null}
      {tokenNote ? <p className="text-sm mb-2 break-all">{tokenNote}</p> : null}
      <table className="coin-table">
        <thead>
          <tr>
            <th>Server</th>
            <th>IP</th>
            <th>Specs</th>
            <th>Live</th>
            <th>Expires</th>
            <th>Status</th>
            {!everyone ? <th>Agent</th> : null}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row.id}
              className={selected === row.id ? "bg-black/5 cursor-pointer" : "cursor-pointer"}
              onClick={() => {
                if (!everyone) showToken(row.id);
              }}
            >
              <td>
                {row.label || row.ip_address}
                {row.hostname ? <div className="text-xs text-muted">{row.hostname}</div> : null}
              </td>
              <td className="num">{row.ip_address}</td>
              <td>{row.specs || "—"}</td>
              <td className="num">
                {row.online ? (
                  <>
                    <span className="text-profit">Online</span>
                    <div className="text-xs text-muted">
                      CPU {Number(row.cpu_percent || 0).toFixed(0)}% · RAM {Number(row.ram_percent || 0).toFixed(0)}%
                      {row.mining_active ? ` · ${Number(row.hashrate || 0).toFixed(0)} H/s` : ""}
                    </div>
                  </>
                ) : (
                  <span className="text-muted">Offline</span>
                )}
              </td>
              <td>{row.expires_at ? new Date(row.expires_at).toLocaleDateString() : "—"}</td>
              <td className={row.status === "expired" ? "text-loss" : row.expiring_soon ? "text-loss" : ""}>
                {row.status === "expired" ? "Expired" : `${row.days_left} days left`}
                {row.agent_command_pending ? <div className="text-xs text-muted">Restart queued</div> : null}
              </td>
              {!everyone ? (
                <td className="whitespace-nowrap" onClick={(event) => event.stopPropagation()}>
                  <button type="button" className="text-sm text-accent mr-2" disabled={busy} onClick={() => showToken(row.id)}>
                    Show token
                  </button>
                  <button type="button" className="text-sm text-accent mr-2" disabled={busy} onClick={() => restartAgent(row.id)}>
                    Restart agent
                  </button>
                  <button type="button" className="text-sm text-muted" disabled={busy} onClick={() => rotateToken(row.id)}>
                    New token
                  </button>
                </td>
              ) : null}
            </tr>
          ))}
          {rows.length === 0 ? <tr><td colSpan={everyone ? 6 : 7}>No mining servers registered yet.</td></tr> : null}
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
