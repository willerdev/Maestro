import { useEffect, useState } from "react";
import { Alert, Pressable, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import * as Clipboard from "expo-clipboard";
import QRCode from "react-native-qrcode-svg";
import { apiJson, apiText, flashYieldVisible, isSystemAdmin, type User } from "./api";
import { Button, Card, DataBlock, ErrorText, Field, Label, Muted, Notice, Row, Screen, Spinner, Title, textOf } from "./ui";
import { colors } from "./theme";
import { FlashYieldScreen } from "./FlashYieldScreen";
import { NotifyScreen } from "./NotifyScreen";
import { TradesScreen } from "./TradesScreen";

export type DeskRoute =
  | { name: "dashboard" }
  | { name: "accounts" }
  | { name: "account"; id: string }
  | { name: "rules"; id: string }
  | { name: "newAccount" }
  | { name: "trades" }
  | { name: "journal" }
  | { name: "funds" }
  | { name: "fund"; id: string }
  | { name: "wallet" }
  | { name: "alerts" }
  | { name: "reports" }
  | { name: "contracts" }
  | { name: "flash" }
  | { name: "notify" }
  | { name: "passprops" }
  | { name: "passprop"; id: string }
  | { name: "coin" }
  | { name: "coinPage"; page: string }
  | { name: "webhooks" }
  | { name: "payments" }
  | { name: "telegram" }
  | { name: "users" }
  | { name: "withdrawals" }
  | { name: "settings" }
  | { name: "recovery" }
  | { name: "audit" }
  | { name: "applications" }
  | { name: "setup" }
  | { name: "assets" }
  | { name: "riskEngine" }
  | { name: "mining" }
  | { name: "riskRules" }
  | { name: "investor" }
  | { name: "trader" }
  | { name: "pending" }
  | { name: "more" };

type Open = (route: DeskRoute) => void;

function useRemote<T>(path: string, refreshMs = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  function load() {
    return apiJson<T>(path)
      .then((body) => {
        setData(body);
        setError("");
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }
  useEffect(() => {
    setLoading(true);
    load();
    if (!refreshMs) return;
    const timer = setInterval(load, refreshMs);
    return () => clearInterval(timer);
  }, [path]);
  return { data, error, loading, load, setData };
}

export function DeskScreen({ route, user, open, signOut }: { route: DeskRoute; user: User; open: Open; signOut: () => void }) {
  if (route.name === "dashboard") return <Dashboard open={open} />;
  if (route.name === "accounts") return <Accounts open={open} />;
  if (route.name === "account") return <AccountDetail id={route.id} open={open} />;
  if (route.name === "rules") return <Rules id={route.id} />;
  if (route.name === "newAccount") return <NewAccount user={user} open={open} />;
  if (route.name === "trades") return <TradesScreen />;
  if (route.name === "journal") return <Journal />;
  if (route.name === "funds") return <Funds open={open} />;
  if (route.name === "fund") return <Remote title="Fund" path={`/api/v1/funds/${route.id}`} />;
  if (route.name === "wallet") return <Wallet />;
  if (route.name === "alerts") return <Alerts />;
  if (route.name === "reports") return <Reports />;
  if (route.name === "contracts") return <Contracts />;
  if (route.name === "flash") return <FlashYieldScreen user={user} open={() => open({ name: "wallet" })} />;
  if (route.name === "notify") return <NotifyScreen />;
  if (route.name === "passprops") return <PassProps open={open} />;
  if (route.name === "passprop") return <PassProp id={route.id} />;
  if (route.name === "coin") return <CoinHome open={open} />;
  if (route.name === "coinPage") return <CoinPage page={route.page} />;
  if (route.name === "webhooks") return <Webhooks open={open} />;
  if (route.name === "payments") return <Payments />;
  if (route.name === "telegram") return <Telegram />;
  if (route.name === "users") return <Users user={user} />;
  if (route.name === "withdrawals") return <Withdrawals />;
  if (route.name === "settings") return <Settings user={user} />;
  if (route.name === "recovery") return <RecoveryAdmin />;
  if (route.name === "audit") return <Remote title="Audit logs" path="/api/v1/audit-logs" />;
  if (route.name === "applications") return <Applications />;
  if (route.name === "setup") return <Setup open={open} />;
  if (route.name === "assets") return <Wallet />;
  if (route.name === "riskEngine") return <Remote title="Risk engine" path="/api/v1/risk-decisions" />;
  if (route.name === "mining") return <CoinPage page="mine" />;
  if (route.name === "riskRules") return <Accounts open={open} rules />;
  if (route.name === "investor") return <Investor />;
  if (route.name === "trader") return <Trader />;
  if (route.name === "pending") return <Pending open={open} />;
  return <More user={user} open={open} signOut={signOut} />;
}

function Remote({ title, path }: { title: string; path: string }) {
  const remote = useRemote<unknown>(path);
  return (
    <Screen>
      <Title title={title} />
      <Button label="Refresh" tone="ghost" onPress={() => remote.load()} />
      <ErrorText>{remote.error}</ErrorText>
      {remote.loading ? <Spinner /> : <DataBlock value={remote.data} />}
    </Screen>
  );
}

function Dashboard({ open }: { open: Open }) {
  const summary = useRemote<Record<string, string | number>>("/api/v1/dashboard/summary");
  const operating = useRemote<Record<string, unknown>>("/api/v1/operating-status");
  const funds = useRemote<{ id: string; name: string; aum: string; base_currency: string }[]>("/api/v1/funds");
  const prefs = useRemote<{ phone?: string; whatsapp_ready?: boolean }>("/api/v1/notify/prefs");
  const telegram = useRemote<{ connected?: boolean }>("/api/v1/telegram/notify");
  const needsNotice = Boolean(prefs.data && telegram.data && !prefs.data.phone && !telegram.data.connected);
  const tiles: [string, string][] = [
    ["total_equity", "Book equity"],
    ["total_balance", "Cash balance"],
    ["today_pl", "Today P/L"],
    ["current_drawdown", "Drawdown %"],
    ["total_accounts", "Accounts"],
    ["open_positions", "Open positions"],
    ["trades_today", "Trades today"],
    ["risk_violations", "Open violations"],
  ];
  return (
    <Screen>
      <Title title="Dashboard" detail="Live book from the Render desk API." />
      <ErrorText>{summary.error || operating.error}</ErrorText>
      {needsNotice ? (
        <Card>
          <Label>Notifications</Label>
          <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>Set up WhatsApp or Telegram</Text>
          <Muted>Add a WhatsApp number or connect Telegram so deposit and trade notices can reach you.</Muted>
          <Button label="Set up notifications" onPress={() => open({ name: "notify" })} />
        </Card>
      ) : null}
      {summary.loading ? <Spinner /> : null}
      {operating.data ? (
        <Card>
          <Row label="Operating" value={operating.data.allowed ? "Allowed" : textOf(operating.data.reason || "Blocked")} />
          <Row label="Licensed" value={textOf(operating.data.licensed)} />
          <Row label="Funded" value={textOf(operating.data.funded)} />
        </Card>
      ) : null}
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
        {tiles.map(([key, label]) => (
          <Card key={key}>
            <Label>{label}</Label>
            <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>{textOf(summary.data?.[key])}</Text>
          </Card>
        ))}
      </View>
      {(funds.data || []).map((fund) => (
        <Pressable key={fund.id} onPress={() => open({ name: "fund", id: fund.id })} accessibilityRole="button" accessibilityLabel={fund.name} style={{ minHeight: 48 }}>
          <Card>
            <Text style={{ color: colors.text, fontWeight: "700" }}>{fund.name}</Text>
            <Muted>
              {fund.aum} {fund.base_currency}
            </Muted>
          </Card>
        </Pressable>
      ))}
      <Button label="Add account" onPress={() => open({ name: "newAccount" })} />
    </Screen>
  );
}

function Accounts({ open, rules }: { open: Open; rules?: boolean }) {
  const remote = useRemote<Record<string, string>[]>("/api/v1/accounts");
  return (
    <Screen>
      <Title title={rules ? "Risk rules" : "Accounts"} detail="Open an account to trade, pause risk blocks, or edit rules." />
      <Button label="Add account" onPress={() => open({ name: "newAccount" })} />
      <ErrorText>{remote.error}</ErrorText>
      {remote.loading ? <Spinner /> : null}
      {(remote.data || []).map((row) => (
        <Pressable key={row.id} onPress={() => open(rules ? { name: "rules", id: row.id } : { name: "account", id: row.id })} accessibilityRole="button" accessibilityLabel={row.display_name} style={{ minHeight: 48 }}>
          <Card>
            <Text style={{ color: colors.text, fontWeight: "700" }}>{row.display_name}</Text>
            <Muted>
              {row.broker} · {row.account_number} · {row.status}
            </Muted>
            <Row label="Equity" value={`${row.equity} ${row.currency}`} />
            <Row label="Today" value={row.today_pl} />
          </Card>
        </Pressable>
      ))}
    </Screen>
  );
}

function AccountDetail({ id, open }: { id: string; open: Open }) {
  const account = useRemote<Record<string, unknown>>(`/api/v1/accounts/${id}?sync=1`);
  const positions = useRemote<Record<string, string>[]>(`/api/v1/accounts/${id}/positions`, 4000);
  const [symbol, setSymbol] = useState("EURUSD");
  const [side, setSide] = useState("buy");
  const [volume, setVolume] = useState("0.01");
  const [stop, setStop] = useState("");
  const [take, setTake] = useState("");
  const [message, setMessage] = useState("");
  async function order() {
    try {
      const result = await apiJson<{ sent: boolean; decision: string; message: string }>(`/api/v1/accounts/${id}/orders`, {
        method: "POST",
        body: JSON.stringify({ action: "open", symbol, side, volume, stop_loss: stop || null, take_profit: take || null }),
      });
      setMessage(result.sent ? `Sent. ${result.message}` : `${result.decision}. ${result.message}`);
      positions.load();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Order failed");
    }
  }
  async function patch(body: object) {
    try {
      await apiJson(`/api/v1/accounts/${id}`, { method: "PATCH", body: JSON.stringify(body) });
      account.load();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Update failed");
    }
  }
  return (
    <Screen>
      <Title title={textOf(account.data?.display_name || "Account")} />
      <ErrorText>{account.error}</ErrorText>
      <Notice>{message}</Notice>
      {account.data ? <DataBlock value={account.data} /> : <Spinner />}
      <Button label="Risk rules" tone="ghost" onPress={() => open({ name: "rules", id })} />
      <Button label="Pause risk blocks" tone="ghost" onPress={() => patch({ risk_blocks_paused: true })} />
      <Button label="Resume risk blocks" tone="ghost" onPress={() => patch({ risk_blocks_paused: false })} />
      <Button label="Enable AI trading" tone="ghost" onPress={() => patch({ ai_trading_enabled: true })} />
      <Button
        label="Connect"
        tone="ghost"
        onPress={() => apiJson(`/api/v1/accounts/${id}/connect`, { method: "POST" }).then(() => account.load()).catch((err: Error) => setMessage(err.message))}
      />
      <Title title="Open positions" />
      <DataBlock value={positions.data || []} />
      <Title title="Place order" />
      <Field value={symbol} onChangeText={setSymbol} placeholder="Symbol" autoCapitalize="characters" />
      <Field value={side} onChangeText={setSide} placeholder="buy or sell" autoCapitalize="none" />
      <Field value={volume} onChangeText={setVolume} placeholder="Volume" />
      <Field value={stop} onChangeText={setStop} placeholder="Stop loss" />
      <Field value={take} onChangeText={setTake} placeholder="Take profit" />
      <Button label="Send order" onPress={order} />
      <Button
        label="Delete account"
        tone="danger"
        onPress={() =>
          Alert.alert("Delete account", "Remove this account from the desk?", [
            { text: "Cancel", style: "cancel" },
            {
              text: "Delete",
              style: "destructive",
              onPress: () => apiJson(`/api/v1/accounts/${id}`, { method: "DELETE" }).then(() => open({ name: "accounts" })).catch((err: Error) => setMessage(err.message)),
            },
          ])
        }
      />
    </Screen>
  );
}

const RULE_FIELDS = [
  "risk_per_trade_pct",
  "max_daily_loss_pct",
  "max_total_drawdown_pct",
  "max_trades_per_day",
  "max_open_positions",
  "max_lot",
  "max_consecutive_losses",
  "min_minutes_between_trades",
  "max_exposure_pct",
];

function Rules({ id }: { id: string }) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [allow, setAllow] = useState(true);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    apiJson<Record<string, unknown>>(`/api/v1/accounts/${id}/risk-rules`)
      .then((payload) => {
        const next: Record<string, string> = {};
        for (const key of RULE_FIELDS) next[key] = payload[key] == null ? "" : String(payload[key]);
        setValues(next);
        setAllow(payload.allow_trading !== false);
      })
      .catch((err: Error) => setError(err.message));
  }, [id]);
  return (
    <Screen>
      <Title title="Risk rules" detail="A saved rule is used on the next order." />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>
      {RULE_FIELDS.map((key) => (
        <Field key={key} value={values[key] || ""} onChangeText={(value) => setValues({ ...values, [key]: value })} placeholder={key} />
      ))}
      <Button label={allow ? "Trading allowed" : "Trading blocked"} tone="ghost" onPress={() => setAllow(!allow)} />
      <Button
        label="Save rules"
        onPress={() =>
          apiJson(`/api/v1/accounts/${id}/risk-rules`, {
            method: "PUT",
            body: JSON.stringify({ ...values, allow_trading: allow, enabled: Object.fromEntries(RULE_FIELDS.map((key) => [key, true])) }),
          })
            .then(() => setMessage("Rules saved."))
            .catch((err: Error) => setError(err.message))
        }
      />
    </Screen>
  );
}

