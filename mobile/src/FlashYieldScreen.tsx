import { useEffect, useMemo, useRef, useState } from "react";
import { AccessibilityInfo, Alert, Animated, Pressable, Text, View } from "react-native";
import { apiJson, type User } from "./api";
import { Button, Card, ErrorText, Field, Grid, Label, Muted, Notice, Row, Screen, SkeletonCard, Title } from "./ui";
import { colors } from "./theme";

type Open = (route: { name: "wallet" }) => void;

type Position = {
  id: string;
  principal: string;
  status: string;
  current_value: string;
  profit: string;
  early_exit_payout: string;
  progress: string;
  remaining_seconds: number;
  stopping_remaining_seconds?: number;
  stopping_until?: string;
  analysis_remaining_seconds?: number;
  analysis_until?: string;
  term: string;
  phase: string;
  can_stop?: boolean;
  hold_locked?: boolean;
  mine?: boolean;
};

type Tx = {
  id: string;
  kind: string;
  amount: string;
  balance_after: string;
  label: string;
  created_at: string;
};

type Desk = {
  visible?: boolean;
  can_trade?: boolean;
  wallet_usdt?: string;
  min_deposit?: string;
  duration_hours?: number;
  target_multiplier?: string;
  tagline?: string;
  early_exit_rule?: string;
  access?: { reason?: string };
  active?: Position | null;
  transactions?: Tx[];
};

function formatClock(total: number) {
  const s = Math.max(0, Math.floor(total));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  return `${h}h ${String(m).padStart(2, "0")}m ${String(sec).padStart(2, "0")}s`;
}

function txKind(kind: string) {
  if (kind === "deposit" || kind === "transfer") return "Deposit";
  if (kind === "withdraw" || kind === "exit" || kind === "complete") return "Withdraw";
  if (kind === "profit") return "Profit";
  if (kind === "slip") return "Pullback";
  return kind || "Move";
}

function phaseLabel(active: Position | null | undefined, stopping: boolean) {
  if (!active) return "Idle";
  if (stopping) return "Stopping";
  if (active.phase === "weekend") return "Weekend hold";
  if (active.phase === "hold") return "Bank holiday hold";
  if (active.phase === "analysis") return "Analyzing";
  if (active.phase === "fall") return "Softening";
  return "Advancing";
}

