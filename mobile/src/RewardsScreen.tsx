import { useCallback, useEffect, useRef, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";
import { apiJson } from "./api";
import { Button, Card, ErrorText, Grid, Label, Muted, Notice, Row, Screen, SkeletonCard, Title } from "./ui";
import { colors } from "./theme";

type HistoryRow = { id: string; kind: string; points: number; balance_after: number; description: string; created_at: string };
type Tier = { code: string; name: string; benefits: string[]; min_tenure_days: number; min_lifetime_points: number; min_activities: number; current: boolean; unlocked: boolean };
type Membership = {
  tier: { name: string };
  next_tier: { name: string } | null;
  progress: number;
  requirements: { label: string; have: number; need: number; share: number }[];
  tiers: Tier[];
};
type Overview = {
  suspended: boolean;
  balance: number;
  lifetime_earned: number;
  lifetime_redeemed: number;
  active_missions: number;
  completed_missions: number;
  membership: Membership;
  recent: HistoryRow[];
};
type Mission = { id: string; name: string; description: string; period: string; progress: number; target: number; points: number; ends_at: string; completed: boolean; paid: boolean };
type Missions = { active: Mission[]; history: { name: string; period: string; points: number; completed_at: string }[] };
type Lesson = { code: string; title: string; body: string; questions: { question: string; options: string[] }[]; completed_at: string };
type Item = { id: string; name: string; description: string; conditions: string; points: number; stock: number | null; voucher_days: number; expires_at: string; can_redeem: boolean; reason: string };
type Redemption = { id: string; name: string; points: number; voucher_code: string; status: string; note: string; expires_at: string; created_at: string };
type Catalog = { balance: number; items: Item[]; redemptions: Redemption[] };
type Journey = {
  qualifying_days: number;
  rule: string;
  milestones: { days: number; name: string; points: number; benefit: string; reached: boolean; reached_at: string; paid: boolean; progress: number }[];
};

const TABS = [
  ["overview", "Overview"],
  ["missions", "Missions"],
  ["store", "Store"],
  ["journey", "Journey"],
  ["benefits", "Benefits"],
  ["history", "History"],
] as const;
type Tab = (typeof TABS)[number][0];

const KINDS: Record<string, string> = { earn: "Earned", redeem: "Redeemed", adjust: "Adjusted", reversal: "Reversed", refund: "Returned" };
const PERIODS: Record<string, string> = { daily: "Daily", weekly: "Weekly", monthly: "Monthly", once: "One time" };
const STATES: Record<string, string> = { pending: "Being prepared", fulfilled: "Ready", used: "Used", expired: "Expired", cancelled: "Cancelled" };

const points = (value: number) => `${value.toLocaleString()} MP`;
const signed = (value: number) => `${value > 0 ? "+" : ""}${points(value)}`;
const day = (value: string) => (value ? new Date(value).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "");
const failure = (reason: unknown, fallback: string) => (reason instanceof Error ? reason.message : fallback);

function useLoad<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const reload = useCallback(async () => {
    try {
      setData(await apiJson<T>(path));
      setError("");
    } catch (reason) {
      setError(failure(reason, "Rewards could not be loaded"));
    }
  }, [path]);
  useEffect(() => {
    reload();
  }, [reload]);
  return { data, error, reload };
}

function Heading({ children }: { children: string }) {
  return <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>{children}</Text>;
}

function Meter({ value, label }: { value: number; label: string }) {
  const share = Math.max(0, Math.min(100, Math.round(value)));
  return (
    <View
      accessibilityRole="progressbar"
      accessibilityLabel={label}
      accessibilityValue={{ min: 0, max: 100, now: share }}
      style={{ height: 8, borderRadius: 4, backgroundColor: colors.panelSoft, overflow: "hidden" }}
    >
      <View style={{ width: `${share}%`, height: 8, backgroundColor: colors.text }} />
    </View>
  );
}