function NewAccount({ user, open }: { user: User; open: Open }) {
  const [method, setMethod] = useState("metaapi");
  const [form, setForm] = useState({ display_name: "", account_number: "", broker: "", server: "", password: "", login: "", server_ip: "", server_specs: "", server_expires_at: "" });
  const [message, setMessage] = useState("");
  const methods = ["metaapi", "local_mt5", "passprop", "webhook", "blockchain", "mining", "flash_yield"].filter(
    (item) => item !== "webhook" || isSystemAdmin(user.roles),
  ).filter((item) => item !== "flash_yield" || flashYieldVisible(user));
  async function submit() {
    setMessage("");
    try {
      const credentials =
        method === "mining"
          ? { accepted_terms: true, server_ip: form.server_ip, server_specs: form.server_specs, server_expires_at: form.server_expires_at }
          : method === "blockchain" || method === "flash_yield"
            ? { accepted_terms: true }
            : { login: form.login || form.account_number, password: form.password, server: form.server };
      const body = await apiJson<{ id: string }>("/api/v1/accounts", {
        method: "POST",
        body: JSON.stringify({
          display_name: form.display_name || form.broker || method,
          account_number: form.account_number || method,
          broker: form.broker,
          server: form.server,
          connection_method: method,
          currency: method === "mining" ? "PCOIN" : method === "flash_yield" ? "USDT" : "USD",
          leverage: "100",
          trading_day_timezone: "UTC",
          credentials,
        }),
      });
      if (method === "flash_yield") open({ name: "flash" });
      else if (method === "mining") open({ name: "coin" });
      else if (method === "blockchain") open({ name: "contracts" });
      else if (method === "passprop") open({ name: "passprop", id: body.id });
      else open({ name: "account", id: body.id });
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Could not create account");
    }
  }
  return (
    <Screen>
      <Title title="Add account" detail="Creating an account uses the same desk rules as the web desk." />
      <ErrorText>{message}</ErrorText>
      <View style={{ gap: 8 }}>
        {methods.map((item) => (
          <Button key={item} label={item} tone={method === item ? "primary" : "ghost"} onPress={() => setMethod(item)} />
        ))}
      </View>
      <Field value={form.display_name} onChangeText={(display_name) => setForm({ ...form, display_name })} placeholder="Alias" />
      <Field value={form.account_number} onChangeText={(account_number) => setForm({ ...form, account_number })} placeholder="Account number" />
      <Field value={form.login} onChangeText={(login) => setForm({ ...form, login })} placeholder="Login" />
      <Field value={form.password} onChangeText={(password) => setForm({ ...form, password })} placeholder="Password" secureTextEntry />
      <Field value={form.broker} onChangeText={(broker) => setForm({ ...form, broker })} placeholder="Broker" />
      <Field value={form.server} onChangeText={(server) => setForm({ ...form, server })} placeholder="Server" />
      {method === "mining" ? (
        <>
          <Field value={form.server_ip} onChangeText={(server_ip) => setForm({ ...form, server_ip })} placeholder="Mining server IP" />
          <Field value={form.server_specs} onChangeText={(server_specs) => setForm({ ...form, server_specs })} placeholder="Server specs" />
          <Field value={form.server_expires_at} onChangeText={(server_expires_at) => setForm({ ...form, server_expires_at })} placeholder="Server expire date" />
        </>
      ) : null}
      <Button label="Save account" onPress={submit} />
    </Screen>
  );
}

