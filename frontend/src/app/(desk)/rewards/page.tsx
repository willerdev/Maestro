"use client";

import { useRef, useState } from "react";
import { PageTitle } from "@/components/Shell";
import { apiJson } from "@/lib/api";
import { KIND_LABELS, Meter, Metric, Status, Tabs, day, moment, points, signed, useRemote, useTab, type HistoryRow } from "@/components/rewards/ui";

type Need = { label: string; have: number; need: number; share: number };
type Tier = {
  code: string;
  name: string;
  benefits: string[];
  min_tenure_days: number;
  min_lifetime_points: number;
  min_activities: number;
  current: boolean;
  unlocked: boolean;
};
type Membership = { tier: { code: string; name: string }; next_tier: { code: string; name: string } | null; progress: number; requirements: Need[]; tiers: Tier[] };
type Overview = {
  name: string;
  suspended: boolean;
  balance: number;
  lifetime_earned: number;
  lifetime_redeemed: number;
  membership: Membership;
  active_missions: number;
  completed_missions: number;
  recent: HistoryRow[];
};
type Mission = {
  id: string;
  name: string;
  description: string;
  metric: string;
  period: string;
  progress: number;
  target: number;
  points: number;
  ends_at: string;
  completed: boolean;
  paid: boolean;
};
type Missions = { active: Mission[]; history: { name: string; period: string; points: number; completed_at: string }[] };
type Item = {
  id: string;
  name: string;
  description: string;
  conditions: string;
  points: number;
  stock: number | null;
  min_tier: string;
  voucher_days: number;
  expires_at: string;
  can_redeem: boolean;
  reason: string;
};
type Redemption = { id: string; name: string; points: number; voucher_code: string; status: string; note: string; expires_at: string; created_at: string };
type Catalog = { balance: number; items: Item[]; redemptions: Redemption[] };
type Milestone = { days: number; name: string; points: number; benefit: string; reached: boolean; reached_at: string; paid: boolean; progress: number };
type Journey = { qualifying_days: number; member_since: string; rule: string; milestones: Milestone[] };
type Lesson = { code: string; title: string; body: string; questions: { question: string; options: string[] }[]; completed_at: string };

const TABS = [
  ["overview", "Overview"],
  ["missions", "My Missions"],
  ["store", "Rewards Store"],
  ["journey", "Loyalty Journey"],
  ["benefits", "Membership Benefits"],
  ["history", "Points History"],
] as const;

const PERIOD_LABELS: Record<string, string> = { daily: "Daily", weekly: "Weekly", monthly: "Monthly", once: "One time" };
const VOUCHER_STATES: Record<string, [string, string]> = {
  pending: ["Being prepared", "warn"],
  fulfilled: ["Ready", "ok"],
  used: ["Used", "idle"],
  expired: ["Expired", "bad"],
  cancelled: ["Cancelled", "idle"],
};

export default function RewardsPage() {
  const [tab, choose] = useTab(TABS);
  const overview = useRemote<Overview>("/api/v1/rewards/overview");

  return (
    <div>
      <PageTitle title="Maestro Rewards" detail="Points for keeping your account secure, learning, and staying with us. The amount you deposit or hold never changes what you earn." />
      <Status error={overview.error} />
      {overview.data?.suspended ? <Status error="Rewards are paused on this login. Your points are kept. Contact support." /> : null}
      {overview.data ? (
        <>
          <Tabs tabs={TABS} tab={tab} choose={choose} label="Rewards sections" />
          {tab === "overview" ? <OverviewTab data={overview.data} choose={choose} /> : null}
          {tab === "missions" ? <MissionsTab /> : null}
          {tab === "store" ? <StoreTab onRedeemed={overview.reload} /> : null}
          {tab === "journey" ? <JourneyTab /> : null}
          {tab === "benefits" ? <BenefitsTab data={overview.data.membership} /> : null}
          {tab === "history" ? <HistoryTab /> : null}
        </>
      ) : overview.error ? null : (
        <p className="text-muted">Loading rewards…</p>
      )}
    </div>
  );
}

function OverviewTab({ data, choose }: { data: Overview; choose: (tab: (typeof TABS)[number][0]) => void }) {
  const { membership } = data;
  return (
    <div className="space-y-5">
      <section className="grid gap-3 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <div className="metric accent">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="label">Welcome, {data.name}</div>
            <span className="pill live">{membership.tier.name}</span>
          </div>
          <div className="num mt-2 text-3xl font-semibold">{points(data.balance)}</div>
          <div className="mt-1 text-sm text-muted">Maestro Points are for rewards only. They are not money and cannot be withdrawn.</div>
          <div className="mt-4 flex flex-wrap gap-2">
            <button type="button" className="primary" onClick={() => choose("missions")}>See missions</button>
            <button type="button" className="ghost" onClick={() => choose("store")}>Open the store</button>
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Metric label="Lifetime points" value={points(data.lifetime_earned)} />
          <Metric label="Redeemed" value={points(data.lifetime_redeemed)} />
          <Metric label="Active missions" value={data.active_missions} />
          <Metric label="Completed missions" value={data.completed_missions} />
        </div>
      </section>
      <NextLevel data={membership} />
      <section>
        <h2 className="mb-2 font-semibold">Recent activity</h2>
        <HistoryList rows={data.recent} />
      </section>
    </div>
  );
}

