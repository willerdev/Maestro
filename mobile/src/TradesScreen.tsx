import { useEffect, useState } from "react";
import { ActivityIndicator, Alert, Text, View } from "react-native";
import { apiJson } from "./api";
import { Button, Card, ErrorText, Field, Grid, Label, Muted, Notice, Screen, SkeletonCard, Title } from "./ui";
import { colors } from "./theme";

type Account = {
  id: string;
  display_name: string;
  connection_method: string;
  status: string;
  broker?: string;
  server?: string;
  account_number?: string;
  balance?: string;
  equity?: string;
  currency?: string;
};

type StepState = "wait" | "run" | "done" | "fail";

type Trade = {
  account_id: string;
  account_name?: string;
  ticket: string;
  symbol: string;
  direction: string;
  lot: string;
  entry: string;
  current_price: string;
  floating_pl: string;
};

type Book = { trades: Trade[]; errors: { account: string; detail: string }[]; synced_at?: string | null };
type Prefs = { phone: string; whatsapp_alerts: boolean; trade_alerts: boolean; whatsapp_ready: boolean };

const MT5 = new Set(["metaapi", "passprop", "local_mt5"]);

function isConnected(account: Account) {
  return MT5.has(account.connection_method) && account.status === "connected";
}

export function TradesScreen({ openCopy }: { openCopy?: () => void }) {
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [book, setBook] = useState<Book | null>(null);
  const [prefs, setPrefs] = useState<Prefs | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [partialTicket, setPartialTicket] = useState("");
  const [partialVolume, setPartialVolume] = useState("");
  const [form, setForm] = useState({ display_name: "", login: "", password: "", server: "", broker: "" });
  const [recover, setRecover] = useState({ login: "", password: "" });
  const [platform, setPlatform] = useState<"mt4" | "mt5" | "">("");
  const [steps, setSteps] = useState<{ save: StepState; create: StepState; status: StepState }>({ save: "wait", create: "wait", status: "wait" });
  const [stepDetail, setStepDetail] = useState("");

  const connected = (accounts || []).filter(isConnected);

  async function loadAccounts() {
    const rows = await apiJson<Account[]>("/api/v1/accounts");
    setAccounts(rows);
    return rows;
  }

  async function loadBook() {
    const body = await apiJson<Book>("/api/v1/trades");
    setBook(body);
  }

  async function loadPrefs() {
    const body = await apiJson<Prefs>("/api/v1/notify/prefs");
    setPrefs(body);
  }

  useEffect(() => {
    let stopped = false;
    async function boot() {
      try {
        const rows = await loadAccounts();
        await loadPrefs().catch(() => undefined);
        if (!stopped && rows.some(isConnected)) await loadBook();
        if (!stopped) setError("");
      } catch (err) {
        if (!stopped) setError(err instanceof Error ? err.message : "Accounts could not be loaded");
      }
    }
    boot();
    const timer = setInterval(() => {
      loadAccounts()
        .then((rows) => (rows.some(isConnected) ? loadBook() : undefined))
        .catch(() => undefined);
    }, 3000);
    return () => {
      stopped = true;
      clearInterval(timer);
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
      setStepDetail(created.connection_status ? `MetaAPI account created. Connection ${created.connection_status}.` : "MetaAPI account created.");
      let connectedNow = false;
      let lastDetail = "Checking connection status and account information.";
      for (let attempt = 0; attempt < 30; attempt += 1) {
        const status = await apiJson<{ ok?: boolean; connection_status?: string; state?: string; detail?: string }>(`/api/v1/accounts/${saved.id}/metaapi-status`, {
          method: "POST",
          timeoutMs: 60000,
        });
        lastDetail = status.detail || `State ${status.state || "unknown"}, connection ${status.connection_status || "unknown"}.`;
        setStepDetail(lastDetail);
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
    return (
      <Screen>
        <Title title="Trades" detail="Connect a MetaTrader account to see trades, profit and loss, equity, and balance." />
        <ErrorText>{error}</ErrorText>
        {message && !busy ? <ErrorText>{message}</ErrorText> : null}
        {!platform ? (
          <Card>
            <Label>Connect a MetaTrader account</Label>
            <Muted>Choose MetaTrader 5 or MetaTrader 4. The next screen asks for the login details.</Muted>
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
            <Button label={busy ? "Connecting…" : `Connect ${platformLabel}`} onPress={connectMt5} disabled={busy} />
            {busy || steps.save !== "wait" ? (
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
        {platform === "mt5" ? (
          <Card>
            <Label>Recover a lost connection</Label>
            <Muted>If MetaAPI already has this MT5 account, enter the account ID and password. Maestro checks MetaAPI, reads the account, and connects it.</Muted>
            <Field label="MT5 account ID" value={recover.login} onChangeText={(login) => setRecover({ ...recover, login })} placeholder="MT5 account ID" keyboardType="number-pad" />
            <Field label="Password" value={recover.password} onChangeText={(password) => setRecover({ ...recover, password })} placeholder="Investor or trading password" secureTextEntry />
            <Button label={busy ? "Recovering…" : "Recover connection"} tone="ghost" onPress={recoverMt5} disabled={busy} />
            {busy ? <Muted>Checking MetaAPI, applying the password, and waiting for the broker connection.</Muted> : null}
          </Card>
        ) : null}
      </Screen>
    );
  }

  return (
    <Screen>
      <Title title="Trades" detail="Open trades, profit and loss, equity, and balance on the connected MetaTrader account." />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>
      {connected.map((account) => {
        const openPl = (book?.trades || [])
          .filter((trade) => trade.account_id === account.id)
          .reduce((sum, trade) => sum + Number(trade.floating_pl || 0), 0);
        const equity = Number(account.equity || 0);
        const balance = equity - openPl;
        return (
          <Card key={account.id}>
            <Label>{account.display_name}</Label>
            <Muted>
              {account.account_number || "MetaTrader"} · {account.server || "server"} · {account.status}
            </Muted>
            <Grid columns={3}>
              <Card style={{ backgroundColor: colors.panelSoft }}>
                <Label>Equity</Label>
                <Text style={{ color: colors.text, fontWeight: "700" }}>{equity.toFixed(2)}</Text>
              </Card>
              <Card style={{ backgroundColor: colors.panelSoft }}>
                <Label>PnL</Label>
                <Text style={{ color: openPl >= 0 ? colors.good : colors.danger, fontWeight: "700" }}>{openPl.toFixed(2)}</Text>
              </Card>
              <Card style={{ backgroundColor: colors.panelSoft }}>
                <Label>Balance</Label>
                <Text style={{ color: colors.text, fontWeight: "700" }}>{balance.toFixed(2)}</Text>
              </Card>
            </Grid>
            <Muted>Balance is equity minus open profit, or equity plus open loss.</Muted>
          </Card>
        );
      })}
      {openCopy ? <Button label="Master and follower setup" tone="ghost" onPress={openCopy} /> : null}
      <Card>
        <Label>WhatsApp alerts</Label>
        <Muted>{prefs?.phone ? `Alerts go to ${prefs.phone}.` : "Save a WhatsApp number in notification setup to receive trade alerts."}</Muted>
        <Button
          label={prefs?.trade_alerts ? "Trade alerts on" : "Enable WhatsApp alerts"}
          tone={prefs?.trade_alerts ? "primary" : "ghost"}
          onPress={toggleAlerts}
          disabled={busy}
        />
      </Card>
      {(book?.errors || []).map((row) => (
        <Muted key={row.account}>
          {row.account}: {row.detail}
        </Muted>
      ))}
      {book == null ? <SkeletonCard lines={4} /> : null}
      <Grid columns={1}>
        {(book?.trades || []).map((trade) => (
          <Card key={`${trade.account_id}-${trade.ticket}`}>
            <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>
              {trade.symbol} {trade.direction} {trade.lot}
            </Text>
            <Muted>
              {trade.account_name || "MT5"} · ticket {trade.ticket}
            </Muted>
            <Grid columns={3}>
              <Card style={{ backgroundColor: colors.panelSoft }}>
                <Label>Entry</Label>
                <Text style={{ color: colors.text, fontWeight: "700" }}>{trade.entry}</Text>
              </Card>
              <Card style={{ backgroundColor: colors.panelSoft }}>
                <Label>Price</Label>
                <Text style={{ color: colors.text, fontWeight: "700" }}>{trade.current_price}</Text>
              </Card>
              <Card style={{ backgroundColor: colors.panelSoft }}>
                <Label>P/L</Label>
                <Text style={{ color: Number(trade.floating_pl) >= 0 ? colors.good : colors.danger, fontWeight: "700" }}>{trade.floating_pl}</Text>
              </Card>
            </Grid>
            <Grid columns={2}>
              <Button label="Close" tone="danger" onPress={() => confirmClose(trade)} disabled={busy} />
              {partialTicket === trade.ticket ? (
                <Button label="Cancel" tone="ghost" onPress={() => setPartialTicket("")} />
              ) : (
                <Button
                  label="Partial"
                  tone="ghost"
                  onPress={() => {
                    setPartialTicket(trade.ticket);
                    setPartialVolume("");
                  }}
                  disabled={busy}
                />
              )}
            </Grid>
            {partialTicket === trade.ticket ? (
              <View style={{ gap: 8 }}>
                <Field label="Partial volume" value={partialVolume} onChangeText={setPartialVolume} placeholder={`Below ${trade.lot}`} keyboardType="decimal-pad" />
                <Button
                  label="Send partial"
                  onPress={() => {
                    const volume = Number(partialVolume);
                    if (!Number.isFinite(volume) || volume <= 0 || volume >= Number(trade.lot)) {
                      setMessage("Enter a partial volume below the open lot.");
                      return;
                    }
                    sendOrder(trade, "partial", partialVolume);
                  }}
                  disabled={busy}
                />
              </View>
            ) : null}
          </Card>
        ))}
      </Grid>
      {book && !(book.trades || []).length ? <Muted>No open trades on the connected MetaTrader account.</Muted> : null}
    </Screen>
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