function Journal() {
  const accounts = useRemote<{ id: string; display_name: string }[]>("/api/v1/journal/accounts");
  const [accountId, setAccountId] = useState("");
  const [journal, setJournal] = useState<unknown>(null);
  const [error, setError] = useState("");
  return (
    <Screen>
      <Title title="Journal" />
      <ErrorText>{error || accounts.error}</ErrorText>
      {(accounts.data || []).map((row) => (
        <Button
          key={row.id}
          label={row.display_name}
          tone={accountId === row.id ? "primary" : "ghost"}
          onPress={() => {
            setAccountId(row.id);
            apiJson(`/api/v1/journal?account_id=${row.id}`).then(setJournal).catch((err: Error) => setError(err.message));
          }}
        />
      ))}
      {journal ? <DataBlock value={journal} /> : <Muted>Choose an account.</Muted>}
    </Screen>
  );
}

function Funds({ open }: { open: Open }) {
  const funds = useRemote<{ id: string; name: string; aum: string; base_currency: string }[]>("/api/v1/funds");
  const ledger = useRemote<unknown>("/api/v1/ledger");
  const [name, setName] = useState("");
  const [message, setMessage] = useState("");
  return (
    <Screen>
      <Title title="Funds" />
      <ErrorText>{funds.error}</ErrorText>
      <Notice>{message}</Notice>
      {(funds.data || []).map((fund) => (
        <Pressable key={fund.id} onPress={() => open({ name: "fund", id: fund.id })} accessibilityRole="button" accessibilityLabel={fund.name} style={{ minHeight: 48 }}>
          <Card>
            <Text style={{ color: colors.text, fontWeight: "700" }}>{fund.name}</Text>
            <Muted>
              {fund.aum} {fund.base_currency}
            </Muted>
          </Card>
        </Pressable>
      ))}
      <Field value={name} onChangeText={setName} placeholder="New fund name" />
      <Button
        label="Create fund"
        onPress={() =>
          apiJson("/api/v1/funds", {
            method: "POST",
            body: JSON.stringify({ name, base_currency: "USD", management_fee_pct: "0", performance_fee_pct: "0" }),
          })
            .then(() => {
              setMessage("Fund created.");
              funds.load();
            })
            .catch((err: Error) => setMessage(err.message))
        }
      />
      <Title title="Ledger" />
      <DataBlock value={ledger.data} />
    </Screen>
  );
}

function DepositAddress({ address, onCopied }: { address: string; onCopied: (note: string) => void }) {
  if (!address) {
    return <Muted>The default USDT TRC20 deposit address is not available yet.</Muted>;
  }
  return (
    <Card>
      <Label>Default USDT TRC20 deposit address</Label>
      <View style={{ alignItems: "center", paddingVertical: 8 }} accessibilityLabel="USDT TRC20 deposit address QR code">
        <QRCode value={address} size={180} backgroundColor="#ffffff" color="#0b1220" />
      </View>
      <Text selectable style={{ color: colors.text, fontSize: 16, lineHeight: 24 }}>{address}</Text>
      <Button
        label="Copy address"
        tone="ghost"
        onPress={() =>
          Clipboard.setStringAsync(address)
            .then(() => onCopied("Deposit address copied."))
            .catch(() => onCopied("Copy the address shown above."))
        }
      />
    </Card>
  );
}

