"use client";

import { useEffect, useState } from "react";
import { RegisteredServersPanel } from "@/components/project-coin/RegisteredServersPanel";
import { apiJson } from "@/lib/api";
import type { HybridPlan } from "@/lib/coin";

type Purchase = { activated: boolean; upgrade?: { plan: string } };

export default function VirtualServersPage() {
  const [servers, setServers] = useState<HybridPlan[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [pending, setPending] = useState<HybridPlan | null>(null);
  const [busy, setBusy] = useState(false);

  function load() {
    apiJson<HybridPlan[]>("/api/v1/chain/mining/plans")
      .then((rows) => {
        setServers(rows.filter((row) => row.kind === "server"));
        setError("");
      })
      .catch((err: Error) => setError(err.message));
  }

  useEffect(() => { load(); }, []);

  async function rent(server: HybridPlan) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await apiJson<Purchase>("/api/v1/chain/mining/upgrades", {
        method: "POST",
        body: JSON.stringify({ plan_id: server.id, method: "wallet" }),
      });
      setPending(null);
      setNotice(result.activated ? `${result.upgrade?.plan || server.name} is online. Mined Project Coin can be converted to the USDT wallet after 24 hours.` : "The rental is waiting for payment.");
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The server was not rented");
    } finally {
      setBusy(false);
    }
  }

  const active = servers.find((row) => row.active);

  return (
    <>
      <header className="coin-hero">
        <p className="coin-kicker">Virtual infrastructure</p>
        <p className="coin-balance">{active ? active.name : "Server catalog"}</p>
        <p className="text-sm text-muted">Rent one virtual server for 30 days with USDT already in the wallet. The estimate is the Project Coin that server mines while the rental is active. It is not a guaranteed cash profit. Convert mined coin to the USDT wallet after it has worked for 24 hours.</p>
      </header>
      {error ? <p className="text-loss">{error}</p> : null}
      {notice ? <p className="text-profit">{notice}</p> : null}
      <RegisteredServersPanel />
      <div className="plan-grid">
        {servers.map((server) => (
          <article key={server.id} className={`plan-card ${server.active ? "on" : ""}`}>
            <p className="coin-kicker">{server.active ? "Active rental" : server.tier}</p>
            <h2>{server.name}</h2>
            <p className="plan-price num">${trim(server.price)} <span className="text-sm text-muted">/ 30 days</span></p>
            <div className="server-specs">
              <Spec label="vCPU" value={String(server.vcpu || 0)} />
              <Spec label="Memory" value={`${server.memory_gb || 0} GB`} />
              <Spec label="Disk" value={`${server.disk_gb || 0} GB`} />
            </div>
            <p className="text-sm mt-3">Estimated {trim(server.estimate_daily_pcoin || "0")} PCoin / day</p>
            <p className="text-sm text-muted">About ${trim(server.estimate_daily_usdt || "0")} USDT a day · ${trim(server.estimate_term_usdt || "0")} over the rental</p>
            {server.active ? <p className="text-sm text-profit mt-3">This server is mining on your login.</p> : <button className="primary mt-3" type="button" onClick={() => setPending(server)}>Rent with wallet</button>}
          </article>
        ))}
        {servers.length === 0 ? <p className="text-muted">Loading the server catalog…</p> : null}
      </div>
      {pending ? (
        <div className="plan-modal" role="dialog" aria-modal="true" aria-labelledby="rent-title">
          <div className="coin-panel plan-dialog">
            <h2 id="rent-title">Rent {pending.name}</h2>
            <p className="text-sm mt-2">{pending.vcpu} vCPU, {pending.memory_gb} GB memory, {pending.disk_gb} GB SSD. ${trim(pending.price)} USDT is taken from the wallet for 30 days. Estimated output is {trim(pending.estimate_daily_pcoin || "0")} PCoin per day, about ${trim(pending.estimate_term_usdt || "0")} if it stays online for the full rental and the coin is later converted.</p>
            <div className="coin-actions mt-4">
              <button className="primary" type="button" disabled={busy} onClick={() => rent(pending)}>{busy ? "Renting…" : "Pay from wallet"}</button>
              <button type="button" onClick={() => setPending(null)}>Cancel</button>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}

function Spec({ label, value }: { label: string; value: string }) {
  return <div className="coin-stat"><span>{label}</span><strong className="num">{value}</strong></div>;
}

function trim(value: string) {
  return value.replace(/\.?0+$/, "");
}
