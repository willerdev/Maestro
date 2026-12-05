"use client";

import type { HostMetrics } from "@/lib/coin";

function formatBytes(value?: number) {
  const amount = Number(value || 0);
  if (amount <= 0) return "—";
  if (amount < 1024) return `${amount} B`;
  if (amount < 1024 ** 2) return `${(amount / 1024).toFixed(1)} KB`;
  if (amount < 1024 ** 3) return `${(amount / 1024 ** 2).toFixed(1)} MB`;
  return `${(amount / 1024 ** 3).toFixed(2)} GB`;
}

function formatRate(value?: number) {
  const amount = Number(value || 0);
  if (amount <= 0) return "—";
  if (amount < 1024) return `${amount} B/s`;
  if (amount < 1024 ** 2) return `${(amount / 1024).toFixed(1)} KB/s`;
  return `${(amount / 1024 ** 2).toFixed(1)} MB/s`;
}

export function HostMetricsPanel({ host }: { host?: HostMetrics | null }) {
  if (!host) return null;
  const load = (host.load_avg || []).map((value) => value.toFixed(2)).join(" · ") || "—";
  return (
    <section className="coin-panel">
      <h2 className="font-semibold mb-2">Mining node</h2>
      <p className="text-sm text-muted mb-3">
        Live CPU, memory, disk, and network from the computer running Project Coin mining
        {host.hostname ? ` (${host.hostname})` : ""}.
      </p>
      <div className="coin-grid">
        <Stat label="CPU" value={host.cpu_model || "—"} wide />
        <Stat label="Cores" value={String(host.cpu_cores || 0)} />
        <Stat label="CPU use" value={`${Number(host.cpu_percent || 0).toFixed(1)}%`} />
        <Stat label="Load" value={load} />
        <Stat label="RAM" value={`${host.ram_used_mb || 0} / ${host.ram_total_mb || 0} MB`} />
        <Stat label="RAM use" value={`${Number(host.ram_percent || 0).toFixed(1)}%`} />
        <Stat label="Disk" value={`${Number(host.disk_used_gb || 0).toFixed(1)} / ${Number(host.disk_total_gb || 0).toFixed(1)} GB`} />
        <Stat label="Disk use" value={`${Number(host.disk_percent || 0).toFixed(1)}%`} />
        <Stat label="Net sent" value={formatBytes(host.net_bytes_sent)} />
        <Stat label="Net received" value={formatBytes(host.net_bytes_recv)} />
        <Stat label="Upload" value={formatRate(host.net_send_bps)} />
        <Stat label="Download" value={formatRate(host.net_recv_bps)} />
        <Stat label="Platform" value={host.platform || "—"} wide />
      </div>
    </section>
  );
}

function Stat({ label, value, wide = false }: { label: string; value: string; wide?: boolean }) {
  return (
    <div className={`coin-stat${wide ? " sm:col-span-2" : ""}`}>
      <span>{label}</span>
      <strong className="num break-all">{value}</strong>
    </div>
  );
}