function Wallet() {
  const home = useRemote<{
    balances: { currency: string; available: string }[];
    transfers: Record<string, string>[];
    today_profit?: string;
    operational_funds?: string;
    deposit_address?: string;
  }>("/api/v1/assets", 8000);
  const [currency, setCurrency] = useState("usdttrc20");
  const [amount, setAmount] = useState("");
  const [address, setAddress] = useState("");
  const [earned, setEarned] = useState("");
  const [withdrawKind, setWithdrawKind] = useState<"usdt" | "fiat">("usdt");
  const [bankName, setBankName] = useState("");
  const [accountName, setAccountName] = useState("");
  const [accountNumber, setAccountNumber] = useState("");
  const [message, setMessage] = useState("");
  const [depositAddress, setDepositAddress] = useState("");
  const shownAddress = depositAddress || home.data?.deposit_address || home.data?.transfers?.find((row) => row.direction === "deposit" && row.address)?.address || "";
  return (
    <Screen>
      <Title title="Wallet" detail="Balances and requests go through the Render API. The phone never holds the database password." />
      <ErrorText>{home.error}</ErrorText>
      <Notice>{message}</Notice>
      <Title title="Deposit" detail="Send USDT on TRC20 to the default wallet. Scan the QR code or copy the address." />
      <DepositAddress address={shownAddress} onCopied={setMessage} />
      {(home.data?.balances || []).map((row) => (
        <Card key={row.currency}>
          <Row label={row.currency} value={row.available} />
        </Card>
      ))}
      <Row label="Today profit" value={textOf(home.data?.today_profit)} />
      <Field value={currency} onChangeText={setCurrency} placeholder="Currency" autoCapitalize="none" />
      <Field value={amount} onChangeText={setAmount} placeholder="Amount" />
      <Button
        label="Create deposit"
        onPress={() =>
          apiJson<{ address?: string }>("/api/v1/assets/deposits", { method: "POST", body: JSON.stringify({ currency: "usdttrc20", amount }) })
            .then((row) => {
              if (row.address) setDepositAddress(row.address);
              setMessage("Send USDT TRC20 to the default wallet address below.");
              home.load();
            })
            .catch(() => {
              setMessage(shownAddress ? "Use the default USDT TRC20 address below to deposit." : "The default deposit address is not available yet.");
              home.load();
            })
        }
      />
      <Title title="Withdraw" />
      <View style={{ flexDirection: "row", gap: 10 }}>
        <Pressable
          onPress={() => setWithdrawKind("usdt")}
          accessibilityRole="button"
          accessibilityLabel="USDT withdraw"
          accessibilityState={{ selected: withdrawKind === "usdt" }}
          android_ripple={{ color: "#3dd6c633" }}
          style={{ flex: 1, minHeight: 72, borderRadius: 12, borderWidth: 1, borderColor: withdrawKind === "usdt" ? colors.accent : colors.line, backgroundColor: colors.panel, padding: 12, alignItems: "center", justifyContent: "center", gap: 6 }}
        >
          <Ionicons name="logo-usd" size={22} color={withdrawKind === "usdt" ? colors.accent : colors.muted} />
          <Text style={{ color: colors.text, fontWeight: "700" }}>USDT withdraw</Text>
        </Pressable>
        <Pressable
          onPress={() => setWithdrawKind("fiat")}
          accessibilityRole="button"
          accessibilityLabel="Fiat withdraw"
          accessibilityState={{ selected: withdrawKind === "fiat" }}
          android_ripple={{ color: "#3dd6c633" }}
          style={{ flex: 1, minHeight: 72, borderRadius: 12, borderWidth: 1, borderColor: withdrawKind === "fiat" ? colors.accent : colors.line, backgroundColor: colors.panel, padding: 12, alignItems: "center", justifyContent: "center", gap: 6 }}
        >
          <Ionicons name="cash-outline" size={22} color={withdrawKind === "fiat" ? colors.accent : colors.muted} />
          <Text style={{ color: colors.text, fontWeight: "700" }}>Fiat withdraw</Text>
        </Pressable>
      </View>
      <Field value={amount} onChangeText={setAmount} placeholder="Withdraw amount" />
      {withdrawKind === "usdt" ? (
        <>
          <Field value={address} onChangeText={setAddress} placeholder="USDT TRC20 address" autoCapitalize="none" />
          <Field value={earned} onChangeText={setEarned} placeholder="Earned on, if required" />
          <Button
            label="Request USDT withdrawal"
            tone="ghost"
            onPress={() =>
              apiJson("/api/v1/assets/withdrawals", { method: "POST", body: JSON.stringify({ method: "usdt", currency: "usdttrc20", amount, address, earned_on: earned }) })
                .then(() => {
                  setMessage("USDT withdrawal requested. It has to be approved before it is sent.");
                  home.load();
                })
                .catch((err: Error) => setMessage(err.message))
            }
          />
        </>
      ) : (
        <>
          <Field value={bankName} onChangeText={setBankName} placeholder="Bank name" />
          <Field value={accountName} onChangeText={setAccountName} placeholder="Account name" />
          <Field value={accountNumber} onChangeText={setAccountNumber} placeholder="Account number" autoCapitalize="none" />
          <Button
            label="Request fiat withdrawal"
            tone="ghost"
            onPress={() => {
              const destination = [bankName, accountName, accountNumber].map((part) => part.trim()).filter(Boolean).join(" / ");
              apiJson("/api/v1/assets/withdrawals", { method: "POST", body: JSON.stringify({ method: "fiat", currency: "usdttrc20", amount, address: destination }) })
                .then(() => {
                  setMessage("Fiat withdrawal requested. The desk has to approve the bank payout.");
                  home.load();
                })
                .catch((err: Error) => setMessage(err.message));
            }}
          />
        </>
      )}
      <Title title="Activity" />
      <DataBlock value={home.data?.transfers || []} />
    </Screen>
  );
}

function Alerts() {
  const alerts = useRemote<Record<string, string>[]>("/api/v1/alerts");
  const notes = useRemote<Record<string, string>[]>("/api/v1/notifications");
  const [channel, setChannel] = useState("telegram");
  const [destination, setDestination] = useState("");
  const [secret, setSecret] = useState("");
  const [message, setMessage] = useState("");
  return (
    <Screen>
      <Title title="Alerts" />
      <ErrorText>{alerts.error}</ErrorText>
      <Notice>{message}</Notice>
      {(alerts.data || []).map((row) => (
        <Card key={row.id}>
          <Text style={{ color: colors.text, fontWeight: "700" }}>{row.title}</Text>
          <Muted>{row.body}</Muted>
        </Card>
      ))}
      <Title title="Notifications" />
      <DataBlock value={notes.data || []} />
      <Field value={channel} onChangeText={setChannel} placeholder="Channel" />
      <Field value={destination} onChangeText={setDestination} placeholder="Destination" />
      <Field value={secret} onChangeText={setSecret} placeholder="Secret" secureTextEntry />
      <Button
        label="Save channel"
        onPress={() =>
          apiJson("/api/v1/alert-channels", { method: "PUT", body: JSON.stringify({ channel, enabled: true, destination, secret }) })
            .then(() => setMessage("Channel saved."))
            .catch((err: Error) => setMessage(err.message))
        }
      />
    </Screen>
  );
}

function Reports() {
  const [preview, setPreview] = useState("");
  const [error, setError] = useState("");
  return (
    <Screen>
      <Title title="Reports" />
      <ErrorText>{error}</ErrorText>
      <Button
        label="Load account report"
        onPress={() =>
          apiText("/api/v1/reports?period=month&kind=accounts&format=json")
            .then(setPreview)
            .catch((err: Error) => setError(err.message))
        }
      />
      {preview ? <Muted>{preview.slice(0, 4000)}</Muted> : null}
    </Screen>
  );
}

