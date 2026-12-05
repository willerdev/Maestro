"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import { ExtraWallets } from "@/components/ExtraWallets";
import { PageTitle } from "@/components/Shell";
import { apiJson } from "@/lib/api";

type VaultOverview = {
  configured?: boolean;
  detail?: string;
  network?: string;
  chain_id?: number;
  contract_address?: string;
  token_address?: string;
  token_symbol?: string;
  paused?: boolean;
  owner?: string;
  minimum_deposit?: string;
  total_deposits?: string;
  total_withdrawals?: string;
  contract_token_balance?: string;
  active_depositors?: number;
  verified_transactions?: number;
  pending_transactions?: number;
  failed_transactions?: number;
  block_number?: number;
  reconciled?: boolean;
  explorer_url?: string;
  source?: string;
  legacy_ledger_active?: boolean;
};

type TxRow = {
  id: string;
  wallet_address: string;
  event_type: string;
  amount: string;
  tx_hash: string;
  status: string;
  confirmations: number;
  block_number: number;
  explorer_url?: string;
  occurred_at?: string;
};

type Desk = {
  min_deposit: string;
  wallet_usdt: string;
  accounts: { id: string; display_name: string; account_number: string }[];
  positions: { id: string; account: string; principal: string; yield_earned: string; held: string; status: string }[];
  vault?: VaultOverview;
};