export function RewardsScreen() {
  const [tab, setTab] = useState<Tab>("overview");
  const overview = useLoad<Overview>("/api/v1/rewards/overview");
  const data = overview.data;

  return (
    <Screen>
      <Title title="Maestro Rewards" detail="Points for security, learning, and staying with us. The amount you deposit or hold never changes what you earn." />
      <ErrorText>{overview.error}</ErrorText>
      {data?.suspended ? <ErrorText>Rewards are paused on this login. Your points are kept. Contact support.</ErrorText> : null}
      {!data && !overview.error ? <SkeletonCard lines={5} /> : null}
      {data ? (
        <>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }} accessibilityRole="tablist">
            {TABS.map(([key, label]) => (
              <Pressable
                key={key}
                onPress={() => setTab(key)}
                accessibilityRole="tab"
                accessibilityLabel={label}
                accessibilityState={{ selected: tab === key }}
                android_ripple={{ color: "#979DAC33" }}
                style={{
                  minHeight: 48,
                  paddingHorizontal: 16,
                  borderRadius: 24,
                  borderWidth: 1,
                  borderColor: tab === key ? colors.primary : colors.line,
                  backgroundColor: tab === key ? colors.primary : "transparent",
                  justifyContent: "center",
                }}
              >
                <Text style={{ color: tab === key ? colors.onPrimary : colors.text, fontWeight: "600", fontSize: 16 }}>{label}</Text>
              </Pressable>
            ))}
          </ScrollView>
          {tab === "overview" ? <OverviewTab data={data} open={setTab} /> : null}
          {tab === "missions" ? <MissionsTab /> : null}
          {tab === "store" ? <StoreTab onRedeemed={overview.reload} /> : null}
          {tab === "journey" ? <JourneyTab /> : null}
          {tab === "benefits" ? <BenefitsTab data={data.membership} /> : null}
          {tab === "history" ? <HistoryTab /> : null}
        </>
      ) : null}
    </Screen>
  );
}

function OverviewTab({ data, open }: { data: Overview; open: (tab: Tab) => void }) {
  return (
    <>
      <Card>
        <Label>{`${data.membership.tier.name} member`}</Label>
        <Text style={{ color: colors.text, fontSize: 32, fontWeight: "700" }}>{points(data.balance)}</Text>
        <Muted>Points are for rewards only. They are not money and cannot be withdrawn.</Muted>
        <Button label="See missions" onPress={() => open("missions")} />
        <Button label="Open the store" tone="ghost" onPress={() => open("store")} />
      </Card>
      <Grid columns={2}>
        <Stat label="Lifetime" value={points(data.lifetime_earned)} />
        <Stat label="Redeemed" value={points(data.lifetime_redeemed)} />
        <Stat label="Active missions" value={String(data.active_missions)} />
        <Stat label="Completed" value={String(data.completed_missions)} />
      </Grid>
      <NextLevel data={data.membership} />
      <Heading>Recent activity</Heading>
      <HistoryList rows={data.recent} />
    </>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <Card>
      <Label>{label}</Label>
      <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>{value}</Text>
    </Card>
  );
}

function NextLevel({ data }: { data: Membership }) {
  if (!data.next_tier) {
    return (
      <Card>
        <Muted>{`You hold the highest level, ${data.tier.name}. Withdrawing money never lowers it.`}</Muted>
      </Card>
    );
  }
  return (
    <Card>
      <Heading>{`Progress to ${data.next_tier.name}`}</Heading>
      <Meter value={data.progress} label={`Progress to ${data.next_tier.name}`} />
      {data.requirements.map((row) => (
        <Row key={row.label} label={row.label} value={`${row.have.toLocaleString()} / ${row.need.toLocaleString()}`} />
      ))}
      <Muted>All three are needed. Withdrawing money never lowers your level.</Muted>
    </Card>
  );
}

function MissionsTab() {
  const missions = useLoad<Missions>("/api/v1/rewards/missions");
  const lessons = useLoad<{ lessons: Lesson[] }>("/api/v1/rewards/lessons");
  if (!missions.data) return missions.error ? <ErrorText>{missions.error}</ErrorText> : <SkeletonCard lines={4} />;
  return (
    <>
      <ErrorText>{missions.error}</ErrorText>
      {missions.data.active.map((row) => (
        <Card key={row.id}>
          <Label>{row.completed ? "Done" : PERIODS[row.period] || row.period}</Label>
          <Heading>{row.name}</Heading>
          <Muted>{row.description}</Muted>
          <Meter value={(row.progress / row.target) * 100} label={`${row.name} progress`} />
          <Row label={`${Math.min(row.progress, row.target)} of ${row.target}`} value={points(row.points)} />
          {row.completed && !row.paid ? <Muted>Completed before Rewards opened, so no points were paid.</Muted> : null}
          {row.paid ? <Muted>Points added</Muted> : null}
          {!row.completed && row.ends_at ? <Muted>{`Ends ${day(row.ends_at)}`}</Muted> : null}
        </Card>
      ))}
      {!missions.data.active.length ? <Muted>No missions are running right now.</Muted> : null}
      <Heading>Lessons</Heading>
      <ErrorText>{lessons.error}</ErrorText>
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
      <Heading>Mission history</Heading>
      {missions.data.history.length ? (
        <Card>
          {missions.data.history.map((row) => (
            <Row key={`${row.name}-${row.period}`} label={`${row.name}, ${day(row.completed_at)}`} value={signed(row.points)} />
          ))}
        </Card>
      ) : (
        <Muted>Finished missions will be listed here.</Muted>
      )}
    </>
  );
}