function NextLevel({ data }: { data: Membership }) {
  if (!data.next_tier) {
    return <div className="metric">You hold the highest membership level, {data.tier.name}. Withdrawing money never lowers it.</div>;
  }
  return (
    <section className="metric">
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-semibold">Progress to {data.next_tier.name}</h2>
        <span className="num text-sm text-muted">{data.progress}%</span>
      </div>
      <Meter value={data.progress} label={`Progress to ${data.next_tier.name}`} />
      <ul className="mt-3 grid gap-3 sm:grid-cols-3">
        {data.requirements.map((row) => (
          <li key={row.label}>
            <div className="flex items-baseline justify-between gap-2 text-sm">
              <span className="text-muted">{row.label}</span>
              <span className="num">{row.have.toLocaleString()} / {row.need.toLocaleString()}</span>
            </div>
            <Meter value={row.share} label={row.label} />
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-muted">All three are needed. Withdrawing money never lowers your level.</p>
    </section>
  );
}

function MissionsTab() {
  const missions = useRemote<Missions>("/api/v1/rewards/missions");
  const lessons = useRemote<{ lessons: Lesson[] }>("/api/v1/rewards/lessons");
  if (!missions.data) return missions.error ? <Status error={missions.error} /> : <p className="text-muted">Loading missions…</p>;
  return (
    <div className="space-y-5">
      <section className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {missions.data.active.map((row) => (
          <article key={row.id} className="metric flex flex-col gap-2">
            <div className="flex items-start justify-between gap-2">
              <h2 className="font-semibold">{row.name}</h2>
              <span className={`pill ${row.completed ? "ok" : "idle"}`}>{row.completed ? "Done" : PERIOD_LABELS[row.period] || row.period}</span>
            </div>
            <p className="text-sm text-muted">{row.description}</p>
            <div className="mt-auto">
              <div className="mb-1 flex justify-between text-sm">
                <span className="num">{Math.min(row.progress, row.target)} of {row.target}</span>
                <span className="num font-semibold">{points(row.points)}</span>
              </div>
              <Meter value={(row.progress / row.target) * 100} label={`${row.name} progress`} />
              <p className="mt-2 text-xs text-muted">
                {row.completed && !row.paid
                  ? "Completed before Rewards opened, so no points were paid."
                  : row.ends_at && !row.completed
                    ? `Ends ${moment(row.ends_at)}`
                    : row.paid
                      ? "Points added"
                      : "No deadline"}
              </p>
            </div>
          </article>
        ))}
        {!missions.data.active.length ? <p className="text-sm text-muted">No missions are running right now.</p> : null}
      </section>

      <section>
        <h2 className="mb-2 font-semibold">Lessons</h2>
        <Status error={lessons.error} />
        <div className="space-y-2">
          {lessons.data?.lessons.map((lesson) => (
            <LessonCard
              key={lesson.code}
              lesson={lesson}
              onPassed={() => {
                lessons.reload();
                missions.reload();
              }}
            />
          ))}
          {lessons.data && !lessons.data.lessons.length ? <p className="text-sm text-muted">No lessons yet.</p> : null}
        </div>
      </section>

      <section>
        <h2 className="mb-2 font-semibold">Mission history</h2>
        {missions.data.history.length ? (
          <ul className="book divide-y divide-line">
            {missions.data.history.map((row) => (
              <li key={`${row.name}-${row.period}`} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
                <span>
                  {row.name}
                  <span className="block text-xs text-muted">{moment(row.completed_at)}</span>
                </span>
                <span className="num pos">{signed(row.points)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted">Finished missions will be listed here.</p>
        )}
      </section>
    </div>
  );
}

function LessonCard({ lesson, onPassed }: { lesson: Lesson; onPassed: () => void }) {
  const [picks, setPicks] = useState<Record<number, number>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function send() {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const result = await apiJson<{ passed: boolean; correct: number; total: number }>(`/api/v1/rewards/lessons/${lesson.code}/answers`, {
        method: "POST",
        body: JSON.stringify({ answers: lesson.questions.map((_, index) => picks[index]) }),
      });
      if (result.passed) {
        setMessage(`Passed with ${result.correct} of ${result.total}.`);
        onPassed();
      } else {
        setError(`${result.correct} of ${result.total} correct. Read it again and retry.`);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Your answers could not be sent");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="book px-3 py-2">
      <summary className="flex cursor-pointer items-center justify-between gap-3">
        <span className="font-medium">{lesson.title}</span>
        <span className={`pill ${lesson.completed_at ? "ok" : "idle"}`}>{lesson.completed_at ? "Completed" : "Not started"}</span>
      </summary>
      <p className="mt-3 max-w-3xl whitespace-pre-line text-sm">{lesson.body}</p>
      {lesson.completed_at ? (
        <p className="my-3 text-sm text-muted">Completed {day(lesson.completed_at)}</p>
      ) : (
        <form
          className="mt-3 space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            send();
          }}
        >
          {lesson.questions.map((item, index) => (
            <fieldset key={item.question} className="section">
              <legend>{item.question}</legend>
              <div className="grid gap-2 sm:grid-cols-2">
                {item.options.map((option, choice) => (
                  <label key={option} className={`choice compact ${picks[index] === choice ? "on" : ""}`}>
                    <input
                      type="radio"
                      name={`${lesson.code}-${index}`}
                      checked={picks[index] === choice}
                      onChange={() => setPicks((current) => ({ ...current, [index]: choice }))}
                    />
                    <span>{option}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          ))}
          <button className="primary" disabled={busy || Object.keys(picks).length < lesson.questions.length}>
            Check answers
          </button>
        </form>
      )}
      <div className="mt-2">
        <Status error={error} message={message} />
      </div>
    </details>
  );
}

function StoreTab({ onRedeemed }: { onRedeemed: () => void }) {
  const catalog = useRemote<Catalog>("/api/v1/rewards/catalog");
  const [asking, setAsking] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  // One key per confirmation, so a repeated tap or a retry after a lost reply cannot charge twice.
  const requestKey = useRef("");

  function ask(id: string) {
    requestKey.current = `web-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
    setError("");
    setMessage("");
    setAsking(id);
  }

  async function redeem(item: Item) {
    setBusy(true);
    setError("");
    try {
      const row = await apiJson<Redemption>("/api/v1/rewards/redeem", {
        method: "POST",
        body: JSON.stringify({ item_id: item.id, request_key: requestKey.current }),
      });
      setAsking("");
      setMessage(`${row.name} is yours. Voucher ${row.voucher_code} is listed under My rewards.`);
      onRedeemed();
      await catalog.reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "That reward could not be redeemed");
    } finally {
      setBusy(false);
    }
  }

  if (!catalog.data) return catalog.error ? <Status error={catalog.error} /> : <p className="text-muted">Loading the store…</p>;
  const { balance, items, redemptions } = catalog.data;
  return (
    <div className="space-y-5">
      <p className="text-sm text-muted">
        You have <span className="num font-semibold text-ink">{points(balance)}</span> to spend.
      </p>
      <Status error={error} message={message} />
      <section className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {items.map((item) => (
          <article key={item.id} className="metric flex flex-col gap-2">
            <div className="flex items-start justify-between gap-2">
              <h2 className="font-semibold">{item.name}</h2>
              <span className="num whitespace-nowrap font-semibold">{points(item.points)}</span>
            </div>
            <p className="text-sm text-muted">{item.description}</p>
            {item.conditions ? <p className="text-xs text-muted">{item.conditions}</p> : null}
            <p className="text-xs text-muted">
              {[
                item.stock === null ? "" : `${item.stock} left`,
                item.voucher_days ? `Valid ${item.voucher_days} days after you redeem` : "",
                item.expires_at ? `Offer ends ${day(item.expires_at)}` : "",
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
            <div className="mt-auto pt-1">
              {asking === item.id ? (
                <div className="space-y-2">
                  <p className="text-sm">
                    Spend {points(item.points)}? You will have {points(balance - item.points)} left.
                  </p>
                  <div className="flex gap-2">
                    <button type="button" className="primary" disabled={busy} onClick={() => redeem(item)}>
                      Confirm
                    </button>
                    <button type="button" className="ghost" disabled={busy} onClick={() => setAsking("")}>
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <>
                  <button type="button" className="primary" disabled={!item.can_redeem} onClick={() => ask(item.id)}>
                    Redeem
                  </button>
                  {item.reason ? <p className="mt-2 text-sm text-muted">{item.reason}</p> : null}
                </>
              )}
            </div>
          </article>
        ))}
        {!items.length ? <p className="text-sm text-muted">There are no rewards to redeem yet.</p> : null}
      </section>
      <section>
        <h2 className="mb-2 font-semibold">My rewards</h2>
        {redemptions.length ? (
          <ul className="book divide-y divide-line">
            {redemptions.map((row) => {
              const [label, tone] = VOUCHER_STATES[row.status] || [row.status, "idle"];
              return (
                <li key={row.id} className="flex flex-wrap items-center justify-between gap-3 px-3 py-3 text-sm">
                  <span className="min-w-0">
                    <span className="font-medium">{row.name}</span>
                    <span className="num block break-all text-xs text-muted">{row.voucher_code}</span>
                    <span className="block text-xs text-muted">
                      {points(row.points)} on {day(row.created_at)}
                      {row.expires_at ? ` · valid until ${day(row.expires_at)}` : ""}
                    </span>
                    {row.note ? <span className="block">{row.note}</span> : null}
                  </span>
                  <span className={`pill ${tone}`}>{label}</span>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-sm text-muted">Rewards you redeem will be listed here.</p>
        )}
      </section>
    </div>
  );
}

function JourneyTab() {
  const { data, error } = useRemote<Journey>("/api/v1/rewards/loyalty-journey");
  if (!data) return error ? <Status error={error} /> : <p className="text-muted">Loading your journey…</p>;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <Metric label="Active membership" value={`${data.qualifying_days} days`} tone="accent" />
        <Metric label="Member since" value={day(data.member_since)} />
      </div>
      <p className="text-sm text-muted">{data.rule}</p>
      <ol className="journey">
        {data.milestones.map((row) => (
          <li key={row.days} className={row.reached ? "reached" : ""}>
            <div className="metric">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h2 className="font-semibold">{row.name}</h2>
                  <p className="text-sm text-muted">{row.days} days</p>
                </div>
                <span className="num font-semibold">{points(row.points)}</span>
              </div>
              {row.benefit ? <p className="mt-1 text-sm">{row.benefit}</p> : null}
              {row.reached ? (
                <p className="mt-2 text-sm text-muted">
                  Reached {day(row.reached_at)}
                  {row.paid ? ", points added" : ", before Rewards opened"}
                </p>
              ) : (
                <div className="mt-3">
                  <Meter value={row.progress} label={`${row.name} progress`} />
                  <p className="mt-1 text-xs text-muted">{row.days - data.qualifying_days} days to go</p>
                </div>
              )}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

function BenefitsTab({ data }: { data: Membership }) {
  return (
    <div className="space-y-4">
      <NextLevel data={data} />
      <section className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {data.tiers.map((tier) => (
          <article key={tier.code} className={`metric ${tier.current ? "accent" : ""}`}>
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-semibold">{tier.name}</h2>
              <span className={`pill ${tier.current ? "live" : tier.unlocked ? "ok" : "idle"}`}>{tier.current ? "Your level" : tier.unlocked ? "Unlocked" : "Locked"}</span>
            </div>
            <p className="mt-1 text-xs text-muted">
              {tier.min_tenure_days || tier.min_lifetime_points || tier.min_activities
                ? `${tier.min_tenure_days} days · ${points(tier.min_lifetime_points)} lifetime · ${tier.min_activities} activities`
                : "Every member starts here"}
            </p>
            <ul className="mt-3 list-disc space-y-1 pl-5 text-sm">
              {tier.benefits.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </article>
        ))}
      </section>
    </div>
  );
}

const PAGE = 25;

function HistoryTab() {
  const [offset, setOffset] = useState(0);
  const { data, error } = useRemote<{ items: HistoryRow[]; more: boolean }>(`/api/v1/rewards/points-history?limit=${PAGE}&offset=${offset}`);
  if (!data) return error ? <Status error={error} /> : <p className="text-muted">Loading history…</p>;
  return (
    <div>
      <Status error={error} />
      <HistoryList rows={data.items} />
      {offset || data.more ? (
        <div className="mt-3 flex gap-2">
          <button type="button" className="ghost" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Newer</button>
          <button type="button" className="ghost" disabled={!data.more} onClick={() => setOffset(offset + PAGE)}>Older</button>
        </div>
      ) : null}
    </div>
  );
}

function HistoryList({ rows }: { rows: HistoryRow[] }) {
  if (!rows.length) return <p className="text-sm text-muted">No points yet. Finish a mission to earn your first.</p>;
  return (
    <ul className="book divide-y divide-line">
      {rows.map((row) => (
        <li key={row.id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
          <span className="min-w-0">
            {row.description}
            <span className="block text-xs text-muted">
              {KIND_LABELS[row.kind] || row.kind} · {moment(row.created_at)}
            </span>
          </span>
          <span className="text-right">
            <span className={`num block whitespace-nowrap font-semibold ${row.points > 0 ? "pos" : ""}`}>{signed(row.points)}</span>
            <span className="num block whitespace-nowrap text-xs text-muted">Balance {row.balance_after.toLocaleString()}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}
