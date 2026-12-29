import { useEffect, useRef, useState } from "react";
import { ActivityIndicator, Alert, Animated, AppState, PanResponder, Pressable, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { apiJson } from "./api";
import { readStore, writeStore } from "./storage";
import { Button, Card, ErrorText, Field, Grid, Label, Muted, Notice, Row, Screen, SkeletonCard, Title } from "./ui";
import { colors } from "./theme";
import {
  loadTradesCache,
  peekTradesCache,
  refreshTradesBook,
  refreshTradesLive,
  subscribeTradesCache,
  type CachedAccount,
  type CachedBook,
  type CachedTrade,
} from "./tradesCache";
import { prefetchTradeCharts, TradeChartScreen } from "./TradeChartScreen";

type Account = CachedAccount;

type StepState = "wait" | "run" | "done" | "fail";

type Trade = CachedTrade;
type Book = CachedBook;
type Prefs = { phone: string; whatsapp_alerts: boolean; trade_alerts: boolean; whatsapp_ready: boolean };

const MT5 = new Set(["metaapi", "passprop", "local_mt5"]);
const ACTION_WIDTH = 168;
const SLTP_NOTICE_KEY = "maestro_sltp_notice";

function isConnected(account: Account) {
  return MT5.has(account.connection_method) && account.status === "connected";
}

function waitingDetail(detail: string) {
  const text = detail.toLowerCase();
  if (text.includes("disconnected") || text.includes("not connected to the broker") || text.includes("still connecting")) {
    return "Waiting for the broker connection.";
  }
  if (text.includes("circuit")) return "MetaAPI is busy. Retrying shortly.";
  return detail;
}

function shownError(detail: string) {
  if (detail.toLowerCase().includes("circuit")) return "MetaAPI is busy. Retrying shortly.";
  return detail;
}

function maskLogin(value?: string) {
  const text = String(value || "").trim();
  if (!text) return "MetaTrader";
  if (text.length <= 4) return text;
  return `•••• ${text.slice(-4)}`;
}

export function TradesScreen({ openCopy, active = true }: { openCopy?: () => void; active?: boolean }) {
  const cached = peekTradesCache();
  const [accounts, setAccounts] = useState<Account[] | null>(cached?.accounts || null);
  const [book, setBook] = useState<Book | null>(cached?.book || null);
  const [prefs, setPrefs] = useState<Prefs | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [partialTicket, setPartialTicket] = useState("");
  const [partialVolume, setPartialVolume] = useState("");
  const [form, setForm] = useState({ display_name: "", login: "", password: "", server: "", broker: "" });
  const [recover, setRecover] = useState({ login: "", password: "" });
  const [platform, setPlatform] = useState<"mt4" | "mt5" | "">("");
  const [recoverOpen, setRecoverOpen] = useState(false);
  const [steps, setSteps] = useState<{ save: StepState; create: StepState; status: StepState }>({ save: "wait", create: "wait", status: "wait" });
  const [stepDetail, setStepDetail] = useState("");
  const [revealLogin, setRevealLogin] = useState<Record<string, boolean>>({});
  const [hideSltpNotice, setHideSltpNotice] = useState(false);
  const [chartOpen, setChartOpen] = useState(false);
  const activeRef = useRef(active);
  activeRef.current = active;

  const connected = (accounts || []).filter(isConnected);
  const connectedIds = new Set(connected.map((account) => account.id));

  async function loadAccounts() {
    const rows = await apiJson<Account[]>("/api/v1/accounts");
    setAccounts(rows);
    return rows;
  }

  function applySnapshot(nextAccounts: Account[], nextBook: Book | null) {
    setAccounts(nextAccounts);
    if (nextBook) setBook(nextBook);
  }

  async function loadBook(force = false) {
    const snapshot = force ? await refreshTradesBook(true) : await refreshTradesBook(false);
    if (snapshot) applySnapshot(snapshot.accounts, snapshot.book);
    return snapshot?.book || { trades: [], errors: [] };
  }

  async function loadLive() {
    const snapshot = await refreshTradesLive();
    if (snapshot) applySnapshot(snapshot.accounts, snapshot.book);
    return snapshot?.book || null;
  }

  async function refreshNow() {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const rows = await loadAccounts();
      if (!rows.some(isConnected)) {
        setError("Connect a MetaTrader account before refreshing.");
        return;
      }
      const body = await loadBook(true);
      prefetchTradeCharts(body.trades || []);
      const problem = (body.errors || [])[0];
      if (problem) setError(`${problem.account}: ${shownError(problem.detail)}`);
      else setMessage("Account refreshed from the broker.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "The account could not be refreshed");
    } finally {
      setBusy(false);
    }
  }

  async function loadPrefs() {
    const body = await apiJson<Prefs>("/api/v1/notify/prefs");
    setPrefs(body);
  }

  useEffect(() => {
    let stopped = false;
    const stopCache = subscribeTradesCache((snapshot) => {
      if (!stopped) applySnapshot(snapshot.accounts, snapshot.book);
      if (!stopped) prefetchTradeCharts(snapshot.book?.trades || []);
    });
    async function boot() {
      try {
        const cachedBook = await loadTradesCache();
        if (!stopped && cachedBook) applySnapshot(cachedBook.accounts, cachedBook.book);
        const hidden = await readStore(SLTP_NOTICE_KEY);
        if (!stopped) setHideSltpNotice(hidden === "1");
        const rows = await loadAccounts();
        await loadPrefs().catch(() => undefined);
        if (!stopped && rows.some(isConnected)) {
          const snapshot = await loadBook();
          prefetchTradeCharts(snapshot.trades || []);
        }
        if (!stopped) setError("");
      } catch (err) {
        if (!stopped && !peekTradesCache()) setError(err instanceof Error ? err.message : "Accounts could not be loaded");
      }
    }
    boot();
    const liveTimer = setInterval(() => {
      if (!activeRef.current) return;
      loadLive().catch(() => undefined);
    }, 1000);
    const bookTimer = setInterval(() => {
      loadAccounts()
        .then((rows) => (rows.some(isConnected) ? (activeRef.current ? loadLive() : loadBook()) : undefined))
        .catch(() => undefined);
    }, 4000);
    const appState = AppState.addEventListener("change", (status) => {
      if (status === "active") loadLive().catch(() => undefined);
    });
    return () => {
      stopped = true;
      stopCache();
      clearInterval(liveTimer);
      clearInterval(bookTimer);
      appState.remove();
    };
  }, []);

  async function connectMt5() {
    if (!platform) {
      setMessage("Choose MetaTrader 5 or MetaTrader 4.");
      return;
    }
    if (!form.login.trim() || !form.password || !form.server.trim()) {
      setMessage("Enter the login, password, and server.");
      return;
    }
    setBusy(true);
    setRecoverOpen(false);
    setMessage("");
    setStepDetail("");
    setSteps({ save: "run", create: "wait", status: "wait" });
    try {
      const saved = await apiJson<{ id: string }>("/api/v1/accounts/meta-draft", {
        method: "POST",
        body: JSON.stringify({
          display_name: form.display_name,
          login: form.login.trim(),
          password: form.password,
          server: form.server.trim(),
          broker: form.broker.trim(),
          platform,
        }),
      });
      setSteps({ save: "done", create: "run", status: "wait" });
      setStepDetail("Account details saved.");
      const created = await apiJson<{ state?: string; connection_status?: string }>(`/api/v1/accounts/${saved.id}/metaapi-provision`, {
        method: "POST",
        timeoutMs: 180000,
      });
      setSteps({ save: "done", create: "done", status: "run" });
      setStepDetail(created.connection_status === "CONNECTED" ? "MetaAPI account created. Waiting for account information." : "MetaAPI account created. Waiting for the broker connection.");
      let connectedNow = false;
      let lastDetail = "Checking connection status and account information.";
      for (let attempt = 0; attempt < 30; attempt += 1) {
        const status = await apiJson<{ ok?: boolean; connection_status?: string; state?: string; detail?: string }>(`/api/v1/accounts/${saved.id}/metaapi-status`, {
          method: "POST",
          timeoutMs: 60000,
        });
        lastDetail = status.detail || `State ${status.state || "unknown"}, connection ${status.connection_status || "unknown"}.`;
        setStepDetail(status.ok ? lastDetail : waitingDetail(lastDetail));
        if (status.ok) {
          connectedNow = true;
          break;
        }
        await new Promise((resolve) => setTimeout(resolve, 3000));
      }
      if (!connectedNow) throw new Error(lastDetail);
      setSteps({ save: "done", create: "done", status: "done" });
      setForm({ display_name: "", login: "", password: "", server: "", broker: "" });
      setMessage("MetaTrader connected.");
      const rows = await loadAccounts();
      if (rows.some(isConnected)) await loadBook();
    } catch (err) {
      setSteps((current) => ({
        save: current.save === "run" ? "fail" : current.save,
        create: current.create === "run" ? "fail" : current.create,
        status: current.status === "run" ? "fail" : current.status,
      }));
      setMessage(err instanceof Error ? err.message : "MetaTrader could not be connected");
      await loadAccounts().catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  async function recoverMt5() {
    if (!recover.login.trim() || !recover.password) {
      setMessage("Enter the MT5 account ID and password.");
      return;
    }
    setBusy(true);
    setMessage("Recovering the MetaAPI connection. This can take about a minute.");
    try {
      const created = await apiJson<{ id: string }>("/api/v1/accounts/recover-metaapi", {
        method: "POST",
        timeoutMs: 180000,
        body: JSON.stringify({ login: recover.login.trim(), password: recover.password }),
      });
      await apiJson(`/api/v1/accounts/${created.id}/test-connection`, { method: "POST" }).catch(() => undefined);
      setRecover({ login: "", password: "" });
      setForm({ display_name: "", login: "", password: "", server: "", broker: "" });
      setRecoverOpen(false);
      setMessage("MT5 connection recovered.");
      const rows = await loadAccounts();
      if (rows.some(isConnected)) await loadBook();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "That MT5 connection could not be recovered");
      await loadAccounts().catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  async function sendOrder(trade: Trade, action: "close" | "partial", volume?: string) {
    setBusy(true);
    setMessage("");
    try {
      const result = await apiJson<{ sent: boolean; message: string; decision: string }>(`/api/v1/accounts/${trade.account_id}/orders`, {
        method: "POST",
        body: JSON.stringify(action === "partial" ? { action, ticket: trade.ticket, volume } : { action, ticket: trade.ticket }),
      });
      setMessage(result.sent ? result.message || (action === "close" ? "Trade closed." : "Partial close sent.") : `${result.decision}. ${result.message}`);
      setPartialTicket("");
      setPartialVolume("");
      await loadBook();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "The trade was not updated");
    } finally {
      setBusy(false);
    }
  }

  function confirmClose(trade: Trade) {
    Alert.alert("Close trade", `Close ${trade.symbol} ${trade.direction} ${trade.lot}?`, [
      { text: "Cancel", style: "cancel" },
      { text: "Close", style: "destructive", onPress: () => sendOrder(trade, "close") },
    ]);
  }

  async function toggleAlerts() {
    if (!prefs?.phone) {
      setMessage("Save a WhatsApp number first so trade alerts can be sent.");
      return;
    }
    setBusy(true);
    try {
      const body = await apiJson<Prefs>("/api/v1/notify/prefs", {
        method: "PUT",
        body: JSON.stringify({ trade_alerts: !prefs.trade_alerts, whatsapp_alerts: true }),
      });
      setPrefs(body);
      setMessage(body.trade_alerts ? "WhatsApp trade alerts are on." : "WhatsApp trade alerts are off.");
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Trade alerts could not be updated");
    } finally {
      setBusy(false);
    }
  }

  if (accounts == null && !error) {
    return (
      <Screen>
        <Title title="Trades" />
        <SkeletonCard lines={4} />
        <SkeletonCard lines={3} />
      </Screen>
    );
  }

  if (!connected.length) {
    const platformLabel = platform === "mt4" ? "MetaTrader 4" : "MetaTrader 5";
    const connecting = busy && !recoverOpen;
    return (
      <Screen>
        <HelpTitle
          title="Trades"
          open={helpOpen}
          onToggle={() => setHelpOpen((value) => !value)}
          detail="Connect a MetaTrader account to see trades, profit and loss, equity, and balance. Choose MetaTrader 5 or MetaTrader 4, then enter the login details."
        />
        <ErrorText>{error}</ErrorText>
        {message && !busy ? <ErrorText>{message}</ErrorText> : null}
        {connecting ? (
          <Card>
            <Label>Connection steps</Label>
            <StepRow label="1. Save account details" state={steps.save} />
            <StepRow label="2. Create the MetaAPI account" state={steps.create} />
            <StepRow label="3. Fetch connection status and account information" state={steps.status} />
            {stepDetail ? <Muted>{stepDetail}</Muted> : null}
          </Card>
        ) : !platform ? (
          <Card>
            <Label>Connect a MetaTrader account</Label>
            <Button label="MetaTrader 5" onPress={() => setPlatform("mt5")} />
            <Button label="MetaTrader 4" tone="ghost" onPress={() => setPlatform("mt4")} />
          </Card>
        ) : (
          <>
            <Button label="Choose MT5 or MT4" tone="ghost" onPress={() => setPlatform("")} disabled={busy} />
            <Field label="Alias" value={form.display_name} onChangeText={(display_name) => setForm({ ...form, display_name })} placeholder="Account name" />
            <Field label="Login" value={form.login} onChangeText={(login) => setForm({ ...form, login })} placeholder={`${platformLabel} login`} keyboardType="number-pad" />
            <Field label="Password" value={form.password} onChangeText={(password) => setForm({ ...form, password })} placeholder="Investor or trading password" secureTextEntry />
            <Field label="Server" value={form.server} onChangeText={(server) => setForm({ ...form, server })} placeholder="Broker server" autoCapitalize="none" />
            <Field label="Broker" value={form.broker} onChangeText={(broker) => setForm({ ...form, broker })} placeholder="Broker name" />
            <Button label={`Connect ${platformLabel}`} onPress={connectMt5} disabled={busy} />
            {steps.save !== "wait" ? (
              <Card>
                <Label>Connection steps</Label>
                <StepRow label="1. Save account details" state={steps.save} />
                <StepRow label="2. Create the MetaAPI account" state={steps.create} />
                <StepRow label="3. Fetch connection status and account information" state={steps.status} />
                {stepDetail ? <Muted>{stepDetail}</Muted> : null}
              </Card>
            ) : null}
          </>
        )}
        {platform === "mt5" && !connecting ? (
          recoverOpen ? (
            <Card>
              <Label>Recover a lost connection</Label>
              {helpOpen ? <Muted>If MetaAPI already has this MT5 account, enter the account ID and password. Maestro checks MetaAPI, reads the account, and connects it.</Muted> : null}
              <Field label="MT5 account ID" value={recover.login} onChangeText={(login) => setRecover({ ...recover, login })} placeholder="MT5 account ID" keyboardType="number-pad" />
              <Field label="Password" value={recover.password} onChangeText={(password) => setRecover({ ...recover, password })} placeholder="Investor or trading password" secureTextEntry />
              <Button label={busy ? "Recovering…" : "Recover connection"} tone="ghost" onPress={recoverMt5} disabled={busy} />
              {busy ? <Muted>Checking MetaAPI, applying the password, and waiting for the broker connection.</Muted> : null}
              <Button label="Cancel recovery" tone="ghost" onPress={() => setRecoverOpen(false)} disabled={busy} />
            </Card>
          ) : (
            <Button label="Start recovery" tone="ghost" onPress={() => setRecoverOpen(true)} disabled={busy} />
          )
        ) : null}
      </Screen>
    );
  }

  const trades = (book?.trades || []).filter((trade) => connectedIds.has(trade.account_id));
  const errors = (book?.errors || []).filter((row) => !row.account_id || connectedIds.has(row.account_id));

  if (chartOpen) {
    return <TradeChartScreen trades={trades} onClose={() => setChartOpen(false)} />;
  }

  return (
    <Screen>
      <HelpTitle
        title="Trades"
        open={helpOpen}
        onToggle={() => setHelpOpen((value) => !value)}
        onRefresh={refreshNow}
        onChart={() => setChartOpen(true)}
        refreshing={busy}
        detail="Open trades, profit and loss, equity, and balance on the connected MetaTrader account. Tap the refresh icon to read the broker again. Tap the chart icon to open the current pair with stop loss and take profit. Tap a trade to see more details. Slide a trade left to close it or close part of it. Tap the account number to show or hide it."
      />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>
      {book?.synced_at ? <Muted>Live · last broker refresh {new Date(book.synced_at).toLocaleString()}</Muted> : <Muted>Waiting for the first broker refresh.</Muted>}
      {connected.map((account) => {
        const openPl = trades.filter((trade) => trade.account_id === account.id).reduce((sum, trade) => sum + Number(trade.floating_pl || 0), 0);
        const equity = Number(account.equity || 0);
        const balance = Number(account.balance || 0);
        const zeroBook = equity === 0 && balance === 0;
        const shownLogin = revealLogin[account.id] ? account.account_number || "MetaTrader" : maskLogin(account.account_number);
        return (
          <Card key={account.id}>
            <Label>{account.display_name}</Label>
            <Pressable
              onPress={() => setRevealLogin((current) => ({ ...current, [account.id]: !current[account.id] }))}
              accessibilityRole="button"
              accessibilityLabel={revealLogin[account.id] ? "Hide account number" : "Show account number"}
              hitSlop={8}
            >
              <Text style={{ color: colors.muted, fontSize: 16, lineHeight: 24 }}>
                {shownLogin} · {account.server || "server"} ·{" "}
                <Text style={{ color: account.status === "connected" ? colors.good : colors.muted, fontWeight: "700" }}>{account.status}</Text>
              </Text>
            </Pressable>
            <Grid columns={3}>
              <View style={{ backgroundColor: colors.panelSoft, borderRadius: 12, borderWidth: 1, borderColor: colors.primary, padding: 10, gap: 4 }}>
                <Label>Equity</Label>
                <Text style={{ color: colors.primary, fontWeight: "800", fontSize: 16 }}>{equity.toFixed(2)}</Text>
              </View>
              <View
                style={{
                  backgroundColor: openPl >= 0 ? "#16382F" : "#3A1C28",
                  borderRadius: 12,
                  borderWidth: 1,
                  borderColor: openPl >= 0 ? colors.good : colors.danger,
                  padding: 10,
                  gap: 4,
                }}
              >
                <Label>PnL</Label>
                <Text style={{ color: openPl >= 0 ? colors.good : colors.danger, fontWeight: "800", fontSize: 16 }}>{openPl.toFixed(2)}</Text>
              </View>
              <View style={{ backgroundColor: colors.panelSoft, borderRadius: 12, borderWidth: 1, borderColor: colors.line, padding: 10, gap: 4 }}>
                <Label>Balance</Label>
                <Text style={{ color: colors.text, fontWeight: "800", fontSize: 16 }}>{balance.toFixed(2)}</Text>
              </View>
            </Grid>
            {account.sync_error ? <ErrorText>{shownError(account.sync_error)}</ErrorText> : null}
            {zeroBook ? (
              <Muted>
                The broker snapshot is 0.00. Tap the refresh icon. If it stays 0, check that the deposit is on this MT5 login and that MetaAPI is paid and connected.
              </Muted>
            ) : null}
          </Card>
        );
      })}
      {openCopy ? <Button label="Master and follower setup" tone="ghost" onPress={openCopy} /> : null}
      {hideSltpNotice ? null : (
        <Card>
          <View style={{ flexDirection: "row", alignItems: "flex-start", gap: 8 }}>
            <View style={{ flex: 1, gap: 6 }}>
              <Label>Stop loss and take profit notices</Label>
              <Muted>The phone sends a notice when a trade closes at stop loss or take profit.</Muted>
            </View>
            <Pressable
              onPress={() => {
                setHideSltpNotice(true);
                writeStore(SLTP_NOTICE_KEY, "1").catch(() => undefined);
              }}
              accessibilityRole="button"
              accessibilityLabel="Dismiss stop loss and take profit notices"
              hitSlop={8}
              style={{ minWidth: 48, minHeight: 48, alignItems: "center", justifyContent: "center" }}
            >
              <Ionicons name="close" size={22} color={colors.muted} />
            </Pressable>
          </View>
        </Card>
      )}
      {prefs && !prefs.trade_alerts ? (
        <Card>
          <Label>WhatsApp alerts</Label>
          {helpOpen ? <Muted>{prefs.phone ? `Alerts go to ${prefs.phone}.` : "Save a WhatsApp number in notification setup to receive trade alerts."}</Muted> : null}
          <Button label="Enable WhatsApp alerts" tone="ghost" onPress={toggleAlerts} disabled={busy} />
        </Card>
      ) : null}
      {errors.map((row) => (
        <ErrorText key={row.account_id || row.account}>
          {row.account}: {shownError(row.detail)}
        </ErrorText>
      ))}
      {book == null ? <SkeletonCard lines={4} /> : null}
      <View style={{ gap: 8 }}>
        {trades.map((trade) => (
          <TradeRow
            key={`${trade.account_id}-${trade.ticket}`}
            trade={trade}
            busy={busy}
            partialOpen={partialTicket === trade.ticket}
            partialVolume={partialVolume}
            onPartialVolume={setPartialVolume}
            onClose={() => confirmClose(trade)}
            onPartial={() => {
              setPartialTicket(trade.ticket);
              setPartialVolume("");
            }}
            onCancelPartial={() => setPartialTicket("")}
            onSendPartial={() => {
              const volume = Number(partialVolume);
              if (!Number.isFinite(volume) || volume <= 0 || volume >= Number(trade.lot)) {
                setMessage("Enter a partial volume below the open lot.");
                return;
              }
              sendOrder(trade, "partial", partialVolume);
            }}
          />
        ))}
      </View>
      {trades.length ? <Muted>Swipe a trade left to close it or close part of it.</Muted> : null}
      {book && !trades.length ? <Muted>No open trades on the connected MetaTrader account.</Muted> : null}
    </Screen>
  );
}

function HelpTitle({
  title,
  detail,
  open,
  onToggle,
  onRefresh,
  onChart,
  refreshing,
}: {
  title: string;
  detail: string;
  open: boolean;
  onToggle: () => void;
  onRefresh?: () => void;
  onChart?: () => void;
  refreshing?: boolean;
}) {
  return (
    <View style={{ gap: 6 }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
        <View style={{ flex: 1 }}>
          <Title title={title} />
        </View>
        {onChart ? (
          <Pressable
            onPress={onChart}
            accessibilityRole="button"
            accessibilityLabel="Open chart"
            hitSlop={8}
            style={{ minWidth: 48, minHeight: 48, alignItems: "center", justifyContent: "center" }}
          >
            <Ionicons name="bar-chart-outline" size={26} color={colors.primary} />
          </Pressable>
        ) : null}
        {onRefresh ? (
          <Pressable
            onPress={onRefresh}
            disabled={refreshing}
            accessibilityRole="button"
            accessibilityLabel="Refresh account"
            hitSlop={8}
            style={{ minWidth: 48, minHeight: 48, alignItems: "center", justifyContent: "center" }}
          >
            {refreshing ? <ActivityIndicator color={colors.primary} /> : <Ionicons name="refresh" size={26} color={colors.primary} />}
          </Pressable>
        ) : null}
        <Pressable
          onPress={onToggle}
          accessibilityRole="button"
          accessibilityLabel={open ? "Hide details" : "Show details"}
          hitSlop={8}
          style={{ minWidth: 48, minHeight: 48, alignItems: "center", justifyContent: "center" }}
        >
          <Ionicons name={open ? "help-circle" : "help-circle-outline"} size={26} color={colors.primary} />
        </Pressable>
      </View>
      {open ? <Muted>{detail}</Muted> : null}
    </View>
  );
}

function TradeRow({
  trade,
  busy,
  partialOpen,
  partialVolume,
  onPartialVolume,
  onClose,
  onPartial,
  onCancelPartial,
  onSendPartial,
}: {
  trade: Trade;
  busy: boolean;
  partialOpen: boolean;
  partialVolume: string;
  onPartialVolume: (value: string) => void;
  onClose: () => void;
  onPartial: () => void;
  onCancelPartial: () => void;
  onSendPartial: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const translate = useRef(new Animated.Value(0)).current;
  const opened = useRef(false);
  const swiped = useRef(false);
  const profit = Number(trade.floating_pl || 0);
  const side = trade.direction.toLowerCase();

  function settle(next: boolean) {
    opened.current = next;
    Animated.spring(translate, { toValue: next ? -ACTION_WIDTH : 0, useNativeDriver: true, bounciness: 0 }).start();
  }

  const pan = useRef(
    PanResponder.create({
      onMoveShouldSetPanResponder: (_, gesture) => Math.abs(gesture.dx) > 8 && Math.abs(gesture.dx) > Math.abs(gesture.dy),
      onPanResponderGrant: () => {
        swiped.current = false;
      },
      onPanResponderMove: (_, gesture) => {
        swiped.current = true;
        const base = opened.current ? -ACTION_WIDTH : 0;
        translate.setValue(Math.max(-ACTION_WIDTH, Math.min(0, base + gesture.dx)));
      },
      onPanResponderRelease: (_, gesture) => {
        settle(gesture.dx < -36 || (opened.current && gesture.dx < 36));
      },
      onPanResponderTerminate: () => {
        settle(opened.current);
      },
    }),
  ).current;

  return (
    <View style={{ gap: 8 }}>
      <View style={{ overflow: "hidden", borderRadius: 14, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.surfaceContainer }}>
        <View style={{ position: "absolute", right: 0, top: 0, bottom: 0, width: ACTION_WIDTH, flexDirection: "row" }}>
          <Pressable
            onPress={onClose}
            disabled={busy}
            accessibilityRole="button"
            accessibilityLabel={`Close ${trade.symbol}`}
            style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: colors.primary }}
          >
            <Text style={{ color: colors.onPrimary, fontWeight: "700" }}>Close</Text>
          </Pressable>
          <Pressable
            onPress={partialOpen ? onCancelPartial : onPartial}
            disabled={busy}
            accessibilityRole="button"
            accessibilityLabel={partialOpen ? "Cancel partial close" : `Partial close ${trade.symbol}`}
            style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: colors.slateGrey }}
          >
            <Text style={{ color: colors.text, fontWeight: "700" }}>{partialOpen ? "Cancel" : "Partial"}</Text>
          </Pressable>
        </View>
        <Animated.View style={{ transform: [{ translateX: translate }], backgroundColor: colors.surfaceContainer }} {...pan.panHandlers}>
          <Pressable
            onPress={() => {
              if (swiped.current) {
                swiped.current = false;
                return;
              }
              setExpanded((value) => !value);
            }}
            accessibilityRole="button"
            accessibilityLabel={`${trade.symbol} ${trade.direction} ${trade.lot}`}
          >
            <View style={{ paddingHorizontal: 14, paddingVertical: 12, gap: 4 }}>
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "flex-start" }}>
                <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>{trade.symbol}</Text>
                <Text style={{ color: profit >= 0 ? colors.good : colors.danger, fontSize: 18, fontWeight: "700" }}>{profit.toFixed(2)}</Text>
              </View>
              <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                <Text style={{ color: side === "sell" ? colors.danger : colors.primary, fontWeight: "700" }}>
                  {side} {trade.lot}
                </Text>
                <Muted>{trade.duration || ""}</Muted>
              </View>
              <Text style={{ color: colors.onSurfaceVariant }}>
                {trade.entry} → {trade.current_price}
              </Text>
            </View>
            {expanded ? (
              <View style={{ paddingHorizontal: 14, paddingBottom: 12, gap: 2 }}>
                <Row label="Ticket" value={trade.ticket} />
                <Row label="Account" value={trade.account_name || "MetaTrader"} />
                <Row label="Stop loss" value={trade.stop_loss || "—"} />
                <Row label="Take profit" value={trade.take_profit || "—"} />
                <Row label="Swap" value={trade.swap || "0.00"} />
                <Row label="Commission" value={trade.commission || "0.00"} />
                {trade.strategy ? <Row label="Comment" value={trade.strategy} /> : null}
              </View>
            ) : null}
          </Pressable>
        </Animated.View>
      </View>
      {partialOpen ? (
        <Card>
          <Field label="Partial volume" value={partialVolume} onChangeText={onPartialVolume} placeholder={`Below ${trade.lot}`} keyboardType="decimal-pad" />
          <Button label="Send partial" onPress={onSendPartial} disabled={busy} />
        </Card>
      ) : null}
    </View>
  );
}

function StepRow({ label, state }: { label: string; state: StepState }) {
  const text = state === "done" ? "Done" : state === "run" ? "Working" : state === "fail" ? "Stopped" : "Waiting";
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
      {state === "run" ? <ActivityIndicator color={colors.accent} /> : null}
      <Text style={{ color: colors.text, flex: 1 }}>{label}</Text>
      <Muted>{text}</Muted>
    </View>
  );
}
