"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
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
};

function formatClock(total: number) {
  const s = Math.max(0, Math.floor(total));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  return `${h}h ${String(m).padStart(2, "0")}m ${String(sec).padStart(2, "0")}s`;
}

export default function FlashYieldPage() {
  const [desk, setDesk] = useState<Desk | null>(null);
  const [amount, setAmount] = useState("");
  const [message, setMessage] = useState("");
  const [nowTick, setNowTick] = useState(0);
  const [accepted, setAccepted] = useState(false);

  async function load() {
    const body = await apiJson<Desk>("/api/v1/flash-yield");
    setDesk(body);
  }

  useEffect(() => {
    setAccepted(sessionStorage.getItem("maestro-account-terms") === "flash_yield");
    load().catch((err: Error) => setMessage(err.message));
  }, []);

  useEffect(() => {
    const id = window.setInterval(() => {
      setNowTick((n) => n + 1);
      if (desk?.active) {
        load().catch(() => undefined);
      }
    }, 4000);
    return () => window.clearInterval(id);
  }, [desk?.active?.id]);

  const active = desk?.active;
  const progressPct = useMemo(() => {
    void nowTick;
    if (!active) return 0;
    return Math.min(100, Math.max(0, Number(active.progress) * 100));
  }, [active, nowTick]);

  async function openStake(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      await apiJson("/api/v1/flash-yield/open", {
        method: "POST",
        body: JSON.stringify({ amount }),
      });
      setAmount("");
      setMessage("Flash Yield opened. Path targets 2× in 7 hours.");
      await load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not open Flash Yield");
    }
  }

  async function exitEarly(id: string) {
    try {
      await apiJson(`/api/v1/flash-yield/${id}/exit`, { method: "POST" });
      setMessage("Early exit settled: principal + half of current profit.");
      await load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Exit failed");
    }
  }

  return (
    <div className="flash-yield">
      <PageTitle
        title="Flash Yield"
        detail="Crypto options rise & fall. Stake USDT — path aims to double in 7 hours. No mining agent. Runs on the server: leaving this page does not stop it. Early exit pays principal + half of accrued profit. Admin gets WhatsApp at each 10% ROI."
      />
      {accepted ? <p className="text-sm text-profit mb-3">Terms accepted. Flash Yield is on the running account list.</p> : null}

      <section className="fy-hero">
        <div className="fy-hero-copy">
          <p className="fy-kicker">{desk?.tagline || "Crypto Options · Rise & Fall"}</p>
          <h2>7-hour double path</h2>
          <p className="text-sm text-muted">
            Wallet {desk?.wallet_usdt || "—"} USDT · Min {desk?.min_deposit || "10"} · Target {desk?.target_multiplier || "2.00"}×
          </p>
          {!active ? (
            <form className="fy-form" onSubmit={openStake}>
              <input
                value={amount}
                onChange={(event) => setAmount(event.target.value)}
                placeholder="USDT amount"
                inputMode="decimal"
                required
              />
              <button className="primary" type="submit">Open Flash Yield</button>
            </form>
          ) : (
            <p className="text-sm">One open position at a time. Watch the path or exit early.</p>
          )}
        </div>

        <div className={`fy-stage ${active?.phase === "fall" ? "is-fall" : "is-rise"}`} aria-live="polite">
          <div className="fy-orbit" />
          <div className="fy-pulse" />
          <div className="fy-readout">
            <div className="fy-value">{active ? active.current_value : "0.00"} <span>USDT</span></div>
            <div className="fy-term">{active?.term || "Awaiting stake"}</div>
            <div className="fy-phase">{active ? (active.phase === "fall" ? "Option fall pulse" : "Option rise pulse") : "Idle"}</div>
          </div>
          <div className="fy-meter">
            <div className="fy-meter-fill" style={{ width: `${progressPct}%` }} />
          </div>
          {active ? (
            <div className="fy-meta">
              <span>Profit {active.profit}</span>
              <span>{formatClock(active.remaining_seconds)} left</span>
              <span>Early exit ≈ {active.early_exit_payout}</span>
            </div>
          ) : null}
        </div>
      </section>

      {active ? (
        <div className="fy-actions">
          <button className="ghost" type="button" onClick={() => exitEarly(active.id)}>
            Exit early (principal + half profit)
          </button>
        </div>
      ) : null}

      <section className="fy-history">
        <h3>Positions</h3>
        {(desk?.positions || []).map((row) => (
          <article key={row.id} className="fy-row">
            <div>
              <strong>{row.principal} USDT</strong>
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
        .fy-hero {
          display: grid;
          gap: 1.5rem;
          margin: 1.5rem 0 2rem;
        }
        @media (min-width: 960px) {
          .fy-hero {
            grid-template-columns: 1fr 1.2fr;
            align-items: stretch;
          }
        }
        .fy-kicker {
          text-transform: uppercase;
          letter-spacing: 0.12em;
          font-size: 0.75rem;
          color: var(--muted, #6b7280);
          margin: 0 0 0.5rem;
        }
        .fy-form {
          display: flex;
          flex-wrap: wrap;
          gap: 0.75rem;
          margin-top: 1rem;
        }
        .fy-stage {
          position: relative;
          min-height: 280px;
          border-radius: 1.25rem;
          overflow: hidden;
          padding: 1.5rem;
          background:
            radial-gradient(circle at 20% 20%, rgba(34, 197, 94, 0.18), transparent 45%),
            radial-gradient(circle at 80% 30%, rgba(14, 165, 233, 0.2), transparent 40%),
            linear-gradient(145deg, #0b1220, #132238 55%, #0f172a);
          color: #e8eef7;
          box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.06);
        }
        .fy-stage.is-fall {
          background:
            radial-gradient(circle at 25% 30%, rgba(248, 113, 113, 0.22), transparent 45%),
            radial-gradient(circle at 75% 20%, rgba(251, 146, 60, 0.16), transparent 40%),
            linear-gradient(145deg, #1a0f14, #231018 55%, #0f172a);
        }
        .fy-orbit,
        .fy-pulse {
          position: absolute;
          inset: 12% 18%;
          border-radius: 50%;
          border: 1px solid rgba(148, 163, 184, 0.25);
          animation: fy-spin 14s linear infinite;
          pointer-events: none;
        }
        .fy-pulse {
          inset: 28% 30%;
          border-style: dashed;
          animation-duration: 7s;
          animation-direction: reverse;
        }
        .fy-stage.is-fall .fy-orbit,
        .fy-stage.is-fall .fy-pulse {
          animation-duration: 9s;
        }
        .fy-readout {
          position: relative;
          z-index: 1;
          margin-top: 2.5rem;
        }
        .fy-value {
          font-size: clamp(2rem, 4vw, 3rem);
          font-variant-numeric: tabular-nums;
          letter-spacing: -0.03em;
        }
        .fy-value span {
          font-size: 0.9rem;
          opacity: 0.7;
          margin-left: 0.35rem;
        }
        .fy-term {
          margin-top: 0.5rem;
          font-size: 0.95rem;
          color: #93c5fd;
        }
        .fy-stage.is-fall .fy-term {
          color: #fdba74;
        }
        .fy-phase {
          font-size: 0.8rem;
          text-transform: uppercase;
          letter-spacing: 0.08em;
          opacity: 0.75;
          margin-top: 0.25rem;
        }
        .fy-meter {
          position: relative;
          z-index: 1;
          margin-top: 1.75rem;
          height: 8px;
          border-radius: 999px;
          background: rgba(255, 255, 255, 0.08);
          overflow: hidden;
        }
        .fy-meter-fill {
          height: 100%;
          border-radius: inherit;
          background: linear-gradient(90deg, #22c55e, #38bdf8);
          transition: width 0.8s ease;
        }
        .fy-stage.is-fall .fy-meter-fill {
          background: linear-gradient(90deg, #f97316, #ef4444);
        }
        .fy-meta {
          position: relative;
          z-index: 1;
          display: flex;
          flex-wrap: wrap;
          gap: 0.75rem 1.25rem;
          margin-top: 0.9rem;
          font-size: 0.85rem;
          opacity: 0.9;
        }
        .fy-actions {
          margin-bottom: 1.5rem;
        }
        .fy-history {
          max-width: 42rem;
        }
        .fy-row {
          border-bottom: 1px solid var(--line, #e5e7eb);
          padding: 0.75rem 0;
        }
        @keyframes fy-spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
      `}</style>
    </div>
  );
}
