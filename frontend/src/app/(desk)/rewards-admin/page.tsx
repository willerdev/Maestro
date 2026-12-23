"use client";

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { PageTitle } from "@/components/Shell";
import { ConfigEditor, type Choices } from "@/components/rewards/ConfigEditor";
import { KIND_LABELS, Metric, Status, Tabs, moment, money, points, signed, useRemote, useTab } from "@/components/rewards/ui";
import { api, apiJson } from "@/lib/api";

const BASE = "/api/v1/admin/rewards";

type Budget = {
  allocated_cents: number;
  committed_cents: number;
  outstanding_cents: number;
  delivered_cents: number;
  available_cents: number;
  monthly_budget_cents: number;
  month_used_cents: number;
};
type Settings = Choices & {
  enabled: boolean;
  starts_at: string;
  include_history: boolean;
  monthly_budget_cents: number;
  point_cost_micros: number;
  backup_ref: string;
  shared_secret_confirmed: boolean;
  gates: { code: string; label: string; passed: boolean; detail: string }[];
  budget: Budget;
};
type Analytics = {
  points_issued: number;
  points_redeemed: number;
  points_outstanding: number;
  liability_cents: number;
  members: Record<string, number>;
  suspended: number;
  redemptions: Record<string, number>;
};
type Member = {
  id: string;
  email: string;
  full_name: string;
  eligible: boolean;
  tier: string;
  balance: number;
  lifetime_earned: number;
  lifetime_redeemed: number;
  suspended: boolean;
  suspended_reason: string;
};
type Entry = {
  id: string;
  email: string;
  kind: string;
  points: number;
  balance_after: number;
  description: string;
  reason: string;
  created_at: string;
  reversed: boolean;
  can_reverse: boolean;
};
type Redemption = {
  id: string;
  email: string;
  name: string;
  points: number;
  cost_cents: number;
  voucher_code: string;
  status: string;
  note: string;
  created_at: string;
};
type Allocation = { id: string; amount_cents: number; source_kind: string; source_ref: string; note: string; created_at: string };
type Unproven = { id: string; email: string; amount: string; currency: string; address: string; created_at: string };
type Checks = {
  balance_drift: Record<string, unknown>[];
  awards_without_source: { transaction_id: string; email: string; description: string; now: string }[];
  shared_deposit_hashes: { tx_hash: string; logins: number }[];
  shared_ip_addresses: { ip: string; logins: number }[];
  unproven_withdrawals: Unproven[];
};
type DryRun = {
  people: { user_id: string; email: string; due_points: number; due: string[]; history_points: number; history: string[] }[];
  due_points: number;
  history_points: number;
  note: string;
};

const TABS = [
  ["launch", "Launch"],
  ["members", "Members"],
  ["redemptions", "Redemptions"],
  ["rules", "Rules"],
  ["levels", "Levels"],
  ["missions", "Missions"],
  ["store", "Store"],
  ["campaigns", "Campaigns"],
  ["budget", "Budget"],
  ["ledger", "Ledger"],
  ["checks", "Checks"],
] as const;

const post = <T,>(path: string, body: unknown) => apiJson<T>(`${BASE}${path}`, { method: "POST", body: JSON.stringify(body) });

function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  async function run(work: () => Promise<string>) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      setMessage(await work());
      return true;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "That could not be saved");
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, message, run };
}

export default function RewardsAdminPage() {
  const [tab, choose] = useTab(TABS);
  const settings = useRemote<Settings>(`${BASE}/settings`);
  const data = settings.data;
  return (
    <div>
      <PageTitle title="Rewards Admin" detail="Every change here is written to the audit log." />
      <Status error={settings.error} />
      {data ? (
        <>
          <Tabs tabs={TABS} tab={tab} choose={choose} label="Rewards admin sections" />
          {tab === "launch" ? <LaunchTab data={data} reload={settings.reload} /> : null}
          {tab === "members" ? <MembersTab /> : null}
          {tab === "redemptions" ? <RedemptionsTab /> : null}
          {tab === "rules" ? (
            <div className="space-y-8">
              <ConfigEditor kind="rules" title="Reward rules" choices={data} />
              <ConfigEditor kind="milestones" title="Loyalty milestones" choices={data} />
            </div>
          ) : null}
          {tab === "levels" ? <ConfigEditor kind="tiers" title="Membership levels" choices={data} /> : null}
          {tab === "missions" ? <ConfigEditor kind="missions" title="Missions" choices={data} /> : null}
          {tab === "store" ? <ConfigEditor kind="catalog" title="Rewards store" choices={data} /> : null}
          {tab === "campaigns" ? <ConfigEditor kind="campaigns" title="Campaigns" choices={data} /> : null}
          {tab === "budget" ? <BudgetTab data={data} reload={settings.reload} /> : null}
          {tab === "ledger" ? <LedgerTab /> : null}
          {tab === "checks" ? <ChecksTab onProof={settings.reload} /> : null}
        </>
      ) : settings.error ? null : (
        <p className="text-muted">Loading rewards admin…</p>
      )}
    </div>
  );
}

