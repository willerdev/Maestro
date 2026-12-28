import { useCallback, useEffect, useState } from "react";
import { Text, View } from "react-native";
import Svg, { Circle } from "react-native-svg";
import { apiJson } from "./api";
import { Button, Card, ErrorText, Field, Grid, Label, Muted, Notice, Row, Screen, Title } from "./ui";
import { colors } from "./theme";

export const POCKET_REFRESH_MS = 30000;

type Bot = {
  active?: boolean;
  strategy?: string;
  asset?: string;
  ma_period?: number;
  expiry_seconds?: number;
  base_stake?: string;
  current_stake?: string;
  recovery?: string;
  multiplier?: string;
  gale_limit?: number;
  gale_step?: number;
  soros_step?: number;
  status?: string;
  last_signal?: string;
  last_close?: string;
  last_ma?: string;
  last_side?: string;
  last_result?: string;
  last_profit?: string;
  open_ticket?: string;
  refresh_seconds?: number;
};

type Account = {
  display_name?: string;
  status?: string;
  sync_error?: string;
  pocket?: { mode?: string; demo_balance?: string; real_balance?: string };
  balance?: string;
  currency?: string;
};

type Position = {
  id?: string;
  ticket?: string;
  symbol?: string;
  side?: string;
  direction?: string;
  profit?: string;
  floating_pl?: string;
};

function statusLabel(status: string) {
  if (status === "waiting") return "Waiting for candle close";
  if (status === "in_trade") return "In trade";
  if (status === "recovering") return "Recovering";
  return "Idle";
}

function RefreshRing({ remainMs, totalMs }: { remainMs: number; totalMs: number }) {
  const size = 28;
  const stroke = 3;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const progress = Math.max(0, Math.min(1, remainMs / totalMs));
  const seconds = Math.max(0, Math.ceil(remainMs / 1000));
  return (
    <View
      accessibilityLabel={`Refreshing in ${seconds} seconds`}
      style={{ width: size, height: size, alignItems: "center", justifyContent: "center" }}
    >
      <Svg width={size} height={size} style={{ position: "absolute" }}>
        <Circle cx={size / 2} cy={size / 2} r={radius} stroke={colors.outline} strokeWidth={stroke} fill="none" />
        <Circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          stroke={colors.onSurface}
          strokeWidth={stroke}
          fill="none"
          strokeDasharray={`${circumference} ${circumference}`}
          strokeDashoffset={circumference * (1 - progress)}
          strokeLinecap="round"
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
      </Svg>
      <Text style={{ color: colors.onSurface, fontSize: 10, fontWeight: "700" }}>{seconds}</Text>
    </View>
  );
}