export function FlashYieldScreen({ user, open }: { user: User; open: Open }) {
  const [desk, setDesk] = useState<Desk | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [amount, setAmount] = useState("100");
  const [busy, setBusy] = useState(false);
  const [nowTick, setNowTick] = useState(0);
  const [logOpen, setLogOpen] = useState(true);
  const [showAllLog, setShowAllLog] = useState(false);
  const [reduceMotion, setReduceMotion] = useState(false);
  const drift = useRef(new Animated.Value(0)).current;

  async function load() {
    try {
      const body = await apiJson<Desk>("/api/v1/flash-yield");
      setDesk(body);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Flash Yield could not be loaded");
    }
  }

  useEffect(() => {
    load();
    const poll = setInterval(load, 4000);
    const clock = setInterval(() => setNowTick((n) => n + 1), 1000);
    AccessibilityInfo.isReduceMotionEnabled().then(setReduceMotion).catch(() => undefined);
    const sub = AccessibilityInfo.addEventListener("reduceMotionChanged", setReduceMotion);
    return () => {
      clearInterval(poll);
      clearInterval(clock);
      sub.remove();
    };
  }, []);

  useEffect(() => {
    if (reduceMotion) {
      drift.setValue(0);
      return;
    }
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(drift, { toValue: 1, duration: 3500, useNativeDriver: true }),
        Animated.timing(drift, { toValue: 0, duration: 3500, useNativeDriver: true }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [drift, reduceMotion]);

  const active = desk?.active || null;
  const stopping = active?.status === "stopping";
  const holdLocked = Boolean(active?.hold_locked || active?.phase === "hold" || active?.phase === "weekend");
  const canTrade = Boolean(desk?.can_trade);
  const canStop = Boolean(active?.can_stop && canTrade && !holdLocked && !stopping);
  const wallet = Number(desk?.wallet_usdt || 0);
  const minDeposit = Number(desk?.min_deposit || 100);
  const locked = desk != null && desk.visible === false;
  const progressPct = useMemo(() => {
    void nowTick;
    if (!active) return 0;
    return Math.min(100, Math.max(0, Number(active.progress) * 100));
  }, [active, nowTick]);
  const stopCountdown = useMemo(() => {
    void nowTick;
    if (!active || active.status !== "stopping") return 0;
    if (active.stopping_until) {
      return Math.max(0, Math.floor((new Date(active.stopping_until).getTime() - Date.now()) / 1000));
    }
    return Math.max(0, Number(active.stopping_remaining_seconds || 0));
  }, [active, nowTick]);
  const paused = Boolean(active && !stopping && (active.phase === "analysis" || active.phase === "weekend" || active.phase === "hold"));
  const analysisCountdown = useMemo(() => {
    void nowTick;
    if (!paused || !active) return 0;
    if (active.analysis_until) {
      return Math.max(0, Math.floor((new Date(active.analysis_until).getTime() - Date.now()) / 1000));
    }
    return Math.max(0, Number(active.analysis_remaining_seconds || 0));
  }, [paused, active, nowTick]);

  async function topUp() {
    const cash = Number(amount);
    if (!Number.isFinite(cash) || cash < minDeposit) {
      setMessage(`Enter at least ${minDeposit} USDT.`);
      return;
    }
    if (wallet < cash) {
      setMessage("Wallet needs more USDT. Opening Wallet.");
      open({ name: "wallet" });
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      await apiJson("/api/v1/flash-yield/topup", { method: "POST", body: JSON.stringify({ amount }) });
      setMessage(active ? "Top-up added to the live path." : "Path is live.");
      await load();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Top-up failed");
    } finally {
      setBusy(false);
    }
  }

  function requestStop() {
    if (!active) return;
    Alert.alert("Stop Flash Yield", `Stop returns about ${active.early_exit_payout} USDT after a short unwind.`, [
      { text: "Keep running", style: "cancel" },
      {
        text: "Stop",
        style: "destructive",
        onPress: () => {
          setBusy(true);
          apiJson(`/api/v1/flash-yield/${active.id}/exit`, { method: "POST" })
            .then(() => {
              setMessage("Stop requested. The unwind countdown is live.");
              return load();
            })
            .catch((err: Error) => setMessage(err.message))
            .finally(() => setBusy(false));
        },
      },
    ]);
  }

  const waveShift = drift.interpolate({ inputRange: [0, 1], outputRange: [0, active?.phase === "fall" || stopping ? -18 : 18] });

  return (
    <Screen>
      <Title title="Flash Yield" detail={desk?.tagline || "Live path toward 2×. Current value, stop, and top-up stay on this page."} />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>
      {!desk && !error ? (
        <>
          <SkeletonCard lines={4} />
          <SkeletonCard lines={5} />
          <SkeletonCard lines={3} />
        </>
      ) : null}

      {locked ? (
        <Card>
          <Label>Locked</Label>
          <Text style={{ color: colors.text, fontSize: 20, fontWeight: "700" }}>Flash Yield is not on this account yet</Text>
          <Muted>{desk?.access?.reason || user.flash_yield?.reason || "Unlock with wallet USDT or a view grant."}</Muted>
          <Row label="Wallet" value={`${desk?.wallet_usdt || "0.00"} USDT`} />
          <Button label="Open wallet" onPress={() => open({ name: "wallet" })} />
        </Card>
      ) : (
        <>
          <Card>
            <Label>Funding</Label>
            <Text style={{ color: colors.text, fontSize: 22, fontWeight: "700" }}>{active ? "Live path" : "Transfer from wallet"}</Text>
            <View style={{ backgroundColor: colors.panelSoft, borderRadius: 12, padding: 12, gap: 4 }}>
              <Text style={{ color: colors.muted, fontSize: 14 }}>Available</Text>
              <Text style={{ color: colors.text, fontSize: 22, fontWeight: "700" }}>{desk?.wallet_usdt || "0.00"} USDT</Text>
            </View>
            <Muted>
              Minimum {desk?.min_deposit || "100"} USDT · Target {desk?.target_multiplier || "2.00"}× in {desk?.duration_hours || 28} hours
            </Muted>
            {canTrade && !stopping && !holdLocked ? (
              <>
                <Field label="Amount" value={amount} onChangeText={setAmount} placeholder={`${minDeposit}`} keyboardType="decimal-pad" />
                <Grid columns={4}>
                  {[100, 250, 500, 1000].map((n) => (
                    <Pressable
                      key={n}
                      onPress={() => setAmount(String(n))}
                      disabled={wallet < n}
                      accessibilityRole="button"
                      accessibilityLabel={`Use ${n} USDT`}
                      style={{ minHeight: 48, borderRadius: 12, borderWidth: 1, borderColor: amount === String(n) ? colors.accent : colors.line, backgroundColor: colors.panelSoft, alignItems: "center", justifyContent: "center", opacity: wallet < n ? 0.45 : 1 }}
                    >
                      <Text style={{ color: colors.text, fontSize: 16, fontWeight: "700" }}>{n}</Text>
                    </Pressable>
                  ))}
                </Grid>
                <Button label={busy ? "Working…" : "Top up"} onPress={topUp} disabled={busy} />
                {wallet < minDeposit ? <Button label="Deposit USDT" tone="ghost" onPress={() => open({ name: "wallet" })} /> : null}
              </>
            ) : (
              <Muted>{stopping ? "Top-up waits until the unwind finishes." : holdLocked ? "Top-up stays closed while the path is on hold." : "This login can follow the path. Top-up stays with the owner."}</Muted>
            )}
            {stopping ? (
              <>
                <Muted>Stopping. Funds return when the countdown hits zero.</Muted>
                <Text style={{ color: colors.warn, fontSize: 22, fontWeight: "700" }} accessibilityLiveRegion="polite">
                  {formatClock(stopCountdown)}
                </Text>
                <Muted>Est. payout ≈ {active?.early_exit_payout} USDT</Muted>
              </>
            ) : canStop ? (
              <>
                <Muted>{desk?.early_exit_rule || "Stop returns principal plus half of accrued profit after a short unwind."}</Muted>
                <Button label={`Stop · ≈ ${active?.early_exit_payout} USDT`} tone="danger" onPress={requestStop} disabled={busy} />
              </>
            ) : holdLocked ? (
              <Muted>Bank holiday hold. Stop and top-up stay locked until the path resumes.</Muted>
            ) : null}
          </Card>

          <Card>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
              <Label>Live path</Label>
              <Text style={{ color: stopping || active?.phase === "fall" ? colors.warn : colors.good, fontSize: 14, fontWeight: "700" }}>{phaseLabel(active, stopping)}</Text>
            </View>
            <Text style={{ color: colors.text, fontSize: 32, fontWeight: "700" }} accessibilityLiveRegion="polite">
              {active ? active.current_value : "0.00"} USDT
            </Text>
            <Muted>{active?.term || "Waiting for a wallet transfer"}</Muted>
            {paused ? (
              <Text style={{ color: colors.warn, fontSize: 16 }} accessibilityLiveRegion="polite">
                Pause {formatClock(analysisCountdown)}
              </Text>
            ) : null}
            <View
              accessibilityRole="progressbar"
              accessibilityValue={{ min: 0, max: 100, now: Math.round(progressPct) }}
              style={{ height: 10, borderRadius: 8, backgroundColor: colors.twilight, overflow: "hidden" }}
            >
              <View style={{ width: `${progressPct}%`, height: 10, backgroundColor: stopping ? colors.warn : colors.accent }} />
            </View>
            <Grid columns={2}>
              <Card style={{ backgroundColor: colors.panelSoft }}>
                <Label>Principal</Label>
                <Text style={{ color: colors.text, fontSize: 16, fontWeight: "700" }}>{active ? `${active.principal}` : "—"}</Text>
              </Card>
              <Card style={{ backgroundColor: colors.panelSoft }}>
                <Label>Profit</Label>
                <Text style={{ color: Number(active?.profit || 0) >= 0 ? colors.good : colors.danger, fontSize: 16, fontWeight: "700" }}>
                  {active ? `${active.profit}` : "—"}
                </Text>
              </Card>
            </Grid>
            <Row
              label={stopping ? "Stop in" : paused ? "Hold left" : "Time left"}
              value={active ? (stopping ? formatClock(stopCountdown) : paused ? formatClock(analysisCountdown) : formatClock(active.remaining_seconds)) : "—"}
            />
            <View style={{ height: 72, overflow: "hidden", borderRadius: 12, backgroundColor: colors.panelSoft }}>
              <Animated.View
                style={{
                  position: "absolute",
                  right: -20,
                  bottom: -28,
                  width: 140,
                  height: 140,
                  borderRadius: 70,
                  backgroundColor: stopping || active?.phase === "fall" ? "#E0B45A33" : "#979DAC33",
                  transform: [{ translateX: waveShift }, { translateY: waveShift }],
                }}
              />
            </View>
          </Card>

          <Card>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
              <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>Activity log</Text>
              <Button label={logOpen ? "Dismiss" : "Show log"} tone="ghost" onPress={() => setLogOpen((openLog) => !openLog)} block={false} />
            </View>
            {logOpen ? (
              (desk?.transactions || []).length ? (
                <>
                  {(showAllLog ? desk?.transactions || [] : (desk?.transactions || []).slice(0, 10)).map((row) => (
                    <View key={row.id} style={{ borderTopWidth: 1, borderTopColor: colors.line, paddingTop: 8, gap: 2 }}>
                      <Text style={{ color: colors.text, fontSize: 16, fontWeight: "700" }}>
                        {row.kind === "slip" || row.kind === "withdraw" ? "−" : "+"}
                        {row.amount} USDT · {txKind(row.kind)}
                      </Text>
                      <Muted>{row.label}</Muted>
                      <Muted>
                        Balance {row.balance_after}
                        {row.created_at ? ` · ${new Date(row.created_at).toLocaleTimeString()}` : ""}
                      </Muted>
                    </View>
                  ))}
                  {(desk?.transactions || []).length > 10 ? (
                    <Button
                      label={showAllLog ? "Show latest 10" : `Show ${ (desk?.transactions || []).length - 10 } more`}
                      tone="ghost"
                      onPress={() => setShowAllLog((v) => !v)}
                    />
                  ) : null}
                </>
              ) : (
                <Muted>No path activity yet. Top up from the wallet to open the path.</Muted>
              )
            ) : (
              <Muted>Activity log hidden.</Muted>
            )}
          </Card>
        </>
      )}
    </Screen>
  );
}