function LaunchTab({ data, reload }: { data: Settings; reload: () => Promise<void> }) {
  const analytics = useRemote<Analytics>(`${BASE}/analytics`);
  const [backup, setBackup] = useState(data.backup_ref);
  const [secret, setSecret] = useState(data.shared_secret_confirmed);
  const [history, setHistory] = useState(data.include_history);
  const action = useAction();
  const toggle = useAction();
  const waiting = data.gates.filter((gate) => !gate.passed).length;
  const stats = analytics.data;

  return (
    <div className="space-y-5">
      <section className={`metric ${data.enabled ? "good" : "accent"}`}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-semibold">Rewards is {data.enabled ? "on" : "off"}</h2>
            <p className="text-sm text-muted">
              {data.enabled
                ? `Members can see it. Awards count from ${moment(data.starts_at)}.`
                : waiting
                  ? `Members cannot see it and no points are awarded. ${waiting} launch ${waiting === 1 ? "check is" : "checks are"} still open.`
                  : "Members cannot see it yet. All launch checks have passed."}
            </p>
          </div>
          <button
            type="button"
            className={data.enabled ? "danger" : "primary"}
            disabled={toggle.busy || (!data.enabled && waiting > 0)}
            onClick={() =>
              toggle.run(async () => {
                await post("/settings", { enabled: !data.enabled });
                await reload();
                return data.enabled ? "Rewards is off. Balances and vouchers are kept." : "Rewards is on.";
              })
            }
          >
            {data.enabled ? "Switch off" : "Switch on"}
          </button>
        </div>
        <div className="mt-2"><Status error={toggle.error} message={toggle.message} /></div>
      </section>

      <section>
        <h2 className="mb-2 font-semibold">Launch checks</h2>
        <ul className="book divide-y divide-line">
          {data.gates.map((gate) => (
            <li key={gate.code} className="flex items-start justify-between gap-3 px-3 py-3">
              <span>
                <span className="font-medium">{gate.label}</span>
                {gate.detail ? <span className="block text-sm text-muted">{gate.detail}</span> : null}
              </span>
              <span className={`pill ${gate.passed ? "ok" : "warn"}`}>{gate.passed ? "Passed" : "Open"}</span>
            </li>
          ))}
        </ul>
      </section>

      <form
        className="metric space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          action.run(async () => {
            await post("/settings", {
              backup_ref: backup.trim(),
              shared_secret_confirmed: secret,
              ...(history === data.include_history ? {} : { include_history: history }),
            });
            await reload();
            return "Saved.";
          });
        }}
      >
        <h2 className="font-semibold">Confirmations</h2>
        <label className="grid max-w-xl gap-1 text-sm">
          <span className="text-muted">Database backup reference</span>
          <input value={backup} maxLength={200} onChange={(event) => setBackup(event.target.value)} placeholder="Snapshot name and date" />
        </label>
        <label className="choice max-w-xl">
          <input type="checkbox" checked={secret} onChange={(event) => setSecret(event.target.checked)} />
          <span>Every API host uses the same signing secret</span>
        </label>
        <label className="choice max-w-xl">
          <input type="checkbox" checked={history} onChange={(event) => setHistory(event.target.checked)} />
          <span>
            Pay points for activity from before launch
            <span className="block text-sm text-muted">Off by default. See the preview under Checks before turning this on.</span>
          </span>
        </label>
        <button className="primary" disabled={action.busy}>Save</button>
        <Status error={action.error} message={action.message} />
      </form>

      {stats ? (
        <section>
          <h2 className="mb-2 font-semibold">Totals</h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Metric label="Points issued" value={points(stats.points_issued)} />
            <Metric label="Points redeemed" value={points(stats.points_redeemed)} />
            <Metric
              label="Points outstanding"
              value={points(stats.points_outstanding)}
              note={data.point_cost_micros ? `About ${money(stats.liability_cents)} to honour` : "Set a cost per point under Budget to see what this could cost"}
            />
            <Metric label="Paused members" value={stats.suspended} />
          </div>
          <p className="mt-3 text-sm text-muted">
            Members by level: {Object.entries(stats.members).map(([tier, count]) => `${tier.toLowerCase()} ${count}`).join(", ") || "none yet"}. Redemptions:{" "}
            {Object.entries(stats.redemptions).map(([status, count]) => `${status} ${count}`).join(", ") || "none yet"}.
          </p>
        </section>
      ) : (
        <Status error={analytics.error} />
      )}
    </div>
  );
}