function Contracts() {
  const desk = useRemote<{ wallet_usdt?: string; min_deposit?: string; accounts?: { id: string; display_name?: string; name?: string }[]; positions?: Record<string, string>[] }>("/api/v1/contracts/desk");
  const [target, setTarget] = useState("");
  const [amount, setAmount] = useState("");
  const [wallet, setWallet] = useState("");
  const [contract, setContract] = useState("");
  const [message, setMessage] = useState("");
  return (
    <Screen>
      <Title title="Contracts" detail={`Minimum transfer ${desk.data?.min_deposit || "2000"} USDT. Wallet ${desk.data?.wallet_usdt || "0"}.`} />
      <ErrorText>{desk.error}</ErrorText>
      <Notice>{message}</Notice>
      {(desk.data?.accounts || []).map((row) => (
        <Button key={row.id} label={row.display_name || row.name || row.id} tone={target === row.id ? "primary" : "ghost"} onPress={() => setTarget(row.id)} />
      ))}
      <Field value={amount} onChangeText={setAmount} placeholder="USDT amount" />
      <Button
        label="Fund contract"
        onPress={() =>
          apiJson("/api/v1/contracts/fund", { method: "POST", body: JSON.stringify({ account_id: target, amount }) })
            .then(() => {
              setMessage("Transfer recorded.");
              desk.load();
            })
            .catch((err: Error) => setMessage(err.message))
        }
      />
      {(desk.data?.positions || []).map((row) => (
        <Card key={row.id}>
          <DataBlock value={row} />
          <Button label="Cancel" tone="ghost" onPress={() => apiJson(`/api/v1/contracts/${row.id}/cancel`, { method: "POST" }).then(() => desk.load()).catch((err: Error) => setMessage(err.message))} />
          <Button label="Withdraw" onPress={() => apiJson(`/api/v1/contracts/${row.id}/withdraw`, { method: "POST" }).then(() => desk.load()).catch((err: Error) => setMessage(err.message))} />
        </Card>
      ))}
      <Field value={wallet} onChangeText={setWallet} placeholder="Public wallet" autoCapitalize="none" />
      <Field value={contract} onChangeText={setContract} placeholder="Contract address" autoCapitalize="none" />
      <Button
        label="Read and save contract"
        tone="ghost"
        onPress={() =>
          apiJson<{ ok: boolean; detail: string; account: Record<string, string> | null }>("/api/v1/connections/probe", {
            method: "POST",
            body: JSON.stringify({ connection_method: "blockchain", credentials: { chain: "ethereum", wallet_address: wallet, contract_address: contract } }),
          })
            .then(async (probe) => {
              if (!probe.ok || !probe.account) throw new Error(probe.detail || "Contract was not read");
              await apiJson("/api/v1/accounts", {
                method: "POST",
                body: JSON.stringify({
                  display_name: probe.account.display_name,
                  account_number: probe.account.account_number,
                  broker: probe.account.broker,
                  server: probe.account.server,
                  connection_method: "blockchain",
                  currency: probe.account.currency,
                  leverage: "1",
                  trading_day_timezone: "UTC",
                  credentials: { chain: "ethereum", wallet_address: wallet, contract_address: contract },
                }),
              });
              setMessage(probe.detail);
              desk.load();
            })
            .catch((err: Error) => setMessage(err.message))
        }
      />
    </Screen>
  );
}

function PassProps({ open }: { open: Open }) {
  const remote = useRemote<Record<string, string>[]>("/api/v1/accounts");
  const rows = (remote.data || []).filter((row) => row.connection_method === "passprop");
  return (
    <Screen>
      <Title title="Pass Props" />
      <Button label="Add account" onPress={() => open({ name: "newAccount" })} />
      <ErrorText>{remote.error}</ErrorText>
      {rows.map((row) => (
        <Pressable key={row.id} onPress={() => open({ name: "passprop", id: row.id })} accessibilityRole="button" accessibilityLabel={row.display_name} style={{ minHeight: 48 }}>
          <Card>
            <Text style={{ color: colors.text, fontWeight: "700" }}>{row.display_name}</Text>
            <Muted>{row.equity}</Muted>
          </Card>
        </Pressable>
      ))}
    </Screen>
  );
}

function PassProp({ id }: { id: string }) {
  const account = useRemote<unknown>(`/api/v1/accounts/${id}`);
  const positions = useRemote<unknown>(`/api/v1/accounts/${id}/positions`);
  const [message, setMessage] = useState("");
  return (
    <Screen>
      <Title title="Pass Props account" />
      <ErrorText>{account.error}</ErrorText>
      <Notice>{message}</Notice>
      <DataBlock value={account.data} />
      <DataBlock value={positions.data} />
      <Button
        label="Mark breached"
        tone="danger"
        onPress={() =>
          apiJson(`/api/v1/accounts/${id}/passprop/breach`, { method: "POST" })
            .then(() => setMessage("Challenge marked breached."))
            .catch((err: Error) => setMessage(err.message))
        }
      />
    </Screen>
  );
}

const COIN_PAGES: [string, string, string][] = [
  ["analytics", "Analytics", "/api/v1/chain/dashboard?span=24h"],
  ["wallet", "Coin wallet", "/api/v1/chain/wallet"],
  ["mine", "Mine", "/api/v1/chain/mining/status"],
  ["convert", "Convert", "/api/v1/chain/conversion/settings"],
  ["transactions", "Transactions", "/api/v1/chain/transactions"],
  ["explorer", "Explorer", "/api/v1/chain/blocks?limit=20"],
  ["network", "Network", "/api/v1/chain/network/status"],
  ["online", "Online servers", "/api/v1/chain/mining/servers/online"],
  ["servers", "Servers", "/api/v1/chain/mining/servers/registered"],
  ["plans", "Plans", "/api/v1/chain/mining/plans"],
  ["rates", "Rates", "/api/v1/chain/conversion/report"],
  ["settings", "Coin settings", "/api/v1/chain/dashboard"],
  ["admin", "Coin admin", "/api/v1/chain/mining/admin/overview"],
];

function CoinHome({ open }: { open: Open }) {
  const dash = useRemote<unknown>("/api/v1/chain/dashboard?span=24h", 5000);
  return (
    <Screen>
      <Title title="Project Coin" />
      <ErrorText>{dash.error}</ErrorText>
      {COIN_PAGES.map(([page, label]) => (
        <Button key={page} label={label} tone="ghost" onPress={() => open({ name: "coinPage", page })} />
      ))}
      {dash.loading ? <Spinner /> : <DataBlock value={dash.data} />}
    </Screen>
  );
}

