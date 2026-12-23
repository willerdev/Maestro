"use client";

import { useState, type ReactNode } from "react";
import { apiJson } from "@/lib/api";
import { Status, moment, money, points, useRemote } from "@/components/rewards/ui";

export type Row = Record<string, unknown> & { id: string };
type Field = {
  key: string;
  label: string;
  type: "text" | "area" | "number" | "money" | "list" | "select" | "bool" | "date";
  options?: [string, string][];
  /** Blank is sent as null. */
  optional?: boolean;
  /** Identifies what was already paid, so it cannot change after creation. */
  fixed?: boolean;
  start?: unknown;
};
type Spec = { fields: Field[]; summary: (row: Row) => ReactNode; create: boolean; noun: string; live: (row: Row) => boolean; help: string };
export type Kind = "rules" | "tiers" | "milestones" | "missions" | "catalog" | "campaigns";
export type Choices = { metrics: Record<string, string>; mission_metrics: string[]; periods: string[] };

const LEVELS: [string, string][] = [
  ["BRONZE", "Bronze"],
  ["SILVER", "Silver"],
  ["GOLD", "Gold"],
  ["PLATINUM", "Platinum"],
  ["DIAMOND", "Diamond"],
];
const STATES: [string, string][] = [
  ["paused", "Paused"],
  ["active", "Active"],
  ["expired", "Expired"],
];

function specs(choices: Choices, campaigns: Row[]): Record<Kind, Spec> {
  const metric = (keys: string[]): [string, string][] => keys.map((key) => [key, choices.metrics[key] || key]);
  const campaign: Field = {
    key: "campaign_id",
    label: "Campaign",
    type: "select",
    optional: true,
    options: [["", "None"], ...campaigns.map((row): [string, string] => [row.id, String(row.name)])],
  };
  const active: Field = { key: "active", label: "Active", type: "bool", start: false };
  return {
    rules: {
      noun: "rule",
      create: true,
      help: "One-time awards. Rules can only use verified activities, never amounts.",
      live: (row) => Boolean(row.active),
      summary: (row) => `${choices.metrics[String(row.metric)] || row.metric} at ${row.threshold} · ${points(Number(row.points))}`,
      fields: [
        { key: "code", label: "Code", type: "text", fixed: true },
        { key: "name", label: "Name", type: "text" },
        { key: "description", label: "Description", type: "area" },
        { key: "metric", label: "Activity", type: "select", options: metric(Object.keys(choices.metrics)) },
        { key: "threshold", label: "Needed", type: "number", start: 1 },
        { key: "points", label: "Points", type: "number", start: 50 },
        active,
      ],
    },
    tiers: {
      noun: "level",
      create: false,
      help: "Only list benefits you already deliver. Members see them exactly as written.",
      live: () => true,
      summary: (row) => `${row.min_tenure_days} days · ${points(Number(row.min_lifetime_points))} · ${row.min_activities} activities`,
      fields: [
        { key: "name", label: "Name", type: "text" },
        { key: "min_tenure_days", label: "Active membership days", type: "number" },
        { key: "min_lifetime_points", label: "Lifetime points", type: "number" },
        { key: "min_activities", label: "Completed activities", type: "number" },
        { key: "benefits", label: "Benefits, one per line", type: "list" },
      ],
    },
    milestones: {
      noun: "milestone",
      create: true,
      help: "Paid once per member when their active membership reaches the day count.",
      live: (row) => Boolean(row.active),
      summary: (row) => `${row.days} days · ${points(Number(row.points))}`,
      fields: [
        { key: "days", label: "Days", type: "number", fixed: true, start: 30 },
        { key: "name", label: "Name", type: "text" },
        { key: "points", label: "Points", type: "number", start: 100 },
        { key: "benefit", label: "Benefit", type: "text" },
        active,
      ],
    },
    missions: {
      noun: "mission",
      create: true,
      help: "Missions cannot use deposits, withdrawals, trade count, volume or profit.",
      live: (row) => row.status === "active",
      summary: (row) => `${choices.metrics[String(row.metric)] || row.metric} ${row.target} · ${row.period} · ${points(Number(row.points))}`,
      fields: [
        { key: "name", label: "Name", type: "text" },
        { key: "description", label: "Description", type: "area" },
        { key: "metric", label: "Activity", type: "select", options: metric(choices.mission_metrics) },
        { key: "target", label: "Target", type: "number", start: 1 },
        { key: "period", label: "Repeats", type: "select", options: choices.periods.map((key) => [key, key === "once" ? "Once" : key[0].toUpperCase() + key.slice(1)]) },
        { key: "points", label: "Points", type: "number", start: 25 },
        { key: "status", label: "Status", type: "select", options: STATES },
        { key: "min_tier", label: "Lowest level", type: "select", options: LEVELS },
        { key: "starts_at", label: "Starts (your time)", type: "date", optional: true },
        { key: "ends_at", label: "Ends (your time)", type: "date", optional: true },
        campaign,
      ],
    },
    catalog: {
      noun: "reward",
      create: true,
      help: "A reward with a cost can only be redeemed while the funded budget covers it. Vouchers are fulfilled by hand.",
      live: (row) => Boolean(row.active),
      summary: (row) =>
        `${points(Number(row.points))} · costs ${money(Number(row.cost_cents))} · ${row.stock === null ? "no stock limit" : `${row.stock} left`}`,
      fields: [
        { key: "code", label: "Code", type: "text", fixed: true },
        { key: "name", label: "Name", type: "text" },
        { key: "description", label: "Description", type: "area" },
        { key: "conditions", label: "Conditions", type: "area" },
        { key: "points", label: "Points", type: "number", start: 100 },
        { key: "cost_cents", label: "Cost to Maestro (USD)", type: "money", start: 0 },
        { key: "stock", label: "Stock, blank for no limit", type: "number", optional: true },
        { key: "per_user_limit", label: "Limit per member, 0 for none", type: "number", start: 1 },
        { key: "min_tier", label: "Lowest level", type: "select", options: LEVELS },
        { key: "voucher_days", label: "Voucher valid for days", type: "number", start: 90 },
        { key: "starts_at", label: "Starts (your time)", type: "date", optional: true },
        { key: "expires_at", label: "Ends (your time)", type: "date", optional: true },
        campaign,
        active,
      ],
    },
    campaigns: {
      noun: "campaign",
      create: true,
      help: "A campaign caps what its missions and rewards can give out. A budget of 0 gives out nothing.",
      live: (row) => row.status === "active",
      summary: (row) =>
        `${Number(row.points_used).toLocaleString()} of ${points(Number(row.budget_points))} · ${money(Number(row.cost_used_cents))} of ${money(Number(row.budget_cents))}`,
      fields: [
        { key: "name", label: "Name", type: "text" },
        { key: "description", label: "Description", type: "area" },
        { key: "status", label: "Status", type: "select", options: STATES },
        { key: "starts_at", label: "Starts (your time)", type: "date", optional: true },
        { key: "ends_at", label: "Ends (your time)", type: "date", optional: true },
        { key: "budget_points", label: "Points budget", type: "number", start: 0 },
        { key: "budget_cents", label: "Money budget (USD)", type: "money", start: 0 },
      ],
    },
  };
}