export default function ContractsPage() {
  const [desk, setDesk] = useState<Desk | null>(null);
  const [vault, setVault] = useState<VaultOverview | null>(null);
  const [txs, setTxs] = useState<TxRow[]>([]);
  const [wallet, setWallet] = useState("");
  const [amount, setAmount] = useState("2000");
  const [txHash, setTxHash] = useState("");
  const [prepare, setPrepare] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState("");
  const [detail, setDetail] = useState("");
  const [userBalance, setUserBalance] = useState("");

  function load() {
    return Promise.all([
      apiJson<Desk>("/api/v1/contracts/desk").then((body) => {
        setDesk(body);
        setVault(body.vault || null);
        if (!wallet && body.accounts[0]?.account_number) setWallet(body.accounts[0].account_number);
      }),
      apiJson<{ transactions: TxRow[] }>("/api/v1/contracts/transactions?limit=50")
        .then((body) => setTxs(body.transactions || []))
        .catch(() => setTxs([])),
    ]).catch((err: Error) => setError(err.message));
  }

  useEffect(() => {
    load();
    const timer = window.setInterval(load, 15000);
    return () => window.clearInterval(timer);
  }, []);

  async function refreshBalance() {
    if (!wallet.trim()) return;
    setError("");
    try {
      const body = await apiJson<{ on_chain_balance: string; activated: boolean }>(`/api/v1/contracts/balance/${wallet.trim()}`);
      setUserBalance(`${body.on_chain_balance} · ${body.activated ? "activated" : "not activated"}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Balance was not read");
    }
  }

  async function prep(kind: "deposit" | "withdraw") {
    setError("");
    setDetail("");
    setPrepare(null);
    try {
      const body = await apiJson<Record<string, unknown>>(`/api/v1/contracts/${kind}/prepare`, {
        method: "POST",
        body: JSON.stringify({ wallet_address: wallet.trim(), amount }),
      });
      setPrepare(body);
      setDetail(`Prepared ${kind}. Sign the returned calldata in your wallet. Maestro does not store private keys.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Prepare failed");
    }
  }

  async function verify(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const body = await apiJson<{ status: string; confirmations: number; ingested_events: number }>("/api/v1/contracts/transactions/verify", {
        method: "POST",
        body: JSON.stringify({ tx_hash: txHash.trim() }),
      });
      setDetail(`Tx ${body.status} · ${body.confirmations} confirmations · indexed ${body.ingested_events} event(s).`);
      setTxHash("");
      await load();
      await refreshBalance();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification failed");
    }
  }

  const configured = Boolean(vault?.configured);
  const explorer = vault?.explorer_url || "";

  return (
    <div className="max-w-5xl">
      <PageTitle
        title="Contracts"
        detail="Live MinimumDepositVault. Deposits and withdrawals are on-chain stablecoin transfers. The desk shows verified blockchain reads and indexed events only."
      />
      {error ? <p className="text-loss mb-3">{error}</p> : null}
      {detail ? <p className="text-sm text-profit mb-3">{detail}</p> : null}

      <section className="border border-line bg-panel rounded-lg px-4 py-4 mb-6">
        <h2 className="text-lg font-semibold mb-2">Vault status</h2>
        {!configured ? (
          <p className="text-sm text-muted">
            {vault?.detail || "On-chain vault is not configured. Set BLOCKCHAIN_VAULT_ENABLED and deployment env vars. Legacy ledger funding stays available only when the vault is off."}
          </p>
        ) : (
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 text-sm">
            <Stat label="Network" value={`${vault?.network || "—"} (${vault?.chain_id || "—"})`} />
            <Stat label="Status" value={vault?.paused ? "Paused" : "Active"} />
            <Stat label="Contract balance" value={`${vault?.contract_token_balance || "0"} ${vault?.token_symbol || ""}`} />
            <Stat label="Active depositors" value={String(vault?.active_depositors ?? 0)} />
            <Stat label="Total deposited" value={`${vault?.total_deposits || "0"} ${vault?.token_symbol || ""}`} />
            <Stat label="Total withdrawn" value={`${vault?.total_withdrawals || "0"} ${vault?.token_symbol || ""}`} />
            <Stat label="Verified txs" value={String(vault?.verified_transactions ?? 0)} />
            <Stat label="Pending / failed" value={`${vault?.pending_transactions ?? 0} / ${vault?.failed_transactions ?? 0}`} />
            <div className="sm:col-span-2 lg:col-span-4 text-xs text-muted break-all">
              Contract: {vault?.contract_address}
              {explorer ? (
                <>
                  {" "}
                  · <Link className="text-accent" href={`${explorer}/address/${vault?.contract_address}`} target="_blank">Explorer</Link>
                </>
              ) : null}
              <br />
              Token: {vault?.token_address} · Min deposit {vault?.minimum_deposit} {vault?.token_symbol} · Block {vault?.block_number}
            </div>
          </div>
        )}
      </section>

      {configured ? (
        <>
          <section className="border border-line bg-panel rounded-lg px-4 py-4 mb-6">
            <h2 className="text-lg font-semibold mb-2">Prepare on-chain deposit / withdraw</h2>
            <p className="text-sm text-muted mb-3">Minimum {vault?.minimum_deposit || desk?.min_deposit || "2000"} {vault?.token_symbol || "USDT"}. Approve then deposit using your wallet.</p>
            <div className="grid md:grid-cols-3 gap-3 mb-3">
              <input value={wallet} onChange={(e) => setWallet(e.target.value)} placeholder="Wallet 0x…" required />
              <input value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="Amount" required />
              <div className="flex gap-2">
                <button className="primary" type="button" onClick={() => prep("deposit")}>Prepare deposit</button>
                <button className="ghost" type="button" onClick={() => prep("withdraw")}>Prepare withdraw</button>
                <button className="ghost" type="button" onClick={refreshBalance}>Read balance</button>
              </div>
            </div>
            {userBalance ? <p className="text-sm mb-2">On-chain balance: <span className="num">{userBalance}</span></p> : null}
            {prepare ? (
              <pre className="text-xs overflow-auto bg-black/20 p-3 rounded max-h-64">{JSON.stringify(prepare, null, 2)}</pre>
            ) : null}
            <ExtraWallets onConnected={(row) => setWallet(row.address)} />
          </section>

          <form className="grid md:grid-cols-[1fr_auto] gap-3 mb-6" onSubmit={verify}>
            <input value={txHash} onChange={(e) => setTxHash(e.target.value)} placeholder="Transaction hash 0x… to verify" required />
            <button className="primary" type="submit">Verify transaction</button>
          </form>

          <table className="w-full text-sm bg-panel border border-line mb-8">
            <thead className="text-left text-muted">
              <tr>
                <th className="px-3 py-2">Event</th>
                <th>Wallet</th>
                <th>Amount</th>
                <th>Status</th>
                <th>Tx</th>
              </tr>
            </thead>
            <tbody>
              {txs.map((row) => (
                <tr key={row.id} className="border-t border-line">
                  <td className="px-3 py-2">{row.event_type}</td>
                  <td className="num break-all">{row.wallet_address}</td>
                  <td className="num">{row.amount}</td>
                  <td>{row.status} · {row.confirmations} conf · block {row.block_number}</td>
                  <td className="break-all">
                    {row.explorer_url ? <Link className="text-accent" href={row.explorer_url} target="_blank">{row.tx_hash.slice(0, 12)}…</Link> : row.tx_hash.slice(0, 12)}
                  </td>
                </tr>
              ))}
              {txs.length === 0 ? <tr><td className="px-3 py-3 text-muted" colSpan={5}>No indexed vault events yet.</td></tr> : null}
            </tbody>
          </table>
        </>
      ) : (
        <section className="border border-line bg-panel rounded-lg px-4 py-4 mb-6">
          <h2 className="text-lg font-semibold mb-2">Legacy ledger (disabled once vault is enabled)</h2>
          <p className="text-sm text-muted mb-2">Default wallet USDT available: <span className="num">{desk?.wallet_usdt || "0"}</span></p>
          <p className="text-sm text-muted">When the vault is configured with BLOCKCHAIN_REPLACE_LEGACY=true, ledger fund/cancel/withdraw endpoints refuse new activity.</p>
          <table className="w-full text-sm mt-4">
            <thead className="text-left text-muted"><tr><th>Account</th><th>Principal</th><th>Status</th></tr></thead>
            <tbody>
              {(desk?.positions || []).map((row) => (
                <tr key={row.id} className="border-t border-line"><td>{row.account}</td><td className="num">{row.principal}</td><td>{row.status}</td></tr>
              ))}
              {!desk?.positions?.length ? <tr><td className="py-3 text-muted" colSpan={3}>No legacy positions.</td></tr> : null}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-xs text-muted">{label}</p>
      <p className="font-medium num mt-1">{value}</p>
    </div>
  );
}