function CoinPage({ page }: { page: string }) {
  const meta = COIN_PAGES.find((row) => row[0] === page) || COIN_PAGES[0];
  const remote = useRemote<unknown>(meta[2], page === "mine" ? 4000 : 0);
  const [amount, setAmount] = useState("");
  const [recipient, setRecipient] = useState("");
  const [message, setMessage] = useState("");
  return (
    <Screen>
      <Title title={meta[1]} />
      <ErrorText>{remote.error}</ErrorText>
      <Notice>{message}</Notice>
      <Button label="Refresh" tone="ghost" onPress={() => remote.load()} />
      {remote.loading ? <Spinner /> : <DataBlock value={remote.data} />}
      {page === "convert" ? (
        <>
          <Field value={amount} onChangeText={setAmount} placeholder="PCoin amount" />
          <Button
            label="Convert to USDT"
            onPress={() =>
              apiJson("/api/v1/chain/conversion", { method: "POST", body: JSON.stringify({ amount }) })
                .then(() => setMessage("Conversion submitted."))
                .catch((err: Error) => setMessage(err.message))
            }
          />
        </>
      ) : null}
      {page === "wallet" ? (
        <>
          <Button label="Create coin wallet" onPress={() => apiJson("/api/v1/chain/wallet", { method: "POST", body: "{}" }).then(() => remote.load()).catch((err: Error) => setMessage(err.message))} />
          <Field value={recipient} onChangeText={setRecipient} placeholder="Recipient" autoCapitalize="none" />
          <Field value={amount} onChangeText={setAmount} placeholder="Amount" />
          <Button
            label="Send PCoin"
            onPress={() =>
              apiJson("/api/v1/chain/wallet/send", { method: "POST", body: JSON.stringify({ recipient, amount }) })
                .then(() => setMessage("Transfer submitted."))
                .catch((err: Error) => setMessage(err.message))
            }
          />
        </>
      ) : null}
      {page === "mine" ? (
        <>
          <Button label="Start mining" onPress={() => apiJson("/api/v1/chain/mining/start", { method: "POST" }).then(() => remote.load()).catch((err: Error) => setMessage(err.message))} />
          <Button label="Stop mining" tone="ghost" onPress={() => apiJson("/api/v1/chain/mining/stop", { method: "POST" }).then(() => remote.load()).catch((err: Error) => setMessage(err.message))} />
        </>
      ) : null}
    </Screen>
  );
}

function Webhooks({ open }: { open: Open }) {
  const remote = useRemote<Record<string, string>[]>("/api/v1/accounts");
  return (
    <Screen>
      <Title title="Webhooks" detail="Rotate a webhook from the account after you open it." />
      {(remote.data || []).map((row) => (
        <Pressable key={row.id} onPress={() => open({ name: "account", id: row.id })} accessibilityRole="button" accessibilityLabel={row.display_name} style={{ minHeight: 48 }}>
          <Card>
            <Text style={{ color: colors.text }}>{row.display_name}</Text>
            <Muted>{row.connection_method}</Muted>
          </Card>
        </Pressable>
      ))}
    </Screen>
  );
}

function Payments() {
  const rows = useRemote<Record<string, string>[]>("/api/v1/payments");
  const [amount, setAmount] = useState("");
  const [message, setMessage] = useState("");
  return (
    <Screen>
      <Title title="Payments" />
      <ErrorText>{rows.error}</ErrorText>
      <Notice>{message}</Notice>
      <Field value={amount} onChangeText={setAmount} placeholder="Amount" />
      <Button
        label="Request payment"
        onPress={() =>
          apiJson("/api/v1/payments", {
            method: "POST",
            body: JSON.stringify({ price_amount: amount, price_currency: "usd", pay_currency: "usdttrc20", purpose: "wallet", description: "Phone payment" }),
          })
            .then(() => {
              setMessage("Payment created.");
              rows.load();
            })
            .catch((err: Error) => setMessage(err.message))
        }
      />
      <DataBlock value={rows.data || []} />
    </Screen>
  );
}

function Telegram() {
  const status = useRemote<Record<string, unknown>>("/api/v1/telegram");
  const signals = useRemote<{ auto_execute?: boolean; signals?: Record<string, string>[] }>("/api/v1/telegram/signals");
  const [appId, setAppId] = useState("");
  const [apiHash, setApiHash] = useState("");
  const [botToken, setBotToken] = useState("");
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [message, setMessage] = useState("");
  return (
    <Screen>
      <Title title="Telegram" />
      <ErrorText>{status.error}</ErrorText>
      <Notice>{message}</Notice>
      <DataBlock value={status.data} />
      <Field value={appId} onChangeText={setAppId} placeholder="App id" />
      <Field value={apiHash} onChangeText={setApiHash} placeholder="API hash" secureTextEntry />
      <Field value={botToken} onChangeText={setBotToken} placeholder="Bot token" secureTextEntry />
      <Button
        label="Save Telegram"
        onPress={() =>
          apiJson("/api/v1/telegram", { method: "PUT", body: JSON.stringify({ app_id: appId, api_hash: apiHash, bot_token: botToken }) })
            .then(() => setMessage("Telegram saved."))
            .catch((err: Error) => setMessage(err.message))
        }
      />
      <Button label="Send test" tone="ghost" onPress={() => apiJson("/api/v1/telegram/test", { method: "POST", body: JSON.stringify({ bot_token: botToken }) }).then(() => setMessage("Test sent.")).catch((err: Error) => setMessage(err.message))} />
      <Field value={phone} onChangeText={setPhone} placeholder="Phone" />
      <Button label="Send login code" tone="ghost" onPress={() => apiJson("/api/v1/telegram/user/code", { method: "POST", body: JSON.stringify({ phone }) }).then(() => setMessage("Code sent.")).catch((err: Error) => setMessage(err.message))} />
      <Field value={code} onChangeText={setCode} placeholder="Telegram code" />
      <Button label="Confirm code" tone="ghost" onPress={() => apiJson("/api/v1/telegram/user/confirm", { method: "POST", body: JSON.stringify({ code }) }).then(() => setMessage("Telegram account connected.")).catch((err: Error) => setMessage(err.message))} />
      <Button
        label={signals.data?.auto_execute ? "Auto execute on" : "Auto execute off"}
        tone="ghost"
        onPress={() =>
          apiJson("/api/v1/telegram/auto-execute", { method: "PUT", body: JSON.stringify({ auto_execute: !signals.data?.auto_execute }) })
            .then(() => signals.load())
            .catch((err: Error) => setMessage(err.message))
        }
      />
      {(signals.data?.signals || []).map((row) => (
        <Card key={row.id}>
          <DataBlock value={row} />
          <Button label="Execute" onPress={() => apiJson(`/api/v1/telegram/signals/${row.id}/execute`, { method: "POST" }).then(() => signals.load()).catch((err: Error) => setMessage(err.message))} />
        </Card>
      ))}
    </Screen>
  );
}