export function PocketBotScreen({
  accountId,
  onResignIn,
}: {
  accountId: string;
  onResignIn: () => void;
}) {
  const [account, setAccount] = useState<Account | null>(null);
  const [bot, setBot] = useState<Bot | null>(null);
  const [positions, setPositions] = useState<Position[]>([]);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [remainMs, setRemainMs] = useState(POCKET_REFRESH_MS);
  const [asset, setAsset] = useState("EURUSD");
  const [maPeriod, setMaPeriod] = useState("20");
  const [stake, setStake] = useState("1");
  const [expiry, setExpiry] = useState("60");
  const [recovery, setRecovery] = useState<"off" | "martingale" | "soros">("off");
  const [multiplier, setMultiplier] = useState("2");
  const [gales, setGales] = useState("3");

  const load = useCallback(async () => {
    try {
      const [nextAccount, nextBot, nextPositions] = await Promise.all([
        apiJson<Account>(`/api/v1/accounts/${accountId}?sync=1`),
        apiJson<Bot>(`/api/v1/accounts/${accountId}/pocketoption/bot`),
        apiJson<Position[]>(`/api/v1/accounts/${accountId}/positions`),
      ]);
      setAccount(nextAccount);
      setBot(nextBot);
      setPositions(Array.isArray(nextPositions) ? nextPositions : []);
      setError("");
      if (!nextBot.active) {
        setAsset(nextBot.asset || "EURUSD");
        setMaPeriod(String(nextBot.ma_period || 20));
        setStake(nextBot.base_stake || "1");
        setExpiry(String(nextBot.expiry_seconds || 60));
        setRecovery((nextBot.recovery as "off" | "martingale" | "soros") || "off");
        setMultiplier(nextBot.multiplier || "2");
        setGales(String(nextBot.gale_limit || 3));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Pocket Option could not refresh");
    }
  }, [accountId]);

  useEffect(() => {
    void load();
    setRemainMs(POCKET_REFRESH_MS);
    const started = Date.now();
    const tick = setInterval(() => {
      const left = POCKET_REFRESH_MS - ((Date.now() - started) % POCKET_REFRESH_MS);
      setRemainMs(left);
      if (left > POCKET_REFRESH_MS - 250) void load();
    }, 250);
    return () => clearInterval(tick);
  }, [load]);

  const pocket = account?.pocket || {};
  const connected = String(account?.status || "").toLowerCase() === "connected";
  const active = Boolean(bot?.active);
  const settings = {
    asset,
    ma_period: Number(maPeriod) || 20,
    expiry_seconds: Number(expiry) || 60,
    base_stake: stake,
    recovery,
    multiplier,
    gale_limit: Number(gales) || 3,
  };

  async function switchBook(mode: "demo" | "real") {
    setBusy(true);
    setMessage("");
    try {
      await apiJson(`/api/v1/accounts/${accountId}/pocketoption/mode`, { method: "POST", body: JSON.stringify({ mode }) });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The book did not switch");
    } finally {
      setBusy(false);
    }
  }

  async function activate() {
    setBusy(true);
    setError("");
    try {
      const next = await apiJson<Bot>(`/api/v1/accounts/${accountId}/pocketoption/bot/activate`, {
        method: "POST",
        body: JSON.stringify(settings),
      });
      setBot(next);
      setMessage("Strategy activated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "The strategy did not start");
    } finally {
      setBusy(false);
    }
  }

  async function stop() {
    setBusy(true);
    setError("");
    try {
      const next = await apiJson<Bot>(`/api/v1/accounts/${accountId}/pocketoption/bot/stop`, { method: "POST" });
      setBot(next);
      setMessage("Strategy stopped.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "The strategy did not stop");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
        <View style={{ flex: 1 }}>
          <Title title="Pocket Option" detail="Strategy trades only. The book refreshes every 30 seconds." />
        </View>
        <RefreshRing remainMs={remainMs} totalMs={POCKET_REFRESH_MS} />
      </View>
      <ErrorText>{error || account?.sync_error}</ErrorText>
      <Notice>{message}</Notice>
      <Card>
        <Label>Connection</Label>
        <Text style={{ color: colors.onSurface, fontSize: 22, fontWeight: "700" }}>{connected ? "Connected" : "Reconnect"}</Text>
        <Muted>
          {pocket.mode === "real" ? "Real" : "Demo"}
          {" · "}
          {pocket.mode === "real" ? pocket.real_balance || account?.balance || "—" : pocket.demo_balance || account?.balance || "—"}{" "}
          {account?.currency || "USD"}
        </Muted>
        <Grid columns={2}>
          <Button label={pocket.mode === "demo" ? "Demo" : "Use Demo"} tone={pocket.mode === "demo" ? "primary" : "ghost"} onPress={() => switchBook("demo")} disabled={busy || active} />
          <Button label={pocket.mode === "real" ? "Real" : "Use Real"} tone={pocket.mode === "real" ? "primary" : "ghost"} onPress={() => switchBook("real")} disabled={busy || active} />
        </Grid>
        <Button label="Sign in again" tone="ghost" onPress={onResignIn} />
      </Card>

      <Card>
        <Label>Strategy</Label>
        <Text style={{ color: colors.onSurface, fontSize: 20, fontWeight: "700" }}>Moving average</Text>
        <Muted>Buy when the candle closes above the average. Sell when it closes below.</Muted>
        <Row label="Status" value={statusLabel(String(bot?.status || "idle"))} />
        <Row label="Last signal" value={bot?.last_signal ? `${bot.asset || asset} · close ${bot.last_close || "—"} · MA ${bot.last_ma || "—"} · ${bot.last_signal === "buy" ? "Buy" : "Sell"}` : "—"} />
        <Row label="Stake" value={`${bot?.current_stake || stake} USD`} />
        <Row label="Last result" value={bot?.last_result ? `${bot.last_result}${bot.last_profit ? ` · ${bot.last_profit}` : ""}` : "—"} />
      </Card>

      {active ? null : (
        <Card>
          <Label>Settings</Label>
          <Field label="Asset" value={asset} onChangeText={setAsset} placeholder="EURUSD" autoCapitalize="characters" />
          <Field label="Moving average" value={maPeriod} onChangeText={setMaPeriod} placeholder="20" keyboardType="number-pad" />
          <Field label="Base stake" value={stake} onChangeText={setStake} placeholder="1" keyboardType="decimal-pad" />
          <Label>Expiry</Label>
          <Grid columns={2}>
            {[
              ["60", "1 min"],
              ["120", "2 min"],
              ["180", "3 min"],
              ["300", "5 min"],
            ].map(([value, label]) => (
              <Button key={value} label={expiry === value ? `${label} selected` : label} tone={expiry === value ? "primary" : "ghost"} onPress={() => setExpiry(value)} />
            ))}
          </Grid>
          <Label>Recovery</Label>
          <Grid columns={3}>
            {(
              [
                ["off", "Off"],
                ["martingale", "Martingale"],
                ["soros", "Soros"],
              ] as const
            ).map(([value, label]) => (
              <Button key={value} label={recovery === value ? `${label} on` : label} tone={recovery === value ? "primary" : "ghost"} onPress={() => setRecovery(value)} />
            ))}
          </Grid>
          {recovery === "martingale" ? (
            <>
              <Field label="Multiply by" value={multiplier} onChangeText={setMultiplier} placeholder="2" keyboardType="decimal-pad" />
              <Field label="Gales" value={gales} onChangeText={setGales} placeholder="3" keyboardType="number-pad" />
            </>
          ) : null}
          {recovery === "soros" ? <Field label="Soros levels" value={gales} onChangeText={setGales} placeholder="3" keyboardType="number-pad" /> : null}
        </Card>
      )}

      {active ? (
        <Button label={busy ? "Stopping…" : "Stop"} tone="stop" onPress={stop} disabled={busy} />
      ) : (
        <Button label={busy ? "Starting…" : "Activate"} tone="white" onPress={activate} disabled={busy || !connected} />
      )}

      <Label>Open trade</Label>
      {positions.length ? (
        positions.map((row, index) => (
          <Card key={String(row.id || row.ticket || index)}>
            <Text style={{ color: colors.onSurface, fontWeight: "700" }}>
              {row.symbol || "—"} · {row.side || row.direction || "—"}
            </Text>
            <Muted>{row.profit || row.floating_pl || "0"}</Muted>
          </Card>
        ))
      ) : (
        <Muted>No open trade.</Muted>
      )}
    </Screen>
  );
}