function MembersTab() {
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState("");
  const { data, error, reload } = useRemote<{ users: Member[]; more: boolean }>(`${BASE}/users?limit=50&offset=${offset}&search=${encodeURIComponent(query)}`);
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setQuery(search.trim());
      setOffset(0);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [search]);

  return (
    <section>
      <label className="mb-3 grid max-w-sm gap-1 text-sm">
        <span className="text-muted">Find a member</span>
        <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Name or email" />
      </label>
      <Status error={error} />
      <ul className="book divide-y divide-line">
        {data?.users.map((row) => (
          <li key={row.id} className="px-3 py-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="break-all font-medium">{row.email}</div>
                <div className="text-sm text-muted">
                  {row.eligible ? `${row.tier.toLowerCase()} · ${points(row.balance)} · ${points(row.lifetime_earned)} earned · ${points(row.lifetime_redeemed)} redeemed` : "Does not take part"}
                </div>
                {row.suspended ? <div className="text-sm text-warn">Paused: {row.suspended_reason}</div> : null}
              </div>
              {row.eligible ? (
                <button type="button" className="ghost" aria-label={`Manage ${row.email}`} onClick={() => setOpen(open === row.id ? "" : row.id)}>
                  {open === row.id ? "Close" : "Manage"}
                </button>
              ) : null}
            </div>
            {open === row.id ? <MemberForms member={row} reload={reload} /> : null}
          </li>
        ))}
        {data && !data.users.length ? <li className="px-3 py-3 text-sm text-muted">No one matches.</li> : null}
      </ul>
      <Pager offset={offset} size={50} more={Boolean(data?.more)} go={setOffset} />
    </section>
  );
}

function Pager({ offset, size, more, go }: { offset: number; size: number; more: boolean; go: (offset: number) => void }) {
  if (!offset && !more) return null;
  return (
    <div className="mt-3 flex gap-2">
      <button type="button" className="ghost" disabled={!offset} onClick={() => go(Math.max(0, offset - size))}>Previous</button>
      <button type="button" className="ghost" disabled={!more} onClick={() => go(offset + size)}>Next</button>
    </div>
  );
}