function localInput(value: string) {
  const at = new Date(value);
  return new Date(at.getTime() - at.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

function toDraft(field: Field, row: Row | null): string | boolean {
  const value = row ? row[field.key] : field.start;
  if (field.type === "bool") return Boolean(value);
  if (field.type === "select") return String(value ?? field.options?.[0]?.[0] ?? "");
  if (value === null || value === undefined || value === "") return "";
  if (field.type === "money") return (Number(value) / 100).toFixed(2);
  if (field.type === "list") return (value as string[]).join("\n");
  if (field.type === "date") return localInput(String(value));
  return String(value);
}

function toValue(field: Field, draft: string | boolean): unknown {
  if (typeof draft === "boolean") return draft;
  const text = draft.trim();
  if (!text && field.optional) return null;
  if (field.type === "number") return Number(text);
  if (field.type === "money") return Math.round(Number(text) * 100);
  if (field.type === "list") return text.split("\n").map((line) => line.trim()).filter(Boolean);
  if (field.type === "date") return new Date(text).toISOString();
  return text;
}

export function ConfigEditor({ kind, title, choices }: { kind: Kind; title: string; choices: Choices }) {
  const { data, error, reload } = useRemote<Record<string, Row[]>>(`/api/v1/admin/rewards/${kind}`);
  const campaigns = useRemote<{ campaigns: Row[] }>("/api/v1/admin/rewards/campaigns");
  const [open, setOpen] = useState<string>("");
  const [message, setMessage] = useState("");
  const spec = specs(choices, campaigns.data?.campaigns || [])[kind];
  const rows = data?.[kind] || [];

  function saved(name: string) {
    setOpen("");
    setMessage(`${name} saved.`);
    reload();
  }

  return (
    <section>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">{title}</h2>
        {spec.create ? (
          <button type="button" className="ghost" onClick={() => setOpen(open === "new" ? "" : "new")}>
            {open === "new" ? "Close" : `Add ${spec.noun}`}
          </button>
        ) : null}
      </div>
      <p className="mb-3 text-sm text-muted">{spec.help}</p>
      <Status error={error} message={message} />
      {open === "new" ? <EditForm kind={kind} spec={spec} row={null} onSaved={saved} onCancel={() => setOpen("")} /> : null}
      <ul className="book divide-y divide-line">
        {rows.map((row) => (
          <li key={row.id} className="px-3 py-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="font-medium">{String(row.name)}</div>
                <div className="text-sm text-muted">{spec.summary(row)}</div>
                {row.ends_at || row.expires_at ? <div className="text-xs text-muted">Ends {moment(String(row.ends_at || row.expires_at))}</div> : null}
              </div>
              <div className="flex items-center gap-2">
                {kind === "tiers" ? null : <span className={`pill ${spec.live(row) ? "ok" : "idle"}`}>{spec.live(row) ? "Active" : "Off"}</span>}
                <button type="button" className="ghost" aria-label={`${open === row.id ? "Close" : "Edit"} ${row.name}`} onClick={() => setOpen(open === row.id ? "" : row.id)}>
                  {open === row.id ? "Close" : "Edit"}
                </button>
              </div>
            </div>
            {open === row.id ? <EditForm kind={kind} spec={spec} row={row} onSaved={saved} onCancel={() => setOpen("")} /> : null}
          </li>
        ))}
        {data && !rows.length ? <li className="px-3 py-3 text-sm text-muted">Nothing here yet.</li> : null}
      </ul>
    </section>
  );
}

function EditForm({ kind, spec, row, onSaved, onCancel }: { kind: Kind; spec: Spec; row: Row | null; onSaved: (name: string) => void; onCancel: () => void }) {
  const [draft, setDraft] = useState<Record<string, string | boolean>>(() => Object.fromEntries(spec.fields.map((field) => [field.key, toDraft(field, row)])));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function set(key: string, value: string | boolean) {
    setDraft((current) => ({ ...current, [key]: value }));
  }

  async function save() {
    setBusy(true);
    setError("");
    try {
      const values = Object.fromEntries(spec.fields.map((field) => [field.key, toValue(field, draft[field.key])]));
      // Kept as stored: this form does not edit the icon, and a missing value would clear it.
      if (kind === "catalog" && row) values.icon = row.icon;
      await apiJson(`/api/v1/admin/rewards/${kind}`, { method: "POST", body: JSON.stringify(row ? { id: row.id, ...values } : values) });
      onSaved(String(values.name));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "That could not be saved");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      className="my-3 rounded-lg border border-line p-3"
      onSubmit={(event) => {
        event.preventDefault();
        save();
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {spec.fields.map((field) => {
          const value = draft[field.key];
          const wide = field.type === "area" || field.type === "list";
          if (field.type === "bool") {
            return (
              <label key={field.key} className="choice compact self-end">
                <input type="checkbox" checked={Boolean(value)} onChange={(event) => set(field.key, event.target.checked)} />
                <span>{field.label}</span>
              </label>
            );
          }
          return (
            <label key={field.key} className={`grid content-start gap-1 text-sm ${wide ? "sm:col-span-2 lg:col-span-3" : ""}`}>
              <span className="text-muted">{field.label}</span>
              {field.type === "select" ? (
                <select value={String(value)} onChange={(event) => set(field.key, event.target.value)}>
                  {field.options?.map(([key, text]) => (
                    <option key={key} value={key}>{text}</option>
                  ))}
                </select>
              ) : wide ? (
                <textarea rows={field.type === "list" ? 5 : 2} value={String(value)} onChange={(event) => set(field.key, event.target.value)} />
              ) : (
                <input
                  type={field.type === "date" ? "datetime-local" : field.type === "text" ? "text" : "number"}
                  step={field.type === "money" ? "0.01" : undefined}
                  min={field.type === "number" || field.type === "money" ? 0 : undefined}
                  required={!field.optional && !(field.key === "benefit")}
                  disabled={Boolean(field.fixed && row)}
                  value={String(value)}
                  onChange={(event) => set(field.key, event.target.value)}
                />
              )}
            </label>
          );
        })}
      </div>
      <div className="mt-3 flex gap-2">
        <button className="primary" disabled={busy}>Save</button>
        <button type="button" className="ghost" onClick={onCancel}>Cancel</button>
      </div>
      <div className="mt-2"><Status error={error} /></div>
    </form>
  );
}
