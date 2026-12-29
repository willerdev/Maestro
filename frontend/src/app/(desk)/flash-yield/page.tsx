/* fy-deploy-marker: monday-hold-lock */
"use client";

import Link from "next/link";
import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { PageTitle } from "@/components/Shell";
import { apiJson, isSystemAdmin, type User } from "@/lib/api";

type Position = {
  id: string;
  principal: string;
  status: string;
  started_at: string;
  ends_at: string;
  current_value: string;
  profit: string;
  early_exit_payout: string;
  progress: string;
  remaining_seconds: number;
  stopping_remaining_seconds?: number;
  stopping_until?: string;
  analysis_remaining_seconds?: number;
  analysis_until?: string;
  elapsed_seconds: number;
  term: string;
  phase: string;
  payout_amount: string;
  note: string;
  mine?: boolean;
  can_stop?: boolean;
  hold_locked?: boolean;
};

type Tx = {
  id: string;
  position_id: string;
  kind: string;
  amount: string;
  balance_after: string;
  label: string;
  tx_hash: string;
  created_at: string;
};

type Desk = {
  product: string;
  tagline: string;
  visible?: boolean;
  can_trade?: boolean;
  view_wallet_min?: string;
  duration_hours: number;
  target_multiplier: string;
  min_deposit: string;
  wallet_usdt: string;
  early_exit_rule: string;
  access?: { reason?: string; view_grant?: boolean; wallet_unlock?: boolean; can_share?: boolean };
  positions: Position[];
  active: Position | null;
  transactions: Tx[];
};

type Viewer = {
  id: string;
  email: string;
  full_name: string;
  flash_yield_view: boolean;
  flash_yield_trade?: boolean;
};

function formatClock(total: number) {
  const s = Math.max(0, Math.floor(total));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  return `${h}h ${String(m).padStart(2, "0")}m ${String(sec).padStart(2, "0")}s`;
}

function shortHash(value: string) {
  if (!value) return "—";
  return `${value.slice(0, 10)}…${value.slice(-6)}`;
}

function txSign(kind: string) {
  if (kind === "slip" || kind === "withdraw") return "−";
  return "+";
}

function txKindLabel(kind: string) {
  if (kind === "deposit") return "Deposit";
  if (kind === "withdraw") return "Withdraw";
  if (kind === "profit") return "Profit";
  if (kind === "slip") return "Slip";
  if (kind === "transfer") return "Deposit";
  if (kind === "exit" || kind === "complete") return "Withdraw";
  return kind || "Tx";
}

