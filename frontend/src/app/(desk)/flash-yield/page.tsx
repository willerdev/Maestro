"use client";

import Link from "next/link";
import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { PageTitle } from "@/components/Shell";
import { apiJson } from "@/lib/api";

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
  elapsed_seconds: number;
  term: string;
  phase: string;
  payout_amount: string;
  note: string;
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
  duration_hours: number;
  target_multiplier: string;
  min_deposit: string;
  wallet_usdt: string;
  early_exit_rule: string;
  positions: Position[];
  active: Position | null;
  transactions: Tx[];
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
  if (kind === "deposit") return "deposit";
  if (kind === "withdraw") return "withdraw";
  if (kind === "profit") return "profit";
  if (kind === "slip") return "slip";
  if (kind === "transfer") return "deposit";
  if (kind === "exit" || kind === "complete") return "withdraw";
  return kind || "tx";
}

function MatrixRain({ phase }: { phase: string }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let frame = 0;
    let raf = 0;
    const glyphs = "01アカサタナハマヤラワ$#*%<>/\\|";
    const falling = phase === "fall";
    const color = falling ? "120,210,150" : "80,255,140";

    const resize = () => {
      const parent = canvas.parentElement;
      const w = parent?.clientWidth || 640;
      const h = parent?.clientHeight || 360;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
      canvas.style.width = `${w}px`;
      canvas.style.height = `${h}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    resize();
    const onResize = () => resize();
    window.addEventListener("resize", onResize);

    const fontSize = 14;
    let columns = Math.max(8, Math.floor((canvas.parentElement?.clientWidth || 640) / fontSize));
    let drops = Array.from({ length: columns }, () => Math.random() * -40);

    const draw = () => {
      const w = canvas.parentElement?.clientWidth || 640;
      const h = canvas.parentElement?.clientHeight || 360;
      columns = Math.max(8, Math.floor(w / fontSize));
      if (drops.length !== columns) {
        drops = Array.from({ length: columns }, (_, i) => drops[i] ?? Math.random() * -40);
      }
      ctx.fillStyle = "rgba(4, 12, 8, 0.18)";
      ctx.fillRect(0, 0, w, h);
      ctx.font = `${fontSize}px "IBM Plex Mono", ui-monospace, monospace`;
      for (let i = 0; i < drops.length; i += 1) {
        const ch = glyphs[Math.floor(Math.random() * glyphs.length)];
        const x = i * fontSize;
        const y = drops[i] * fontSize;
        const alpha = 0.25 + Math.random() * 0.75;
        ctx.fillStyle = `rgba(${color},${alpha})`;
        ctx.fillText(ch, x, y);
        if (y > h && Math.random() > 0.975) drops[i] = 0;
        drops[i] += falling ? 0.65 : 1.05;
      }
      frame += 1;
      raf = window.requestAnimationFrame(draw);
    };

    raf = window.requestAnimationFrame(draw);
    return () => {
      window.cancelAnimationFrame(raf);
      window.removeEventListener("resize", onResize);
      void frame;
    };
  }, [phase]);

  return <canvas ref={canvasRef} className="fy-matrix" aria-hidden="true" />;
}

export default function FlashYieldPage() {
  const [desk, setDesk] = useState<Desk | null>(null);
  const [amount, setAmount] = useState("100");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [nowTick, setNowTick] = useState(0);
  const [accepted, setAccepted] = useState(false);
  const [flashId, setFlashId] = useState("");
  const seenTx = useRef<Set<string>>(new Set());

  async function load() {
    const body = await apiJson<Desk>("/api/v1/flash-yield");
    setDesk(body);
    const newest = body.transactions?.[0]?.id || "";
    if (newest && seenTx.current.size && !seenTx.current.has(newest)) {
      setFlashId(newest);
      window.setTimeout(() => setFlashId((current) => (current === newest ? "" : current)), 1600);
    }
    for (const row of body.transactions || []) seenTx.current.add(row.id);
  }

  useEffect(() => {
    setAccepted(sessionStorage.getItem("maestro-account-terms") === "flash_yield");
    load().catch((err: Error) => setMessage(err.message));
  }, []);

  useEffect(() => {
    const id = window.setInterval(() => {
      setNowTick((n) => n + 1);
      load().catch(() => undefined);
    }, 2500);
    return () => window.clearInterval(id);
  }, []);

  const active = desk?.active;
  const minDeposit = Number(desk?.min_deposit || 100);
  const wallet = Number(desk?.wallet_usdt || 0);
  const progressPct = useMemo(() => {
    void nowTick;
    if (!active) return 0;
    return Math.min(100, Math.max(0, Number(active.progress) * 100));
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
      setMessage("Deposit recorded. Path is live.");
      await load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not transfer from wallet");
    } finally {
      setBusy(false);
    }
  }

  async function exitEarly(id: string) {
    setBusy(true);
    try {
      const body = await apiJson<{ transactions?: Tx[] }>(`/api/v1/flash-yield/${id}/exit`, { method: "POST" });
      const newest = body.transactions?.[0];
      if (newest?.id) {
        seenTx.current.add(newest.id);
        setFlashId(newest.id);
        window.setTimeout(() => setFlashId((current) => (current === newest.id ? "" : current)), 1800);
      }
      setMessage("Withdraw recorded: principal + half profit returned to wallet.");
      await load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Exit failed");
    } finally {
      setBusy(false);
    }
  }

  const txs = desk?.transactions || [];

  return (
    <div className="flash-yield">
      <PageTitle
        title="Flash Yield"
        detail="Transfer USDT from your wallet into a 7-hour double path. Watch live fills as the value rises and falls."
      />
      {accepted ? <p className="text-sm text-profit mb-3">Terms accepted. Flash Yield is on the running account list.</p> : null}

      <section className={`fy-board ${active?.phase === "fall" ? "is-fall" : "is-rise"}`}>
        <MatrixRain phase={active?.phase || "rise"} />
        <div className="fy-board-grid">
          <div className="fy-panel fy-transfer">
            <p className="fy-kicker">Wallet transfer</p>
            <h2>Top up Flash Yield</h2>
            <p className="fy-wallet num">
              Available <strong>{desk?.wallet_usdt || "0.00"}</strong> USDT
            </p>
            <p className="text-sm text-muted">
              Minimum transfer {desk?.min_deposit || "100"} USDT · Target {desk?.target_multiplier || "2.00"}× in {desk?.duration_hours || 7}h
            </p>
            {!active ? (
              <form className="fy-form" onSubmit={transferFromWallet}>
                <label className="fy-field">
                  <span>Amount from wallet</span>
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
            ) : (
              <div className="fy-live-copy">
                <p className="text-sm">One open path at a time. Live fills stream on the right as profit moves.</p>
                <button className="ghost" type="button" disabled={busy} onClick={() => exitEarly(active.id)}>
                  Exit early · ≈ {active.early_exit_payout} USDT
                </button>
              </div>
            )}
          </div>

          <div className="fy-panel fy-stage" aria-live="polite">
            <div className="fy-scan" />
            <div className="fy-readout">
              <div className="fy-value num">
                {active ? active.current_value : "0.00"} <span>USDT</span>
              </div>
              <div className="fy-term">{active?.term || "Waiting for wallet transfer"}</div>
              <div className="fy-phase">{active ? (active.phase === "fall" ? "Fall pulse" : "Rise pulse") : "Idle matrix"}</div>
            </div>
            <div className="fy-meter">
              <div className="fy-meter-fill" style={{ width: `${progressPct}%` }} />
            </div>
            {active ? (
              <div className="fy-meta num">
                <span>Principal {active.principal}</span>
                <span>Profit {active.profit}</span>
                <span>{formatClock(active.remaining_seconds)} left</span>
              </div>
            ) : (
              <div className="fy-meta">
                <span>Transfer from wallet to start the path</span>
              </div>
            )}
          </div>
        </div>
      </section>

      <section className="fy-feed">
        <div className="fy-feed-head">
          <h3>Live transactions</h3>
          <span className="fy-live-dot">Realtime</span>
        </div>
        <div className="fy-tape">
          {txs.map((row) => {
            const kind = txKindLabel(row.kind);
            return (
              <article key={row.id} className={`fy-tx ${kind} ${flashId === row.id ? "is-new" : ""}`}>
                <div className="fy-tx-main">
                  <strong className="num">
                    {txSign(kind)}
                    {row.amount} USDT
                  </strong>
                  <span className="fy-tx-kind">{kind}</span>
                </div>
                <p className="fy-tx-label">{row.label}</p>
                <div className="fy-tx-meta num">
                  <span>bal {row.balance_after}</span>
                  <span title={row.tx_hash}>{shortHash(row.tx_hash)}</span>
                  <span>{row.created_at ? new Date(row.created_at).toLocaleTimeString() : ""}</span>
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

      {message ? <p className="text-sm mt-4">{message}</p> : null}

      <style jsx>{`
        .fy-board {
          position: relative;
          overflow: hidden;
          border-radius: 1.25rem;
          margin: 1.25rem 0 1.75rem;
          background: #041008;
          color: #d7ffe6;
          box-shadow: inset 0 0 0 1px rgba(80, 255, 140, 0.12);
          min-height: 22rem;
        }
        .fy-matrix {
          position: absolute;
          inset: 0;
          width: 100%;
          height: 100%;
          opacity: 0.55;
          pointer-events: none;
        }
        .fy-board-grid {
          position: relative;
          z-index: 1;
          display: grid;
          gap: 1rem;
          padding: 1.15rem;
        }
        @media (min-width: 960px) {
          .fy-board-grid {
            grid-template-columns: 0.95fr 1.15fr;
            align-items: stretch;
            padding: 1.35rem;
          }
        }
        .fy-panel {
          position: relative;
          border-radius: 1rem;
          background: rgba(4, 16, 10, 0.72);
          border: 1px solid rgba(80, 255, 140, 0.18);
          backdrop-filter: blur(4px);
          padding: 1.1rem 1.15rem 1.2rem;
        }
        .fy-kicker {
          text-transform: uppercase;
          letter-spacing: 0.16em;
          font-size: 0.72rem;
          color: rgba(150, 255, 190, 0.72);
          margin: 0 0 0.45rem;
          font-family: "IBM Plex Mono", ui-monospace, monospace;
        }
        .fy-transfer h2 {
          margin: 0;
          font-size: clamp(1.4rem, 2.4vw, 1.9rem);
          letter-spacing: -0.02em;
        }
        .fy-wallet {
          margin: 0.75rem 0 0.35rem;
          font-size: 1.05rem;
        }
        .fy-wallet strong {
          color: #7dffb0;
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
          color: rgba(215, 255, 230, 0.8);
        }
        .fy-field input {
          background: rgba(0, 0, 0, 0.35);
          border: 1px solid rgba(80, 255, 140, 0.28);
          color: #e8fff0;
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
          border-color: rgba(80, 255, 140, 0.28);
          color: #b9ffd1;
        }
        .fy-live-copy {
          display: grid;
          gap: 0.85rem;
          margin-top: 1rem;
        }
        .fy-stage {
          min-height: 16rem;
          display: flex;
          flex-direction: column;
          justify-content: flex-end;
          overflow: hidden;
        }
        .fy-scan {
          position: absolute;
          inset: 0;
          background: linear-gradient(180deg, transparent 0%, rgba(80, 255, 140, 0.08) 48%, transparent 100%);
          animation: fy-scan 3.8s linear infinite;
          pointer-events: none;
        }
        .fy-board.is-fall .fy-scan {
          background: linear-gradient(180deg, transparent 0%, rgba(255, 180, 90, 0.1) 48%, transparent 100%);
        }
        .fy-readout {
          position: relative;
          z-index: 1;
        }
        .fy-value {
          font-size: clamp(2.1rem, 4.4vw, 3.2rem);
          letter-spacing: -0.04em;
          text-shadow: 0 0 18px rgba(80, 255, 140, 0.25);
        }
        .fy-board.is-fall .fy-value {
          text-shadow: 0 0 18px rgba(255, 170, 80, 0.28);
        }
        .fy-value span {
          font-size: 0.9rem;
          opacity: 0.7;
          margin-left: 0.35rem;
        }
        .fy-term {
          margin-top: 0.45rem;
          font-size: 0.95rem;
          color: #9affc2;
          font-family: "IBM Plex Mono", ui-monospace, monospace;
        }
        .fy-board.is-fall .fy-term {
          color: #ffd09a;
        }
        .fy-phase {
          font-size: 0.75rem;
          text-transform: uppercase;
          letter-spacing: 0.12em;
          opacity: 0.72;
          margin-top: 0.25rem;
          font-family: "IBM Plex Mono", ui-monospace, monospace;
        }
        .fy-meter {
          position: relative;
          z-index: 1;
          margin-top: 1.4rem;
          height: 8px;
          border-radius: 999px;
          background: rgba(255, 255, 255, 0.08);
          overflow: hidden;
        }
        .fy-meter-fill {
          height: 100%;
          border-radius: inherit;
          background: linear-gradient(90deg, #1f9d55, #7dffb0);
          transition: width 0.8s ease;
          box-shadow: 0 0 12px rgba(80, 255, 140, 0.45);
        }
        .fy-board.is-fall .fy-meter-fill {
          background: linear-gradient(90deg, #c26a1a, #ef9f4a);
          box-shadow: 0 0 12px rgba(255, 170, 80, 0.35);
        }
        .fy-meta {
          position: relative;
          z-index: 1;
          display: flex;
          flex-wrap: wrap;
          gap: 0.75rem 1.15rem;
          margin-top: 0.85rem;
          font-size: 0.85rem;
          opacity: 0.9;
        }
        .fy-feed {
          margin-bottom: 1.75rem;
        }
        .fy-feed-head {
          display: flex;
          align-items: baseline;
          justify-content: space-between;
          gap: 1rem;
          margin-bottom: 0.65rem;
        }
        .fy-feed-head h3,
        .fy-history h3 {
          margin: 0;
          font-size: 1.05rem;
        }
        .fy-live-dot {
          font-family: "IBM Plex Mono", ui-monospace, monospace;
          font-size: 0.75rem;
          letter-spacing: 0.08em;
          text-transform: uppercase;
          color: #1f9d55;
        }
        .fy-live-dot::before {
          content: "";
          display: inline-block;
          width: 0.45rem;
          height: 0.45rem;
          border-radius: 50%;
          background: #1f9d55;
          margin-right: 0.4rem;
          box-shadow: 0 0 0 0 rgba(31, 157, 85, 0.7);
          animation: fy-pulse 1.6s ease-out infinite;
        }
        .fy-tape {
          display: grid;
          gap: 0.55rem;
          max-height: 22rem;
          overflow: auto;
          padding-right: 0.2rem;
        }
        .fy-tx {
          border: 1px solid var(--line, #d5deea);
          background: var(--panel, #f7f9fb);
          border-radius: 0.8rem;
          padding: 0.7rem 0.85rem;
          transition: transform 0.35s ease, border-color 0.35s ease, background 0.35s ease;
        }
        .fy-tx.is-new {
          transform: translateY(-2px);
          border-color: color-mix(in srgb, var(--profit) 55%, var(--line));
          background: color-mix(in srgb, var(--profit) 10%, var(--panel));
        }
        .fy-tx.slip,
        .fy-tx.withdraw {
          border-color: color-mix(in srgb, var(--warn) 40%, var(--line));
        }
        .fy-tx.deposit {
          border-color: color-mix(in srgb, var(--profit) 45%, var(--line));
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
          letter-spacing: 0.08em;
          color: var(--muted);
        }
        .fy-tx-label {
          margin: 0.25rem 0 0.35rem;
          font-size: 0.9rem;
        }
        .fy-tx-meta {
          display: flex;
          flex-wrap: wrap;
          gap: 0.65rem 1rem;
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
          border-bottom: 1px solid var(--line, #e5e7eb);
          padding: 0.75rem 0;
        }
        @keyframes fy-scan {
          from { transform: translateY(-100%); }
          to { transform: translateY(100%); }
        }
        @keyframes fy-pulse {
          0% { box-shadow: 0 0 0 0 rgba(31, 157, 85, 0.55); }
          70% { box-shadow: 0 0 0 0.45rem rgba(31, 157, 85, 0); }
          100% { box-shadow: 0 0 0 0 rgba(31, 157, 85, 0); }
        }
      `}</style>
    </div>
  );
}