function LessonCard({ lesson, onPassed }: { lesson: Lesson; onPassed: () => void }) {
  const [open, setOpen] = useState(false);
  const [picks, setPicks] = useState<Record<number, number>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function send() {
    setBusy(true);
    setError("");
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
      setError(failure(reason, "Your answers could not be sent"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <Heading>{lesson.title}</Heading>
      <Notice>{message}</Notice>
      {lesson.completed_at ? <Muted>{`Completed ${day(lesson.completed_at)}`}</Muted> : null}
      <Button label={open ? "Close lesson" : lesson.completed_at ? "Read again" : "Start lesson"} tone="ghost" onPress={() => setOpen(!open)} />
      {open ? (
        <>
          <Text style={{ color: colors.text, fontSize: 16, lineHeight: 24 }}>{lesson.body}</Text>
          {lesson.completed_at
            ? null
            : lesson.questions.map((item, index) => (
                <View key={item.question} style={{ gap: 8 }} accessibilityRole="radiogroup" accessibilityLabel={item.question}>
                  <Text style={{ color: colors.text, fontSize: 16, fontWeight: "700" }}>{item.question}</Text>
                  {item.options.map((option, choice) => {
                    const on = picks[index] === choice;
                    return (
                      <Pressable
                        key={option}
                        onPress={() => setPicks((current) => ({ ...current, [index]: choice }))}
                        accessibilityRole="radio"
                        accessibilityLabel={option}
                        accessibilityState={{ checked: on }}
                        style={{
                          minHeight: 48,
                          borderWidth: on ? 2 : 1,
                          borderColor: on ? colors.text : colors.line,
                          backgroundColor: colors.panelSoft,
                          borderRadius: 12,
                          padding: 12,
                          justifyContent: "center",
                        }}
                      >
                        <Text style={{ color: colors.text, fontSize: 16, fontWeight: on ? "700" : "400" }}>{option}</Text>
                      </Pressable>
                    );
                  })}
                </View>
              ))}
          {lesson.completed_at ? null : (
            <Button label={busy ? "Checking…" : "Check answers"} disabled={busy || Object.keys(picks).length < lesson.questions.length} onPress={send} />
          )}
          <ErrorText>{error}</ErrorText>
        </>
      ) : null}
    </Card>
  );
}

function StoreTab({ onRedeemed }: { onRedeemed: () => void }) {
  const catalog = useLoad<Catalog>("/api/v1/rewards/catalog");
  const [asking, setAsking] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  // One key per confirmation, so a repeated tap or a retry after a lost reply cannot charge twice.
  const requestKey = useRef("");

  async function redeem(item: Item) {
    setBusy(true);
    setError("");
    try {
      const row = await apiJson<Redemption>("/api/v1/rewards/redeem", {
        method: "POST",
        body: JSON.stringify({ item_id: item.id, request_key: requestKey.current }),
      });
      setAsking("");
      setMessage(`${row.name} is yours. The voucher is under My rewards.`);
      onRedeemed();
      await catalog.reload();
    } catch (reason) {
      setError(failure(reason, "That reward could not be redeemed"));
    } finally {
      setBusy(false);
    }
  }

  if (!catalog.data) return catalog.error ? <ErrorText>{catalog.error}</ErrorText> : <SkeletonCard lines={4} />;
  const { balance, items, redemptions } = catalog.data;
  return (
    <>
      <Muted>{`You have ${points(balance)} to spend.`}</Muted>
      <Notice>{message}</Notice>
      {items.map((item) => (
        <Card key={item.id}>
          <Heading>{item.name}</Heading>
          <Text style={{ color: colors.text, fontSize: 16, fontWeight: "600" }}>{points(item.points)}</Text>
          <Muted>{item.description}</Muted>
          {item.conditions ? <Muted>{item.conditions}</Muted> : null}
          {item.stock !== null ? <Muted>{`${item.stock} left`}</Muted> : null}
          {item.voucher_days ? <Muted>{`Valid ${item.voucher_days} days after you redeem`}</Muted> : null}
          {item.expires_at ? <Muted>{`Offer ends ${day(item.expires_at)}`}</Muted> : null}
          {asking === item.id ? (
            <>
              <Text style={{ color: colors.text, fontSize: 16 }}>{`Spend ${points(item.points)}? You will have ${points(balance - item.points)} left.`}</Text>
              <Button label={busy ? "Redeeming…" : "Confirm"} disabled={busy} onPress={() => redeem(item)} />
              <Button label="Cancel" tone="ghost" disabled={busy} onPress={() => setAsking("")} />
              <ErrorText>{error}</ErrorText>
            </>
          ) : (
            <>
              <Button
                label="Redeem"
                disabled={!item.can_redeem}
                onPress={() => {
                  requestKey.current = `phone-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
                  setError("");
                  setMessage("");
                  setAsking(item.id);
                }}
              />
              {item.reason ? <Muted>{item.reason}</Muted> : null}
            </>
          )}
        </Card>
      ))}
      {!items.length ? <Muted>There are no rewards to redeem yet.</Muted> : null}
      <Heading>My rewards</Heading>
      {redemptions.map((row) => (
        <Card key={row.id}>
          <Label>{STATES[row.status] || row.status}</Label>
          <Heading>{row.name}</Heading>
          <Text selectable style={{ color: colors.text, fontSize: 16 }}>{row.voucher_code}</Text>
          <Muted>{`${points(row.points)} on ${day(row.created_at)}${row.expires_at ? `, valid until ${day(row.expires_at)}` : ""}`}</Muted>
          {row.note ? <Muted>{row.note}</Muted> : null}
        </Card>
      ))}
      {!redemptions.length ? <Muted>Rewards you redeem will be listed here.</Muted> : null}
    </>
  );
}

function JourneyTab() {
  const { data, error } = useLoad<Journey>("/api/v1/rewards/loyalty-journey");
  if (!data) return error ? <ErrorText>{error}</ErrorText> : <SkeletonCard lines={4} />;
  return (
    <>
      <Card>
        <Label>Active membership</Label>
        <Text style={{ color: colors.text, fontSize: 24, fontWeight: "700" }}>{`${data.qualifying_days} days`}</Text>
        <Muted>{data.rule}</Muted>
      </Card>
      {data.milestones.map((row) => (
        <Card key={row.days}>
          <Label>{`${row.days} days`}</Label>
          <Heading>{row.name}</Heading>
          <Text style={{ color: colors.text, fontSize: 16, fontWeight: "600" }}>{points(row.points)}</Text>
          {row.benefit ? <Muted>{row.benefit}</Muted> : null}
          <Meter value={row.reached ? 100 : row.progress} label={`${row.name} progress`} />
          <Muted>
            {row.reached ? `Reached ${day(row.reached_at)}${row.paid ? ", points added" : ", before Rewards opened"}` : `${row.days - data.qualifying_days} days to go`}
          </Muted>
        </Card>
      ))}
    </>
  );
}

function BenefitsTab({ data }: { data: Membership }) {
  return (
    <>
      <NextLevel data={data} />
      {data.tiers.map((tier) => (
        <Card key={tier.code}>
          <Label>{tier.current ? "Your level" : tier.unlocked ? "Unlocked" : "Locked"}</Label>
          <Heading>{tier.name}</Heading>
          <Muted>
            {tier.min_tenure_days || tier.min_lifetime_points || tier.min_activities
              ? `${tier.min_tenure_days} days, ${points(tier.min_lifetime_points)} lifetime, ${tier.min_activities} activities`
              : "Every member starts here"}
          </Muted>
          {tier.benefits.map((line) => (
            <Text key={line} style={{ color: colors.text, fontSize: 16, lineHeight: 24 }}>{`• ${line}`}</Text>
          ))}
        </Card>
      ))}
    </>
  );
}

const PAGE = 25;

function HistoryTab() {
  const [offset, setOffset] = useState(0);
  const { data, error } = useLoad<{ items: HistoryRow[]; more: boolean }>(`/api/v1/rewards/points-history?limit=${PAGE}&offset=${offset}`);
  if (!data) return error ? <ErrorText>{error}</ErrorText> : <SkeletonCard lines={4} />;
  return (
    <>
      <ErrorText>{error}</ErrorText>
      <HistoryList rows={data.items} />
      {offset ? <Button label="Newer" tone="ghost" onPress={() => setOffset(Math.max(0, offset - PAGE))} /> : null}
      {data.more ? <Button label="Older" tone="ghost" onPress={() => setOffset(offset + PAGE)} /> : null}
    </>
  );
}

function HistoryList({ rows }: { rows: HistoryRow[] }) {
  if (!rows.length) return <Muted>No points yet. Finish a mission to earn your first.</Muted>;
  return (
    <Card>
      {rows.map((row) => (
        <View key={row.id} style={{ paddingVertical: 4 }}>
          <Row label={row.description} value={signed(row.points)} />
          <Text style={{ color: colors.muted, fontSize: 14 }}>{`${KINDS[row.kind] || row.kind}, ${day(row.created_at)}. Balance ${points(row.balance_after)}`}</Text>
        </View>
      ))}
    </Card>
  );
}
