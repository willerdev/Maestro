"use client";

import { useEffect, useState } from "react";
import { apiJson } from "@/lib/api";

type OnlineServer = {
  id: string;
  label: string;
  ip_address: string;
  hostname: string;
  specs: string;
  cpu_model: string;
  cpu_cores: number;
  cpu_percent: number;
  ram_total_mb: number;
  ram_used_mb: number;
  ram_percent: number;
  disk_total_gb: number;
  disk_used_gb: number;
  hashrate: number;
  mining_active: boolean;
  online: boolean;
  last_seen: string;
  expires_at: string;
  days_left: number;
  expiring_soon: boolean;
  status: string;
  agent_version: string;
  platform: string;
};

export default function OnlineServersPage() {
  const [rows, setRows] = useState<OnlineServer[]>([]);
  const [all, setAll] = useState<OnlineServer[]>([]);
  const [error, setError] = useState("");

  function load() {
    Promise.all([
      apiJson<{ servers: OnlineServer[] }>("/api/v1/chain/mining/servers/online?everyone=1").catch(() =>
        apiJson<{ servers: OnlineServer[] }>("/api/v1/chain/mining/servers/online")
      ),
      apiJson<{ servers: OnlineServer[] }>("/api/v1/chain/mining/servers/registered?everyone=1").catch(() =>
        apiJson<{ servers: OnlineServer[] }>("/api/v1/chain/mining/servers/registered")
      ),
    ])
      .then(([online, registered]) => {
        setRows(online.servers || []);
        setAll(registered.servers || []);
        setError("");
      })
      .catch((err: Error) => setError(err.message));
  }

  useEffect(() => {
    load();
    const timer = window.setInterval(load, 5000);
    return () => window.clearInterval(timer);
  }, []);

  const offline = all.filter((row) => !row.online);

  return (
    <>
      <header className="coin-hero">
        <p className="coin-kicker">Live fleet</p>
        <p className="coin-balance">{rows.length} online</p>
        <p className="text-sm text-muted">
          Remote Windows (or Linux) agents heartbeat CPU, RAM, disk, and hashrate into Maestro. Download the agent from the phone host{" "}
          <code>/m/agent/</code> (API base + <code>/m/agent/maestro_mining_agent.py</code>).
        </p>
      </header>
      {error ? <p className="text-loss">{error}</p> : null}
      <section className="coin-panel overflow-x-auto">
        <h2 className="font-semibold mb-2">Online mining servers</h2>
        <table className="coin-table">
          <thead>
            <tr>
              <th>Server</th>
              <th>IP</th>
              <th>CPU</th>
              <th>RAM</th>
              <th>Disk</th>
              <th>Hashrate</th>
              <th>Mining</th>
              <th>Last seen</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>
                  <div>{row.label || row.hostname || row.ip_address}</div>
                  <div className="text-xs text-muted">{row.hostname || row.cpu_model}</div>
                </td>
                <td className="num">{row.ip_address}</td>
                <td className="num">{row.cpu_cores ? `${row.cpu_cores} · ${Number(row.cpu_percent || 0).toFixed(0)}%` : "—"}</td>
                <td className="num">{row.ram_total_mb ? `${row.ram_used_mb}/${row.ram_total_mb} MB` : "—"}</td>
                <td className="num">{row.disk_total_gb ? `${Number(row.disk_used_gb).toFixed(0)}/${Number(row.disk_total_gb).toFixed(0)} GB` : "—"}</td>
                <td className="num">{Number(row.hashrate || 0).toFixed(0)} H/s</td>
                <td>{row.mining_active ? "On" : "Idle"}</td>
                <td>{row.last_seen ? new Date(row.last_seen).toLocaleTimeString() : "—"}</td>
              </tr>
            ))}
            {rows.length === 0 ? <tr><td colSpan={8}>No agents online yet. Start maestro_mining_agent.py on a registered server.</td></tr> : null}
          </tbody>
        </table>
      </section>
      <section className="coin-panel overflow-x-auto mt-3">
        <h2 className="font-semibold mb-2">Registered but offline</h2>
        <table className="coin-table">
          <thead>
            <tr>
              <th>Server</th>
              <th>IP</th>
              <th>Expires</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {offline.map((row) => (
              <tr key={row.id}>
                <td>{row.label || row.ip_address}</td>
                <td className="num">{row.ip_address}</td>
                <td>{row.expires_at ? new Date(row.expires_at).toLocaleDateString() : "—"}</td>
                <td className={row.status === "expired" || row.expiring_soon ? "text-loss" : ""}>
                  {row.status === "expired" ? "Expired" : row.expiring_soon ? `${row.days_left} days left` : "Offline"}
                </td>
              </tr>
            ))}
            {offline.length === 0 ? <tr><td colSpan={4}>Every registered server is online.</td></tr> : null}
          </tbody>
        </table>
      </section>
    </>
  );
}