function Users({ user }: { user: User }) {
  const rows = useRemote<Record<string, unknown>[]>("/api/v1/users");
  const [current, setCurrent] = useState<Record<string, unknown> | null>(null);
  const [amount, setAmount] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("TRADER");
  const [message, setMessage] = useState("");
  async function act(path: string, body?: object) {
    try {
      await apiJson(path, { method: "POST", body: JSON.stringify(body || {}) });
      setMessage("Updated.");
      rows.load();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Update failed");
    }
  }
  if (!isSystemAdmin(user.roles)) return <Screen><Title title="Users" detail="This menu is for desk admins." /></Screen>;
  return (
    <Screen>
      <Title title="Users" />
      <Notice>{message}</Notice>
      <ErrorText>{rows.error}</ErrorText>
      {(rows.data || []).map((row) => (
        <Pressable key={String(row.id)} onPress={() => setCurrent(row)} accessibilityRole="button" accessibilityLabel={textOf(row.email)} style={{ minHeight: 48 }}>
          <Card>
            <Text style={{ color: colors.text, fontWeight: "700" }}>{textOf(row.email)}</Text>
            <Muted>{textOf(row.roles)}</Muted>
          </Card>
        </Pressable>
      ))}
      {current ? (
        <Card>
          <Text style={{ color: colors.text }}>{textOf(current.email)}</Text>
          <Field value={password} onChangeText={setPassword} placeholder="New password" secureTextEntry />
          <Button label="Set password" onPress={() => act(`/api/v1/users/${current.id}/password`, { password })} />
          <Field value={role} onChangeText={setRole} placeholder="Role" />
          <Button label="Set role" tone="ghost" onPress={() => act(`/api/v1/users/${current.id}/role`, { role })} />
          <Button label="Ban" tone="danger" onPress={() => act(`/api/v1/users/${current.id}/ban`)} />
          <Button label="Unban" tone="ghost" onPress={() => act(`/api/v1/users/${current.id}/unban`)} />
          <Button label="Grant Flash Yield view" tone="ghost" onPress={() => act(`/api/v1/users/${current.id}/flash-yield-view`, { enabled: true })} />
          <Button label="Remove Flash Yield view" tone="ghost" onPress={() => act(`/api/v1/users/${current.id}/flash-yield-view`, { enabled: false })} />
          <Button label="Investment project on" tone="ghost" onPress={() => act(`/api/v1/users/${current.id}/investment-project`, { enabled: true })} />
          <Field value={amount} onChangeText={setAmount} placeholder="Wallet credit amount" />
          <Button label="Credit wallet" onPress={() => act(`/api/v1/users/${current.id}/wallet`, { amount, currency: "usdttrc20", purpose: "earnings" })} />
        </Card>
      ) : null}
    </Screen>
  );
}

function Withdrawals() {
  const rows = useRemote<Record<string, string>[]>("/api/v1/admin/withdrawals", 8000);
  const [message, setMessage] = useState("");
  return (
    <Screen>
      <Title title="Withdrawals" />
      <ErrorText>{rows.error}</ErrorText>
      <Notice>{message}</Notice>
      {(rows.data || []).map((row) => (
        <Card key={row.id}>
          <Text style={{ color: colors.text }}>{row.email}</Text>
          <Muted>
            {row.amount} {row.currency} · {row.status}
            {row.note ? ` · ${row.note}` : ""}
          </Muted>
          {row.address ? <Muted>{row.address}</Muted> : null}
          <Button
            label="Approve"
            onPress={() =>
              Alert.alert("Approve withdrawal", `Send ${row.amount} to ${row.email}?`, [
                { text: "Cancel", style: "cancel" },
                { text: "Approve", onPress: () => apiJson(`/api/v1/admin/withdrawals/${row.id}/approve`, { method: "POST", body: "{}" }).then(() => rows.load()).catch((err: Error) => setMessage(err.message)) },
              ])
            }
          />
          <Button label="Reject" tone="danger" onPress={() => apiJson(`/api/v1/admin/withdrawals/${row.id}/reject`, { method: "POST", body: JSON.stringify({ note: "" }) }).then(() => rows.load()).catch((err: Error) => setMessage(err.message))} />
        </Card>
      ))}
    </Screen>
  );
}

function Settings({ user }: { user: User }) {
  const integrations = useRemote<unknown>("/api/v1/integrations");
  const keys = useRemote<unknown>("/api/v1/api-keys");
  const [message, setMessage] = useState("");
  return (
    <Screen>
      <Title title="Settings" detail={user.email} />
      <Notice>{message}</Notice>
      <DataBlock value={integrations.data} />
      <DataBlock value={keys.data} />
      <Button
        label="Create API key"
        onPress={() =>
          apiJson<{ api_key: string }>("/api/v1/api-keys", { method: "POST", body: JSON.stringify({ name: "Phone" }) })
            .then((body) => setMessage(`Copy this key now: ${body.api_key}`))
            .catch((err: Error) => setMessage(err.message))
        }
      />
      <Button label="Send email test" tone="ghost" onPress={() => apiJson("/api/v1/email/test", { method: "POST" }).then(() => setMessage("Test email sent.")).catch((err: Error) => setMessage(err.message))} />
    </Screen>
  );
}

function RecoveryAdmin() {
  const record = useRemote<Record<string, string>>("/api/v1/recovery");
  const [form, setForm] = useState({ email: "", password: "", confirm_password: "", trc20_wallet: "", next_of_kin_name: "", second_next_of_kin_name: "" });
  const [message, setMessage] = useState("");
  return (
    <Screen>
      <Title title="Recovery" />
      <DataBlock value={record.data} />
      <Notice>{message}</Notice>
      {Object.keys(form).map((key) => (
        <Field key={key} value={form[key as keyof typeof form]} onChangeText={(value) => setForm({ ...form, [key]: value })} placeholder={key} secureTextEntry={key.includes("password")} />
      ))}
      <Button
        label="Save recovery"
        onPress={() =>
          apiJson("/api/v1/recovery", { method: "PUT", body: JSON.stringify(form) })
            .then(() => setMessage("Recovery details saved."))
            .catch((err: Error) => setMessage(err.message))
        }
      />
    </Screen>
  );
}

function Applications() {
  const code = useRemote<{ code: string }>("/api/v1/join-code");
  const apps = useRemote<{ applications: Record<string, string>[]; capital_requests: Record<string, string>[] }>("/api/v1/applications");
  const [message, setMessage] = useState("");
  return (
    <Screen>
      <Title title="Applications" detail={`Join code ${code.data?.code || "—"}`} />
      <Notice>{message}</Notice>
      <Button label="New code" tone="ghost" onPress={() => apiJson<{ code: string }>("/api/v1/join-code/rotate", { method: "POST" }).then(() => code.load()).catch((err: Error) => setMessage(err.message))} />
      {(apps.data?.applications || []).map((row) => (
        <Card key={row.id}>
          <Text style={{ color: colors.text }}>{row.email}</Text>
          <Muted>{row.status}</Muted>
          <Button label="Approve" onPress={() => apiJson(`/api/v1/applications/${row.id}`, { method: "POST", body: JSON.stringify({ decision: "approve", note: "", account_id: null }) }).then(() => apps.load()).catch((err: Error) => setMessage(err.message))} />
          <Button label="Reject" tone="danger" onPress={() => apiJson(`/api/v1/applications/${row.id}`, { method: "POST", body: JSON.stringify({ decision: "reject", note: "", account_id: null }) }).then(() => apps.load()).catch((err: Error) => setMessage(err.message))} />
        </Card>
      ))}
      {(apps.data?.capital_requests || []).map((row) => (
        <Card key={row.id}>
          <DataBlock value={row} />
          <Button label="Approve capital" onPress={() => apiJson(`/api/v1/capital-requests/${row.id}`, { method: "POST", body: JSON.stringify({ decision: "approve", note: "" }) }).then(() => apps.load()).catch((err: Error) => setMessage(err.message))} />
        </Card>
      ))}
    </Screen>
  );
}