export default function FlashYieldPage() {
  const [desk, setDesk] = useState<Desk | null>(null);
  const [amount, setAmount] = useState("100");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [nowTick, setNowTick] = useState(0);
  const [accepted, setAccepted] = useState(false);
  const [flashId, setFlashId] = useState("");
  const [me, setMe] = useState<User | null>(null);
  const [viewers, setViewers] = useState<Viewer[]>([]);
  const [viewerQuery, setViewerQuery] = useState("");
  const [shareBusy, setShareBusy] = useState("");
  const seenTx = useRef<Set<string>>(new Set());

  const canShare = Boolean(desk?.access?.can_share || isSystemAdmin(me?.roles));

  async function loadViewers() {
    if (!canShare && !isSystemAdmin(me?.roles)) return;
    try {
      const body = await apiJson<{ viewers: Viewer[] }>("/api/v1/flash-yield/viewers");
      setViewers(body.viewers || []);
    } catch {
      /* non-admin or older API */
    }
  }

  async function load() {
    try {
      const body = await apiJson<Desk>("/api/v1/flash-yield");
      setDesk(body);
      setMessage("");
      const newest = body.transactions?.[0]?.id || "";
      if (newest && seenTx.current.size && !seenTx.current.has(newest)) {
        setFlashId(newest);
        window.setTimeout(() => setFlashId((current) => (current === newest ? "" : current)), 1600);
      }
      for (const row of body.transactions || []) seenTx.current.add(row.id);
      return;
    } catch (err) {
      // Keep the last good path/wallet on transient API errors; never reset to 0 / 7h.
      try {
        const assets = await apiJson<{ balances?: { currency: string; available: string }[] }>("/api/v1/assets");
        const usdt = (assets.balances || [])
          .filter((row) => row.currency === "usdttrc20" || row.currency === "usdt")
          .reduce((sum, row) => sum + Number(row.available || 0), 0);
        setDesk((current) => {
          if (current?.active || Number(current?.wallet_usdt || 0) > 0) {
            return {
              product: current?.product || "Flash Yield",
              tagline: current?.tagline || "",
              visible: current?.visible,
              can_trade: current?.can_trade,
              view_wallet_min: current?.view_wallet_min,
              duration_hours: current?.duration_hours || 28,
              target_multiplier: current?.target_multiplier || "2.00",
              min_deposit: current?.min_deposit || "100",
              wallet_usdt: usdt > 0 ? usdt.toFixed(2) : current?.wallet_usdt || "0.00",
              early_exit_rule: current?.early_exit_rule || "",
              access: current?.access,
              positions: current?.positions || [],
              active: current?.active || null,
              transactions: current?.transactions || [],
            };
          }
          return {
            product: "Flash Yield",
            tagline: current?.tagline || "",
            duration_hours: current?.duration_hours || 28,
            target_multiplier: current?.target_multiplier || "2.00",
            min_deposit: current?.min_deposit || "100",
            wallet_usdt: usdt.toFixed(2),
            early_exit_rule: current?.early_exit_rule || "",
            positions: current?.positions || [],
            active: current?.active || null,
            transactions: current?.transactions || [],
          };
        });
      } catch {
        /* keep whatever desk state we already have */
      }
      throw err;
    }
  }

  useEffect(() => {
    setAccepted(sessionStorage.getItem("maestro-account-terms") === "flash_yield");
    apiJson<User>("/api/v1/auth/me").then(setMe).catch(() => undefined);
    load().catch((err: Error) => setMessage(err.message));
  }, []);

  useEffect(() => {
    if (canShare || isSystemAdmin(me?.roles)) {
      loadViewers().catch(() => undefined);
    }
  }, [canShare, me?.roles]);

  useEffect(() => {
    const id = window.setInterval(() => {
      setNowTick((n) => n + 1);
      load().catch(() => undefined);
    }, 4000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    const id = window.setInterval(() => setNowTick((n) => n + 1), 1000);
    return () => window.clearInterval(id);
  }, []);

  const active = desk?.active;
  const stopping = active?.status === "stopping";
  const canTrade = Boolean(desk?.can_trade);
  const holdLocked = Boolean(active?.hold_locked || active?.phase === "hold" || active?.phase === "weekend");
  const canStop = Boolean(active?.can_stop && canTrade && !holdLocked);
  const locked = desk != null && desk.visible === false;
  const minDeposit = Number(desk?.min_deposit || 100);
  const wallet = Number(desk?.wallet_usdt || 0);
  const viewMin = Number(desk?.view_wallet_min || 700);
  const progressPct = useMemo(() => {
    void nowTick;
    if (!active) return 0;
    return Math.min(100, Math.max(0, Number(active.progress) * 100));
  }, [active, nowTick]);
  const stopCountdown = useMemo(() => {
    void nowTick;
    if (!active || active.status !== "stopping") return 0;
    if (active.stopping_until) {
      const left = Math.floor((new Date(active.stopping_until).getTime() - Date.now()) / 1000);
      return Math.max(0, left);
    }
    return Math.max(0, Number(active.stopping_remaining_seconds || 0));
  }, [active, nowTick]);

  async function transferFromWallet(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      const body = await apiJson<{ transactions?: Tx[] }>("/api/v1/flash-yield/open", {
        method: "POST",
        body: JSON.stringify({ amount }),
      });
      setAmount("100");
      const newest = body.transactions?.[0];
      if (newest?.id) {
        seenTx.current.add(newest.id);
        setFlashId(newest.id);
        window.setTimeout(() => setFlashId((current) => (current === newest.id ? "" : current)), 1800);
      }
      setMessage("Deposit recorded. Path is live. Admin WhatsApp notice was queued.");
      await load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not transfer from wallet");
    } finally {
      setBusy(false);
    }
  }

  async function requestStop(id: string) {
    setBusy(true);
    try {
      await apiJson<{ position?: Position }>(`/api/v1/flash-yield/${id}/exit`, { method: "POST" });
      setMessage("Stop requested. Unwinding — countdown is live. Admin was notified on WhatsApp.");
      await load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Stop failed");
    } finally {
      setBusy(false);
    }
  }

  async function toggleShare(row: Viewer, enabled: boolean, fullAccess = false) {
    setShareBusy(row.id);
    setMessage("");
    try {
      const updated = await apiJson<Viewer>(`/api/v1/flash-yield/viewers/${row.id}`, {
        method: "POST",
        body: JSON.stringify({ enabled, full_access: fullAccess }),
      });
      setViewers((list) => list.map((item) => (item.id === updated.id ? { ...item, ...updated } : item)));
      if (!enabled) {
        setMessage(`${updated.email} no longer has Flash Yield share access.`);
      } else if (fullAccess || updated.flash_yield_trade) {
        setMessage(`${updated.email} has full Flash Yield access (follow + stop on shared paths).`);
      } else {
        setMessage(`${updated.email} can follow this Flash Yield progress (view only).`);
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not update share access");
    } finally {
      setShareBusy("");
    }
  }

  const txs = desk?.transactions || [];
  const analyzing = !stopping && active?.phase === "analysis";
  const weekendHold = !stopping && active?.phase === "weekend";
  const manualHold = !stopping && active?.phase === "hold";
  const paused = analyzing || weekendHold || manualHold;
  const phase = stopping
    ? "fall"
    : weekendHold
      ? "weekend"
      : manualHold
        ? "hold"
        : analyzing
          ? "analysis"
          : active?.phase === "fall"
            ? "fall"
            : "rise";
  const analysisCountdown = useMemo(() => {
    if (!paused || !active) return 0;
    if (active.analysis_until) {
      return Math.max(0, Math.floor((new Date(active.analysis_until).getTime() - Date.now()) / 1000));
    }
    return Math.max(0, Number(active.analysis_remaining_seconds || 0));
  }, [paused, active, nowTick]);
  const filteredViewers = useMemo(() => {
    const q = viewerQuery.trim().toLowerCase();
    if (!q) return viewers;
    return viewers.filter(
      (row) => row.email.toLowerCase().includes(q) || (row.full_name || "").toLowerCase().includes(q),
    );
  }, [viewers, viewerQuery]);
  const sharedCount = viewers.filter((row) => row.flash_yield_view).length;

  return (
    <div className="flash-yield">
      <PageTitle
        title="Flash Yield"
        detail={`Transfer USDT from your wallet into a ${desk?.duration_hours || 28}-hour double path. Live transactions update as value moves.`}
      />
      {accepted ? <p className="text-sm text-profit mb-3">Terms accepted. Flash Yield is on the running account list.</p> : null}
      {desk?.access?.view_grant && !canTrade ? (
        <p className="text-sm text-muted mb-3">View access: follow live progress here. Stop and deposits stay with the path owner.</p>
      ) : null}

      {locked ? (
        <section className="fy-shell">
          <div className="fy-card fy-funding">
            <p className="fy-kicker">Locked</p>
            <h2>Flash Yield is not on this account yet</h2>
            <p className="fy-hint mt-3">
              {desk?.access?.reason || `Unlock with at least ${viewMin} USDT in the wallet, or ask an admin to grant Flash Yield view.`}
            </p>
            <p className="text-sm mt-3">
              Wallet now: <strong className="num">{desk?.wallet_usdt || "0.00"} USDT</strong>
            </p>
            <Link className="primary inline-flex mt-4" href="/wallet">Open wallet</Link>
          </div>
        </section>
      ) : (
      <>
      <section className={`fy-shell ${phase === "fall" ? "is-fall" : phase === "analysis" || phase === "weekend" || phase === "hold" ? "is-analysis" : "is-rise"}`}>
        <div className="fy-grid">
          <div className="fy-card fy-funding">
            <p className="fy-kicker">Funding</p>
            <h2>{canTrade ? "Transfer from wallet" : "Live path"}</h2>
            <div className="fy-balance">
              <span>Available</span>
              <strong className="num">{desk?.wallet_usdt || "0.00"} USDT</strong>
            </div>
            <p className="fy-hint">
              Minimum {desk?.min_deposit || "100"} USDT · Target {desk?.target_multiplier || "2.00"}× in {desk?.duration_hours || 28} hours
            </p>

            {!active && canTrade ? (
              <form className="fy-form" onSubmit={transferFromWallet}>
                <label className="fy-field">
                  <span>Amount</span>
                  <input
                    value={amount}
                    onChange={(event) => setAmount(event.target.value)}
                    placeholder={`${minDeposit}`}
                    inputMode="decimal"
                    min={minDeposit}
                    step="0.01"
                    required
                  />
                </label>
                <div className="fy-quick">
                  {[100, 250, 500, 1000].map((n) => (
                    <button key={n} type="button" className="ghost" onClick={() => setAmount(String(n))} disabled={wallet < n}>
                      {n}
                    </button>
                  ))}
                </div>
                <button className="primary" type="submit" disabled={busy || wallet < minDeposit}>
                  {busy ? "Transferring…" : "Transfer from wallet"}
                </button>
                {wallet < minDeposit ? (
                  <p className="text-sm text-loss">
                    Wallet needs at least {minDeposit} USDT. <Link className="text-accent" href="/wallet">Open wallet</Link>
                  </p>
                ) : null}
              </form>
            ) : !active ? (
              <p className="text-sm text-muted mt-3">No live path yet. When a path is running in the desk, progress appears here.</p>
            ) : stopping ? (
              <div className="fy-active-actions">
                <p className="text-sm text-muted">Stopping — path is unwinding. Funds return when the countdown hits zero.</p>
                <p className="fy-stop-label">Stopping</p>
                <p className="fy-stop-clock num" aria-live="polite">{formatClock(stopCountdown)}</p>
                <p className="text-sm text-muted">Est. payout ≈ {active.early_exit_payout} USDT (principal + half profit)</p>
              </div>
            ) : canStop ? (
              <div className="fy-active-actions">
                <p className="text-sm text-muted">One open path at a time. Stop returns principal plus half of accrued profit after a short unwind.</p>
                <button className="ghost" type="button" disabled={busy} onClick={() => requestStop(active.id)}>
                  Stop · ≈ {active.early_exit_payout} USDT
                </button>
              </div>
            ) : holdLocked ? (
              <div className="fy-active-actions">
                <p className="text-sm text-muted">Bank holiday hold. Stop and withdraw stay locked until the path resumes.</p>
              </div>
            ) : (
              <div className="fy-active-actions">
                <p className="text-sm text-muted">Following live progress. Stop is only available to the path owner.</p>
              </div>
            )}
          </div>

          <div className={`fy-card fy-live ${stopping ? "is-stopping" : paused ? "is-analysis" : ""}`} aria-live="polite">
            <div className="fy-live-top">
              <p className="fy-kicker">Live path</p>
              <span className={`fy-badge ${stopping ? "stopping" : phase}`}>
                {active
                  ? stopping
                    ? "Stopping"
                    : weekendHold
                      ? "Weekend hold"
                      : manualHold
                        ? "Bank holiday hold"
                        : analyzing
                          ? "Analyzing"
                          : phase === "fall"
                            ? "Softening"
                            : "Advancing"
                  : "Idle"}
              </span>
            </div>
            <p className="fy-value num">
              {active ? active.current_value : "0.00"}
              <span>USDT</span>
            </p>
            <p className="fy-term">{active?.term || "Waiting for a wallet transfer"}</p>
            {paused ? (
              <p className="fy-analysis-clock num" aria-live="polite">
                {weekendHold ? "Resumes" : manualHold ? "Hold" : "Pause"} {formatClock(analysisCountdown)}
              </p>
            ) : null}
            <div className="fy-meter" role="progressbar" aria-valuenow={progressPct} aria-valuemin={0} aria-valuemax={100}>
              <div className="fy-meter-fill" style={{ width: `${progressPct}%` }} />
            </div>
            <div className="fy-stats">
              {active ? (
                <>
                  <div>
                    <span>Principal</span>
                    <strong className="num">{active.principal}</strong>
                  </div>
                  <div>
                    <span>Profit</span>
                    <strong className="num">{active.profit}</strong>
                  </div>
                  <div>
                    <span>{stopping ? "Stop in" : paused ? (weekendHold ? "Hold left" : manualHold ? "Bank holiday hold" : "Analysis") : "Time left"}</span>
                    <strong className="num">
                      {stopping
                        ? formatClock(stopCountdown)
                        : paused
                          ? formatClock(analysisCountdown)
                          : formatClock(active.remaining_seconds)}
                    </strong>
                  </div>
                </>
              ) : (
                <div className="fy-stats-empty">Transfer from wallet to open the path.</div>
              )}
            </div>
            <div className={`fy-wave ${phase}`} aria-hidden="true" />
          </div>
        </div>
      </section>

      {canShare ? (
        <section className="fy-share">
          <div className="fy-share-head">
            <div>
              <h3>Share progress</h3>
              <p className="fy-hint">Share view-only follow access, or full access so they can also stop the live path.</p>
            </div>
            <span className="fy-share-count num">{sharedCount} sharing</span>
          </div>
          <label className="fy-field fy-share-search">
            <span>Find user</span>
            <input
              value={viewerQuery}
              onChange={(event) => setViewerQuery(event.target.value)}
              placeholder="Email or name"
              autoComplete="off"
            />
          </label>
          <div className="fy-share-list">
            {filteredViewers.map((row) => (
              <article key={row.id} className="fy-share-row">
                <div>
                  <strong>{row.full_name || row.email}</strong>
                  <span className="text-sm text-muted">{row.email}</span>
                  <span className="text-sm text-muted">
                    {row.flash_yield_trade ? "Full access" : row.flash_yield_view ? "View only" : "Not shared"}
                  </span>
                </div>
                <div className="fy-share-actions">
                  {!row.flash_yield_view && !row.flash_yield_trade ? (
                    <>
                      <button type="button" className="ghost" disabled={shareBusy === row.id} onClick={() => toggleShare(row, true, false)}>
                        {shareBusy === row.id ? "Saving…" : "View only"}
                      </button>
                      <button type="button" className="primary" disabled={shareBusy === row.id} onClick={() => toggleShare(row, true, true)}>
                        Full access
                      </button>
                    </>
                  ) : (
                    <>
                      {!row.flash_yield_trade ? (
                        <button type="button" className="primary" disabled={shareBusy === row.id} onClick={() => toggleShare(row, true, true)}>
                          Upgrade to full
                        </button>
                      ) : null}
                      <button type="button" className="ghost" disabled={shareBusy === row.id} onClick={() => toggleShare(row, false, false)}>
                        Stop sharing
                      </button>
                    </>
                  )}
                </div>
              </article>
            ))}
            {!filteredViewers.length ? (
              <p className="text-sm text-muted">
                {viewerQuery.trim() ? "No matching users." : "No other active users in this organization yet."}
              </p>
            ) : null}
          </div>
        </section>
      ) : null}

      <section className="fy-feed">
        <div className="fy-feed-head">
          <h3>Live transactions</h3>
          <span className="fy-live-dot">Updating</span>
        </div>
        <div className="fy-tape">
          {txs.map((row) => {
            const kind = txKindLabel(row.kind);
            const key = kind.toLowerCase();
            return (
              <article key={row.id} className={`fy-tx ${key} ${flashId === row.id ? "is-new" : ""}`}>
                <div className={`fy-tx-mark ${key === "slip" || key === "withdraw" ? "out" : "in"}`} aria-hidden="true">
                  {key === "slip" || key === "withdraw" ? "↑" : "↓"}
                </div>
                <div className="fy-tx-body">
                  <div className="fy-tx-main">
                    <strong className="num">
                      {txSign(key)}
                      {row.amount} USDT
                    </strong>
                    <span className="fy-tx-kind">{kind}</span>
                  </div>
                  <p className="fy-tx-label">{row.label}</p>
                  <div className="fy-tx-meta num">
                    <span>Balance {row.balance_after}</span>
                    <span title={row.tx_hash}>{shortHash(row.tx_hash)}</span>
                    <span>{row.created_at ? new Date(row.created_at).toLocaleTimeString() : ""}</span>
                  </div>
                </div>
              </article>
            );
          })}
          {!txs.length ? <p className="text-sm text-muted fy-empty">No transactions yet. Deposit from wallet to open a path.</p> : null}
        </div>
      </section>

      <section className="fy-history">
        <h3>Positions</h3>
        {(desk?.positions || []).map((row) => (
          <article key={row.id} className="fy-row">
            <div>
              <strong className="num">{row.principal} USDT</strong>
              <span className="text-muted text-sm"> · {row.status}</span>
            </div>
            <div className="text-sm text-muted">
              {row.status === "open"
                ? `Now ${row.current_value} · ${row.term}`
                : `Payout ${row.payout_amount || row.current_value} · ${row.note || ""}`}
            </div>
          </article>
        ))}
        {!desk?.positions?.length ? <p className="text-sm text-muted">No Flash Yield positions yet.</p> : null}
      </section>
      </>
      )}

      {message ? <p className="text-sm mt-4">{message}</p> : null}

      <style jsx>{`
        .fy-shell {
          --fy-accent: color-mix(in srgb, var(--accent) 72%, #2f6b4f);
          --fy-soft: color-mix(in srgb, var(--accent) 10%, var(--panel));
          margin: 1rem 0 1.75rem;
          padding: 1rem;
          border: 1px solid var(--line);
          border-radius: 1rem;
          background:
            radial-gradient(ellipse at 12% 0%, color-mix(in srgb, var(--accent) 14%, transparent), transparent 46%),
            radial-gradient(ellipse at 88% 8%, color-mix(in srgb, var(--profit) 12%, transparent), transparent 42%),
            var(--panel);
        }
        .fy-shell.is-fall {
          background:
            radial-gradient(ellipse at 14% 0%, color-mix(in srgb, var(--warn) 16%, transparent), transparent 46%),
            radial-gradient(ellipse at 90% 10%, color-mix(in srgb, var(--loss) 10%, transparent), transparent 42%),
            var(--panel);
        }
        .fy-grid {
          display: grid;
          gap: 1rem;
        }
        @media (min-width: 960px) {
          .fy-grid {
            grid-template-columns: 0.95fr 1.15fr;
            align-items: stretch;
          }
        }
        .fy-card {
          position: relative;
          overflow: hidden;
          background: var(--panel-2);
          border: 1px solid var(--line);
          border-radius: 0.9rem;
          padding: 1.15rem 1.2rem 1.25rem;
          box-shadow: var(--shadow);
        }
        .fy-kicker {
          margin: 0 0 0.35rem;
          text-transform: uppercase;
          letter-spacing: 0.1em;
          font-size: 0.72rem;
          color: var(--muted);
          font-family: "IBM Plex Mono", ui-monospace, monospace;
        }
        .fy-funding h2 {
          margin: 0;
          font-size: clamp(1.35rem, 2.2vw, 1.75rem);
          letter-spacing: -0.02em;
        }
        .fy-balance {
          display: flex;
          justify-content: space-between;
          align-items: baseline;
          gap: 1rem;
          margin: 1rem 0 0.35rem;
          padding: 0.75rem 0.85rem;
          border-radius: 0.7rem;
          background: var(--fy-soft);
          border: 1px solid color-mix(in srgb, var(--accent) 18%, var(--line));
        }
        .fy-balance span {
          color: var(--muted);
          font-size: 0.85rem;
        }
        .fy-balance strong {
          font-size: 1.05rem;
        }
        .fy-hint {
          margin: 0.35rem 0 0;
          color: var(--muted);
          font-size: 0.88rem;
        }
        .fy-form {
          display: grid;
          gap: 0.75rem;
          margin-top: 1rem;
        }
        .fy-field {
          display: grid;
          gap: 0.35rem;
          font-size: 0.85rem;
          color: var(--muted);
        }
        .fy-field input {
          border: 1px solid var(--line);
          background: var(--panel);
          border-radius: 0.65rem;
          padding: 0.7rem 0.8rem;
          font-family: "IBM Plex Mono", ui-monospace, monospace;
        }
        .fy-quick {
          display: flex;
          flex-wrap: wrap;
          gap: 0.45rem;
        }
        .fy-quick .ghost {
          min-width: 3.4rem;
        }
        .fy-active-actions {
          display: grid;
          gap: 0.85rem;
          margin-top: 1rem;
        }
        .fy-live {
          min-height: 17rem;
          display: flex;
          flex-direction: column;
        }
        .fy-live-top {
          display: flex;
          justify-content: space-between;
          align-items: center;
          gap: 0.75rem;
        }
        .fy-badge {
          font-size: 0.72rem;
          letter-spacing: 0.06em;
          text-transform: uppercase;
          font-family: "IBM Plex Mono", ui-monospace, monospace;
          border-radius: 999px;
          padding: 0.28rem 0.55rem;
          border: 1px solid color-mix(in srgb, var(--profit) 35%, var(--line));
          color: var(--profit);
          background: var(--pass-bg);
        }
        .fy-badge.fall {
          border-color: color-mix(in srgb, var(--warn) 40%, var(--line));
          color: var(--warn);
          background: color-mix(in srgb, var(--warn) 12%, transparent);
        }
        .fy-badge.stopping {
          border-color: color-mix(in srgb, var(--accent) 45%, var(--line));
          color: var(--accent);
          background: color-mix(in srgb, var(--accent) 12%, transparent);
          animation: fy-pulse 1.4s ease-in-out infinite;
        }
        .fy-badge.analysis,
        .fy-badge.weekend,
        .fy-badge.hold {
          border-color: color-mix(in srgb, var(--muted) 55%, var(--line));
          color: var(--text);
          background: color-mix(in srgb, var(--muted) 14%, transparent);
          animation: fy-pulse 1.8s ease-in-out infinite;
        }
        .fy-analysis-clock {
          margin: 0.45rem 0 0;
          font-size: 0.95rem;
          letter-spacing: 0.04em;
          color: var(--muted);
          font-family: "IBM Plex Mono", ui-monospace, monospace;
        }
        .fy-live.is-analysis {
          border-color: color-mix(in srgb, var(--muted) 30%, var(--line));
        }
        .fy-shell.is-analysis .fy-meter-fill {
          background: linear-gradient(90deg, color-mix(in srgb, var(--muted) 55%, var(--accent)), var(--accent));
        }
        .fy-stop-label {
          margin: 0;
          text-transform: uppercase;
          letter-spacing: 0.12em;
          font-size: 0.78rem;
          color: var(--accent);
          font-family: "IBM Plex Mono", ui-monospace, monospace;
        }
        .fy-stop-clock {
          margin: 0;
          font-size: clamp(1.8rem, 3.5vw, 2.4rem);
          letter-spacing: -0.03em;
          font-family: "IBM Plex Mono", ui-monospace, monospace;
          animation: fy-pulse 1.6s ease-in-out infinite;
        }
        .fy-live.is-stopping {
          border-color: color-mix(in srgb, var(--accent) 28%, var(--line));
        }
        @keyframes fy-pulse {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.72; }
        }
        .fy-value {
          margin: 1.1rem 0 0.25rem;
          font-size: clamp(2rem, 4vw, 2.85rem);
          letter-spacing: -0.04em;
          line-height: 1;
        }
        .fy-value span {
          margin-left: 0.4rem;
          font-size: 0.9rem;
          color: var(--muted);
        }
        .fy-term {
          margin: 0.35rem 0 0;
          color: var(--muted);
          font-size: 0.92rem;
        }
        .fy-meter {
          margin-top: 1.25rem;
          height: 0.55rem;
          border-radius: 999px;
          background: color-mix(in srgb, var(--line) 80%, transparent);
          overflow: hidden;
        }
        .fy-meter-fill {
          height: 100%;
          border-radius: inherit;
          background: linear-gradient(90deg, color-mix(in srgb, var(--accent) 70%, var(--profit)), var(--profit));
          transition: width 0.85s ease;
        }
        .fy-shell.is-fall .fy-meter-fill {
          background: linear-gradient(90deg, color-mix(in srgb, var(--warn) 70%, var(--loss)), var(--warn));
        }
        .fy-stats {
          display: grid;
          grid-template-columns: repeat(3, minmax(0, 1fr));
          gap: 0.65rem;
          margin-top: 1rem;
        }
        .fy-stats div {
          border: 1px solid var(--line);
          border-radius: 0.65rem;
          padding: 0.55rem 0.65rem;
          background: var(--panel);
        }
        .fy-stats span {
          display: block;
          color: var(--muted);
          font-size: 0.72rem;
          margin-bottom: 0.2rem;
        }
        .fy-stats strong {
          font-size: 0.95rem;
        }
        .fy-stats-empty {
          grid-column: 1 / -1;
          color: var(--muted);
          font-size: 0.9rem;
          padding: 0.4rem 0;
        }
        .fy-wave {
          position: absolute;
          right: -12%;
          bottom: -28%;
          width: 58%;
          height: 58%;
          border-radius: 50%;
          background: radial-gradient(circle, color-mix(in srgb, var(--profit) 18%, transparent), transparent 70%);
          animation: fy-drift 7s ease-in-out infinite;
          pointer-events: none;
        }
        .fy-wave.fall {
          background: radial-gradient(circle, color-mix(in srgb, var(--warn) 18%, transparent), transparent 70%);
          animation-duration: 9s;
          animation-direction: reverse;
        }
        .fy-share {
          margin: 0 0 1.75rem;
          padding: 1.1rem 1.2rem 1.2rem;
          border: 1px solid var(--line);
          border-radius: 0.9rem;
          background: var(--panel);
        }
        .fy-share-head {
          display: flex;
          justify-content: space-between;
          gap: 1rem;
          align-items: flex-start;
          margin-bottom: 0.85rem;
        }
        .fy-share-head h3 {
          margin: 0 0 0.2rem;
        }
        .fy-share-count {
          white-space: nowrap;
          font-size: 0.85rem;
          color: var(--muted);
          padding: 0.3rem 0.55rem;
          border: 1px solid var(--line);
          border-radius: 999px;
        }
        .fy-share-search {
          margin-bottom: 0.75rem;
        }
        .fy-share-list {
          display: grid;
          gap: 0.55rem;
          max-height: 18rem;
          overflow: auto;
        }
        .fy-share-row {
          display: flex;
          justify-content: space-between;
          gap: 0.85rem;
          align-items: center;
          padding: 0.7rem 0.8rem;
          border: 1px solid var(--line);
          border-radius: 0.7rem;
          background: var(--panel-2);
        }
        .fy-share-row strong {
          display: block;
        }
        .fy-share-actions {
          display: flex;
          flex-wrap: wrap;
          gap: 0.45rem;
          justify-content: flex-end;
        }
        .fy-feed {
          margin-bottom: 1.75rem;
        }
        .fy-feed-head {
          display: flex;
          align-items: baseline;
          justify-content: space-between;
          gap: 1rem;
          margin-bottom: 0.7rem;
        }
        .fy-feed-head h3,
        .fy-history h3 {
          margin: 0;
          font-size: 1.05rem;
        }
        .fy-live-dot {
          font-family: "IBM Plex Mono", ui-monospace, monospace;
          font-size: 0.72rem;
          letter-spacing: 0.08em;
          text-transform: uppercase;
          color: var(--profit);
        }
        .fy-live-dot::before {
          content: "";
          display: inline-block;
          width: 0.42rem;
          height: 0.42rem;
          border-radius: 50%;
          background: var(--profit);
          margin-right: 0.4rem;
          animation: fy-pulse 1.7s ease-out infinite;
        }
        .fy-tape {
          display: grid;
          gap: 0.55rem;
          max-height: 22rem;
          overflow: auto;
        }
        .fy-tx {
          display: grid;
          grid-template-columns: auto minmax(0, 1fr);
          gap: 0.75rem;
          align-items: start;
          border: 1px solid var(--line);
          background: var(--panel-2);
          border-radius: 0.8rem;
          padding: 0.75rem 0.85rem;
          transition: transform 0.3s ease, border-color 0.3s ease, background 0.3s ease;
        }
        .fy-tx.is-new {
          transform: translateY(-2px);
          border-color: color-mix(in srgb, var(--profit) 45%, var(--line));
          background: color-mix(in srgb, var(--profit) 8%, var(--panel-2));
        }
        .fy-tx.deposit {
          border-color: color-mix(in srgb, var(--profit) 35%, var(--line));
        }
        .fy-tx.withdraw,
        .fy-tx.slip {
          border-color: color-mix(in srgb, var(--warn) 35%, var(--line));
        }
        .fy-tx-mark {
          width: 2.1rem;
          height: 2.1rem;
          border-radius: 0.65rem;
          display: grid;
          place-items: center;
          font-weight: 700;
        }
        .fy-tx-mark.in {
          color: var(--profit);
          background: var(--pass-bg);
        }
        .fy-tx-mark.out {
          color: var(--loss);
          background: var(--fail-bg);
        }
        .fy-tx-main {
          display: flex;
          justify-content: space-between;
          gap: 0.75rem;
          align-items: center;
        }
        .fy-tx-kind {
          font-family: "IBM Plex Mono", ui-monospace, monospace;
          font-size: 0.72rem;
          text-transform: uppercase;
          letter-spacing: 0.06em;
          color: var(--muted);
        }
        .fy-tx-label {
          margin: 0.2rem 0 0.3rem;
          font-size: 0.9rem;
        }
        .fy-tx-meta {
          display: flex;
          flex-wrap: wrap;
          gap: 0.55rem 0.95rem;
          font-size: 0.75rem;
          color: var(--muted);
        }
        .fy-empty {
          padding: 0.75rem 0;
        }
        .fy-history {
          max-width: 46rem;
        }
        .fy-row {
          border-bottom: 1px solid var(--line);
          padding: 0.75rem 0;
        }
        @keyframes fy-drift {
          0%, 100% { transform: translate3d(0, 0, 0) scale(1); opacity: 0.85; }
          50% { transform: translate3d(-4%, -3%, 0) scale(1.06); opacity: 1; }
        }
        @keyframes fy-pulse {
          0% { box-shadow: 0 0 0 0 color-mix(in srgb, var(--profit) 45%, transparent); }
          70% { box-shadow: 0 0 0 0.4rem transparent; }
          100% { box-shadow: 0 0 0 0 transparent; }
        }
        @media (max-width: 640px) {
          .fy-stats {
            grid-template-columns: 1fr;
          }
        }
      `}</style>
    </div>
  );
}