function MemberForms({ member, reload }: { member: Member; reload: () => Promise<void> }) {
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [pauseReason, setPauseReason] = useState("");
  const action = useAction();
  const requestKey = useRef("");

  async function adjust(event: FormEvent) {
    event.preventDefault();
    // Kept until it succeeds, so retrying after a lost reply cannot adjust twice.
    requestKey.current ||= `desk-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
    const done = await action.run(async () => {
      await post("/adjustments", { user_id: member.id, points: Number(amount), reason, request_key: requestKey.current });
      return `${signed(Number(amount))} recorded.`;
    });
    if (done) {
      requestKey.current = "";
      setAmount("");
      setReason("");
      reload();
    }
  }

  async function pause(event: FormEvent) {
    event.preventDefault();
    const done = await action.run(async () => {
      await post(`/users/${member.id}/suspension`, { suspended: !member.suspended, reason: pauseReason });
      return member.suspended ? "Rewards restored." : "Rewards paused. Points are kept.";
    });
    if (done) {
      setPauseReason("");
      reload();
    }
  }

  return (
    <div className="mt-3">
      <div className="grid gap-3 lg:grid-cols-2">
        <form className="rounded-lg border border-line p-3" onSubmit={adjust}>
          <h3 className="mb-2 font-medium">Adjust points</h3>
          <div className="grid gap-2 sm:grid-cols-[8rem_minmax(0,1fr)]">
            <label className="grid gap-1 text-sm">
              <span className="text-muted">Points, + or −</span>
              <input
                type="number"
                required
                value={amount}
                onChange={(event) => {
                  requestKey.current = "";
                  setAmount(event.target.value);
                }}
              />
            </label>
            <label className="grid gap-1 text-sm">
              <span className="text-muted">Reason</span>
              <input required minLength={5} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
            </label>
          </div>
          <button className="primary mt-3" disabled={action.busy}>Record adjustment</button>
        </form>
        <form className="rounded-lg border border-line p-3" onSubmit={pause}>
          <h3 className="mb-2 font-medium">{member.suspended ? "Restore rewards" : "Pause rewards"}</h3>
          <label className="grid gap-1 text-sm">
            <span className="text-muted">Reason</span>
            <input required minLength={5} maxLength={240} value={pauseReason} onChange={(event) => setPauseReason(event.target.value)} />
          </label>
          <button className={`${member.suspended ? "primary" : "danger"} mt-3`} disabled={action.busy}>{member.suspended ? "Restore" : "Pause"}</button>
        </form>
      </div>
      <div className="mt-2"><Status error={action.error} message={action.message} /></div>
    </div>
  );
}

const QUEUES: [string, string][] = [
  ["pending", "To fulfil"],
  ["fulfilled", "Ready"],
  ["used", "Used"],
  ["expired", "Expired"],
  ["cancelled", "Cancelled"],
];

function RedemptionsTab() {
  const [status, setStatus] = useState("pending");
  const { data, error, reload } = useRemote<{ redemptions: Redemption[] }>(`${BASE}/redemptions?status=${status}`);
  return (
    <section>
      <label className="mb-3 grid max-w-xs gap-1 text-sm">
        <span className="text-muted">Show</span>
        <select value={status} onChange={(event) => setStatus(event.target.value)}>
          {QUEUES.map(([key, label]) => (
            <option key={key} value={key}>{label}</option>
          ))}
        </select>
      </label>
      <Status error={error} />
      <ul className="book divide-y divide-line">
        {data?.redemptions.map((row) => (
          <RedemptionRow key={row.id} row={row} reload={reload} />
        ))}
        {data && !data.redemptions.length ? <li className="px-3 py-3 text-sm text-muted">Nothing here.</li> : null}
      </ul>
    </section>
  );
}

function RedemptionRow({ row, reload }: { row: Redemption; reload: () => Promise<void> }) {
  const [note, setNote] = useState("");
  const action = useAction();
  async function settle(verb: "fulfil" | "use" | "cancel") {
    if (await action.run(async () => (await post(`/redemptions/${row.id}/${verb}`, { note }), "Saved."))) reload();
  }
  return (
    <li className="px-3 py-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 text-sm">
          <div className="font-medium">{row.name}</div>
          <div className="break-all text-muted">{row.email} · {moment(row.created_at)}</div>
          <div className="num text-muted">{row.voucher_code} · {points(row.points)} · {money(row.cost_cents)}</div>
          {row.note ? <div>{row.note}</div> : null}
        </div>
        {row.status === "pending" || row.status === "fulfilled" ? (
          <div className="flex flex-wrap items-end gap-2">
            <label className="grid gap-1 text-sm">
              <span className="text-muted">Note to the member</span>
              <input value={note} maxLength={500} onChange={(event) => setNote(event.target.value)} />
            </label>
            {row.status === "pending" ? (
              <button type="button" className="primary" disabled={action.busy} onClick={() => settle("fulfil")}>Fulfil</button>
            ) : (
              <button type="button" className="primary" disabled={action.busy} onClick={() => settle("use")}>Mark used</button>
            )}
            <button type="button" className="danger" disabled={action.busy} onClick={() => settle("cancel")}>Cancel and return points</button>
          </div>
        ) : null}
      </div>
      <Status error={action.error} message={action.message} />
    </li>
  );
}

function BudgetTab({ data, reload }: { data: Settings; reload: () => Promise<void> }) {
  const allocations = useRemote<{ allocations: Allocation[]; sources: Record<string, string> }>(`${BASE}/allocations`);
  const [monthly, setMonthly] = useState((data.monthly_budget_cents / 100).toFixed(2));
  const [perPoint, setPerPoint] = useState(String(data.point_cost_micros / 1_000_000));
  const [amount, setAmount] = useState("");
  const [kind, setKind] = useState("realized_platform_revenue");
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  const limits = useAction();
  const funding = useAction();
  const { budget } = data;
  return (
    <div className="space-y-5">
      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Metric label="Recorded funding" value={money(budget.allocated_cents)} />
        <Metric label="Available" value={money(budget.available_cents)} tone={budget.available_cents > 0 ? "good" : ""} />
        <Metric label="Waiting to be fulfilled" value={money(budget.outstanding_cents)} />
        <Metric label="Used this month" value={money(budget.month_used_cents)} note={`Limit ${money(budget.monthly_budget_cents)}`} />
      </section>
      <p className="text-sm text-muted">This is a record of money already set aside. It does not move any funds, and customer balances must never be used.</p>
      <div className="grid gap-3 lg:grid-cols-2">
        <form
          className="metric space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            funding
              .run(async () => {
                await post("/allocations", { amount_cents: Math.round(Number(amount) * 100), source_kind: kind, source_ref: reference, note });
                return "Funding recorded.";
              })
              .then((done) => {
                if (!done) return;
                setAmount("");
                setReference("");
                setNote("");
                allocations.reload();
                reload();
              });
          }}
        >
          <h2 className="font-semibold">Record funding</h2>
          <label className="grid gap-1 text-sm">
            <span className="text-muted">Amount (USD), minus to take some back</span>
            <input type="number" step="0.01" required value={amount} onChange={(event) => setAmount(event.target.value)} />
          </label>
          <label className="grid gap-1 text-sm">
            <span className="text-muted">Source</span>
            <select value={kind} onChange={(event) => setKind(event.target.value)}>
              {Object.entries(allocations.data?.sources || {}).map(([key, label]) => (
                <option key={key} value={key}>{label}</option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-sm">
            <span className="text-muted">Document or ledger reference</span>
            <input required minLength={4} maxLength={200} value={reference} onChange={(event) => setReference(event.target.value)} />
          </label>
          <label className="grid gap-1 text-sm">
            <span className="text-muted">Note</span>
            <input maxLength={500} value={note} onChange={(event) => setNote(event.target.value)} />
          </label>
          <button className="primary" disabled={funding.busy}>Record funding</button>
          <Status error={funding.error} message={funding.message} />
        </form>
        <form
          className="metric space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            limits.run(async () => {
              await post("/settings", { monthly_budget_cents: Math.round(Number(monthly) * 100), point_cost_micros: Math.round(Number(perPoint) * 1_000_000) });
              await reload();
              return "Limits saved.";
            });
          }}
        >
          <h2 className="font-semibold">Limits</h2>
          <label className="grid gap-1 text-sm">
            <span className="text-muted">Monthly limit (USD)</span>
            <input type="number" step="0.01" min={0} required value={monthly} onChange={(event) => setMonthly(event.target.value)} />
          </label>
          <label className="grid gap-1 text-sm">
            <span className="text-muted">Estimated cost of one point (USD), for reports only</span>
            <input type="number" step="0.000001" min={0} required value={perPoint} onChange={(event) => setPerPoint(event.target.value)} />
          </label>
          <button className="primary" disabled={limits.busy}>Save limits</button>
          <Status error={limits.error} message={limits.message} />
        </form>
      </div>
      <section>
        <h2 className="mb-2 font-semibold">Funding records</h2>
        <Status error={allocations.error} />
        <ul className="book divide-y divide-line">
          {allocations.data?.allocations.map((row) => (
            <li key={row.id} className="flex items-start justify-between gap-3 px-3 py-2 text-sm">
              <span className="min-w-0">
                {allocations.data?.sources[row.source_kind] || row.source_kind}
                <span className="block break-all text-muted">{row.source_ref}{row.note ? ` · ${row.note}` : ""}</span>
                <span className="block text-xs text-muted">{moment(row.created_at)}</span>
              </span>
              <span className="num font-semibold">{money(row.amount_cents)}</span>
            </li>
          ))}
          {allocations.data && !allocations.data.allocations.length ? <li className="px-3 py-3 text-sm text-muted">No funding recorded.</li> : null}
        </ul>
      </section>
    </div>
  );
}

function LedgerTab() {
  const [offset, setOffset] = useState(0);
  const { data, error, reload } = useRemote<{ items: Entry[]; more: boolean }>(`${BASE}/transactions?limit=50&offset=${offset}`);
  return (
    <section>
      <p className="mb-3 text-sm text-muted">Entries cannot be edited or deleted. A mistake is corrected with a reversal.</p>
      <Status error={error} />
      <ul className="book divide-y divide-line">
        {data?.items.map((row) => (
          <LedgerRow key={row.id} row={row} reload={reload} />
        ))}
        {data && !data.items.length ? <li className="px-3 py-3 text-sm text-muted">No entries yet.</li> : null}
      </ul>
      <Pager offset={offset} size={50} more={Boolean(data?.more)} go={setOffset} />
    </section>
  );
}

function LedgerRow({ row, reload }: { row: Entry; reload: () => Promise<void> }) {
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");
  const action = useAction();
  return (
    <li className="px-3 py-2 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="min-w-0">
          {row.description}
          <span className="block break-all text-xs text-muted">{row.email} · {KIND_LABELS[row.kind] || row.kind} · {moment(row.created_at)}{row.reversed ? " · reversed" : ""}</span>
          {row.reason ? <span className="block text-xs">{row.reason}</span> : null}
        </span>
        <span className="flex items-center gap-3">
          <span className="num font-semibold">{signed(row.points)}</span>
          {row.can_reverse ? <button type="button" className="ghost" onClick={() => setAsking(!asking)}>{asking ? "Close" : "Reverse"}</button> : null}
        </span>
      </div>
      {asking ? (
        <form
          className="mt-2 flex flex-wrap items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            action.run(async () => (await post(`/transactions/${row.id}/reverse`, { reason }), "Reversed.")).then((done) => {
              if (!done) return;
              setAsking(false);
              reload();
            });
          }}
        >
          <label className="grid flex-1 gap-1">
            <span className="text-muted">Reason</span>
            <input required minLength={5} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
          </label>
          <button className="danger" disabled={action.busy}>Reverse {points(Math.abs(row.points))}</button>
        </form>
      ) : null}
      <Status error={action.error} message={action.message} />
    </li>
  );
}

function ChecksTab({ onProof }: { onProof: () => Promise<void> }) {
  const checks = useRemote<Checks>(`${BASE}/reconciliation`);
  const [preview, setPreview] = useState<DryRun | null>(null);
  const action = useAction();
  const download = useAction();

  async function save(kind: string) {
    const response = await api(`${BASE}/export/${kind}`);
    if (!response.ok) throw new Error("That report could not be prepared");
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = `maestro-rewards-${kind}.csv`;
    link.click();
    URL.revokeObjectURL(url);
    return "Report downloaded.";
  }

  const data = checks.data;
  return (
    <div className="space-y-6">
      <section>
        <h2 className="mb-2 font-semibold">Reports</h2>
        <div className="flex flex-wrap gap-2">
          {[["users", "Members"], ["ledger", "Points ledger"], ["redemptions", "Redemptions"]].map(([kind, label]) => (
            <button key={kind} type="button" className="ghost" disabled={download.busy} onClick={() => download.run(() => save(kind))}>
              {label} CSV
            </button>
          ))}
        </div>
        <div className="mt-2"><Status error={download.error} message={download.message} /></div>
      </section>

      <section>
        <h2 className="mb-2 font-semibold">Award preview</h2>
        <p className="mb-2 text-sm text-muted">Shows what one-time rules and milestones would pay now. It writes nothing.</p>
        <button
          type="button"
          className="ghost"
          disabled={action.busy}
          onClick={() => action.run(async () => (setPreview(await apiJson<DryRun>(`${BASE}/dry-run`)), "Preview ready."))}
        >
          Run preview
        </button>
        <div className="mt-2"><Status error={action.error} message={preview ? "" : action.message} /></div>
        {preview ? (
          <>
            <p className="my-2 text-sm">
              Due now: <span className="num font-semibold">{points(preview.due_points)}</span>. From before launch:{" "}
              <span className="num font-semibold">{points(preview.history_points)}</span>. {preview.note}
            </p>
            <List
              rows={preview.people.filter((row) => row.due_points || row.history_points)}
              empty="Nobody has anything due."
              render={(row) => (
                <>
                  <span className="break-all font-medium">{row.email}</span>
                  {row.due.length ? <span className="block text-muted">Due {points(row.due_points)}: {row.due.join(", ")}</span> : null}
                  {row.history.length ? <span className="block text-muted">Before launch {points(row.history_points)}: {row.history.join(", ")}</span> : null}
                </>
              )}
            />
          </>
        ) : null}
      </section>

      <Status error={checks.error} />
      {data ? (
        <>
          <Check title="Balances that do not match the ledger" rows={data.balance_drift} empty="All balances match." render={(row) => <span className="num break-all">{JSON.stringify(row)}</span>} />
          <Check
            title="Awards whose payment changed afterwards"
            rows={data.awards_without_source}
            empty="None found."
            render={(row) => <>{row.email}: {row.description}. The payment is now {row.now}. Review it and reverse it under Ledger if needed.</>}
          />
          <Check
            title="Deposit hashes claimed by more than one login"
            rows={data.shared_deposit_hashes}
            empty="None found."
            render={(row) => <><span className="num break-all">{row.tx_hash}</span> on {row.logins} logins</>}
          />
          <Check
            title="Sign-in addresses shared by three or more logins"
            rows={data.shared_ip_addresses}
            empty="None found."
            render={(row) => <><span className="num">{row.ip}</span> on {row.logins} logins. A shared office or mobile network can also cause this.</>}
          />
          <Check
            title="Completed withdrawals with no proof of payment"
            rows={data.unproven_withdrawals}
            empty="Every completed withdrawal is proven."
            render={(row) => (
              <ProofRow
                row={row}
                onSaved={() => {
                  checks.reload();
                  onProof();
                }}
              />
            )}
          />
        </>
      ) : null}
    </div>
  );
}

function List<T>({ rows, empty, render }: { rows: T[]; empty: string; render: (row: T) => ReactNode }) {
  return (
    <ul className="book divide-y divide-line">
      {rows.map((row, index) => (
        <li key={index} className="px-3 py-2 text-sm">{render(row)}</li>
      ))}
      {!rows.length ? <li className="px-3 py-2 text-sm text-muted">{empty}</li> : null}
    </ul>
  );
}

function Check<T>({ title, rows, empty, render }: { title: string; rows: T[]; empty: string; render: (row: T) => ReactNode }) {
  return (
    <section>
      <div className="mb-2 flex items-center gap-2">
        <h2 className="font-semibold">{title}</h2>
        {rows.length ? <span className="pill warn">{rows.length}</span> : null}
      </div>
      <List rows={rows} empty={empty} render={render} />
    </section>
  );
}

function ProofRow({ row, onSaved }: { row: Unproven; onSaved: () => void }) {
  const [hash, setHash] = useState("");
  const action = useAction();
  return (
    <form
      className="flex flex-wrap items-end justify-between gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        action.run(async () => (await post("/payout-proofs", { transfer_id: row.id, tx_hash: hash.trim() }), "Proof recorded.")).then((done) => done && onSaved());
      }}
    >
      <span className="min-w-0">
        <span className="break-all font-medium">{row.email}</span>
        <span className="block text-muted">{row.amount} {row.currency.toUpperCase()} · {moment(row.created_at)}</span>
        {row.address ? <span className="num block break-all text-xs text-muted">{row.address}</span> : null}
      </span>
      <span className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1">
          <span className="text-muted">Tron transaction hash</span>
          <input required minLength={64} maxLength={64} value={hash} onChange={(event) => setHash(event.target.value)} />
        </label>
        <button className="ghost" disabled={action.busy}>Check and record</button>
      </span>
      {action.error || action.message ? <span className="w-full"><Status error={action.error} message={action.message} /></span> : null}
    </form>
  );
}