function Setup({ open }: { open: Open }) {
  const status = useRemote<{ complete: boolean; countries?: { name: string }[]; mfa_secret?: string }>("/api/v1/setup/status");
  const [country, setCountry] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [totp, setTotp] = useState("");
  const [message, setMessage] = useState("");
  return (
    <Screen>
      <Title title="Setup" detail={status.data?.complete ? "Setup is complete." : "Finish the desk setup."} />
      <Notice>{message}</Notice>
      {status.data?.mfa_secret ? <Muted>Authenticator secret: {status.data.mfa_secret}</Muted> : null}
      <Field value={country} onChangeText={setCountry} placeholder="Country" />
      <Field value={phone} onChangeText={setPhone} placeholder="Phone number" />
      <Field value={email} onChangeText={setEmail} placeholder="Admin email" autoCapitalize="none" />
      <Field value={totp} onChangeText={setTotp} placeholder="Authenticator code" />
      <Button
        label="Complete setup"
        onPress={() =>
          apiJson("/api/v1/setup/complete", {
            method: "POST",
            body: JSON.stringify({
              country,
              language: "en",
              phone_country_code: "",
              phone_number: phone,
              admin_email: email,
              totp_code: totp,
              account: {
                display_name: "Desk",
                account_number: "setup",
                broker: "",
                server: "",
                connection_method: "webhook",
                currency: "USD",
                leverage: "100",
                trading_day_timezone: "UTC",
              },
              payment: { provider: "nowpayments", wallet: "hosted", sandbox: false, credentials: {} },
            }),
          })
            .then(() => open({ name: "dashboard" }))
            .catch((err: Error) => setMessage(err.message))
        }
      />
    </Screen>
  );
}

function Investor() {
  const home = useRemote<{ funds: Record<string, string>[]; requests: Record<string, string>[]; wallets: Record<string, string>[] }>("/api/v1/portal/investor");
  const [fundId, setFundId] = useState("");
  const [amount, setAmount] = useState("");
  const [message, setMessage] = useState("");
  return (
    <Screen>
      <Title title="Investor" />
      <ErrorText>{home.error}</ErrorText>
      <Notice>{message}</Notice>
      <DataBlock value={home.data} />
      <Field value={fundId} onChangeText={setFundId} placeholder="Fund id" />
      <Field value={amount} onChangeText={setAmount} placeholder="Amount" />
      <Button
        label="Request subscription"
        onPress={() =>
          apiJson("/api/v1/portal/investor/requests", { method: "POST", body: JSON.stringify({ fund_id: fundId, kind: "subscription", amount }) })
            .then(() => {
              setMessage("Request sent.");
              home.load();
            })
            .catch((err: Error) => setMessage(err.message))
        }
      />
    </Screen>
  );
}

function Trader() {
  const home = useRemote<{ accounts: { id: string; name: string; positions: unknown[] }[]; limits: unknown }>("/api/v1/portal/trader");
  const [accountId, setAccountId] = useState("");
  const [symbol, setSymbol] = useState("EURUSD");
  const [volume, setVolume] = useState("0.01");
  const [message, setMessage] = useState("");
  return (
    <Screen>
      <Title title="Trader" />
      <ErrorText>{home.error}</ErrorText>
      <Notice>{message}</Notice>
      <DataBlock value={home.data?.limits} />
      {(home.data?.accounts || []).map((row) => (
        <Button key={row.id} label={row.name} tone={accountId === row.id ? "primary" : "ghost"} onPress={() => setAccountId(row.id)} />
      ))}
      <DataBlock value={home.data?.accounts} />
      <Field value={symbol} onChangeText={setSymbol} placeholder="Symbol" />
      <Field value={volume} onChangeText={setVolume} placeholder="Volume" />
      <Button
        label="Send order"
        onPress={() =>
          apiJson<{ sent: boolean; message: string; decision: string }>(`/api/v1/accounts/${accountId}/orders`, {
            method: "POST",
            body: JSON.stringify({ action: "open", symbol, side: "buy", volume }),
          })
            .then((result) => setMessage(result.sent ? result.message : `${result.decision}. ${result.message}`))
            .catch((err: Error) => setMessage(err.message))
        }
      />
    </Screen>
  );
}

function Pending({ open }: { open: Open }) {
  const home = useRemote<{ destination: string; application: { kind: string; status: string; review_note: string } | null }>("/api/v1/portal/home");
  useEffect(() => {
    if (home.data?.destination === "desk") open({ name: "dashboard" });
    if (home.data?.destination === "investor") open({ name: "investor" });
    if (home.data?.destination === "trader") open({ name: "trader" });
  }, [home.data]);
  return (
    <Screen>
      <Title title="Application" detail={home.data?.application ? `${home.data.application.kind} is ${home.data.application.status}` : "Waiting for review"} />
      <Muted>{home.data?.application?.review_note || "The desk does not open a book until the application is approved."}</Muted>
    </Screen>
  );
}

function More({ user, open, signOut }: { user: User; open: Open; signOut: () => void }) {
  const admin = isSystemAdmin(user.roles);
  const items: [string, DeskRoute, keyof typeof Ionicons.glyphMap][] = [
    ["Journal", { name: "journal" }, "book"],
    ["Funds", { name: "funds" }, "pie-chart"],
    ["Alerts", { name: "alerts" }, "notifications"],
    ["Reports", { name: "reports" }, "document-text"],
    ["Contracts", { name: "contracts" }, "document"],
    ["Pass Props", { name: "passprops" }, "ribbon"],
    ["Project Coin", { name: "coin" }, "logo-bitcoin"],
    ["Payments", { name: "payments" }, "card"],
    ["Notifications", { name: "notify" }, "notifications"],
    ["Telegram", { name: "telegram" }, "paper-plane"],
    ["Settings", { name: "settings" }, "settings"],
    ["Setup", { name: "setup" }, "construct"],
  ];
  if (flashYieldVisible(user)) items.splice(4, 0, ["Flash Yield", { name: "flash" }, "flash"]);
  if (admin) {
    items.push(
      ["Webhooks", { name: "webhooks" }, "git-network"],
      ["Users", { name: "users" }, "people"],
      ["Withdrawals", { name: "withdrawals" }, "arrow-up-circle"],
      ["Recovery", { name: "recovery" }, "key"],
      ["Audit logs", { name: "audit" }, "list"],
      ["Applications", { name: "applications" }, "person-add"],
    );
  }
  return (
    <Screen>
      <Title title="More" detail={`${user.full_name || user.email} · ${(user.roles || []).join(", ")}`} />
      <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", rowGap: 10 }}>
        {items.map(([label, route, icon]) => (
          <Pressable
            key={label}
            onPress={() => open(route)}
            accessibilityRole="button"
            accessibilityLabel={label}
            android_ripple={{ color: "#3dd6c633" }}
            style={{ width: "48%", minHeight: 96, backgroundColor: colors.panel, borderColor: colors.line, borderWidth: 1, borderRadius: 14, padding: 12, alignItems: "center", justifyContent: "center", gap: 8 }}
          >
            <Ionicons name={icon} size={26} color={colors.accent} />
            <Text style={{ color: colors.text, fontWeight: "700", textAlign: "center" }}>{label}</Text>
          </Pressable>
        ))}
      </View>
      <Button label="Sign out" tone="danger" onPress={signOut} />
    </Screen>
  );
}
