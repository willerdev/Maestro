import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Alert, AppState, Linking, Platform, Pressable, Share, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import * as Clipboard from "expo-clipboard";
import QRCode from "react-native-qrcode-svg";

const DEFAULT_USDT_TRC20 = "TQQT6kXxuvdbkW9thqQiTQobDno7sUFy7J";

import { apiJson, flashYieldVisible, isSystemAdmin, type User } from "./api";
import { forgetPinLogin, pinLoginReady, rememberPinLogin } from "./pin";
import { readStore, writeStore } from "./storage";
import { Badge, Button, Card, DataBlock, ErrorText, Field, Grid, Label, MenuRow, Muted, Notice, Row, Screen, SkeletonCard, SkeletonGrid, Spinner, Title, Toast, textOf } from "./ui";
import { colors } from "./theme";
import { FlashYieldScreen } from "./FlashYieldScreen";
import { NotifyScreen } from "./NotifyScreen";
import { NotificationsScreen } from "./NotificationsScreen";
import { InvestorDeskScreen } from "./InvestorDeskScreen";
import { IncomingAssets, TransferAssetsScreen } from "./TransferAssetsScreen";
import { RewardsScreen } from "./RewardsScreen";
import { SupportScreen } from "./SupportScreen";
import { AdminPushScreen, isOwnerAdmin } from "./AdminPushScreen";
import { PocketOptionScreen } from "./PocketOptionScreen";
import { PocketBotScreen } from "./PocketBotScreen";
import { CopyTradingScreen } from "./CopyTradingScreen";
import { TradesScreen } from "./TradesScreen";
import { UpdatesScreen } from "./UpdatesScreen";
import { PrivacyScreen, SoftwareScreen, TermsScreen } from "./SoftwareScreens";
import { fetchAppUpdate, installedVersion, needsForceUpdate, needsUpdate, type AppUpdate } from "./appUpdate";
import { fetchPage, loadPageCache, peekPageCache, savePageCache } from "./pageCache";

export type DeskRoute =
  | { name: "dashboard" }
  | { name: "accounts" }
  | { name: "account"; id: string }
  | { name: "rules"; id: string }
  | { name: "newAccount" }
  | { name: "trades" }
  | { name: "journal" }
  | { name: "funds" }
  | { name: "wallet" }
  | { name: "alerts" }
  | { name: "contracts" }
  | { name: "flash" }
  | { name: "notify" }
  | { name: "inbox" }
  | { name: "coin" }
  | { name: "coinPage"; page: string }
  | { name: "webhooks" }
  | { name: "telegram" }
  | { name: "users" }
  | { name: "withdrawals" }
  | { name: "settings" }
  | { name: "updates" }
  | { name: "recovery" }
  | { name: "audit" }
  | { name: "setup" }
  | { name: "assets" }
  | { name: "riskEngine" }
  | { name: "mining" }
  | { name: "riskRules" }
  | { name: "investor" }
  | { name: "transfer" }
  | { name: "investorEnrollments" }
  | { name: "broadcast" }
  | { name: "adminPush" }
  | { name: "trader" }
  | { name: "pending" }
  | { name: "more" }
  | { name: "copy" }
  | { name: "pocket"; id?: string }
  | { name: "rewards" }
  | { name: "support" }
  | { name: "software" }
  | { name: "privacy" }
  | { name: "terms" };

type LinkedWallet = {
  id: string;
  kind: string;
  label: string;
  address: string;
  status: "linked" | "pending";
  linked_at: string;
};

const LINKED_WALLETS_KEY = "maestro_linked_wallets";

function accountGlyph(method: string): keyof typeof Ionicons.glyphMap {
  if (method === "metaapi" || method === "local_mt5") return "desktop-outline";
  if (method === "blockchain") return "git-network-outline";
  if (method === "mining") return "hardware-chip-outline";
  if (method === "flash_yield") return "flash-outline";
  if (method === "pocketoption") return "timer-outline";
  if (method === "webhook") return "link-outline";
  return "briefcase-outline";
}

function statusTone(status: string) {
  const s = status.toLowerCase();
  if (s.includes("post") || s.includes("complete") || s.includes("success") || s === "connected" || s === "linked") return colors.good;
  if (s.includes("pend") || s.includes("hold") || s.includes("review")) return colors.onSurfaceVariant;
  if (s.includes("reject") || s.includes("fail") || s.includes("cancel")) return colors.secondary;
  return colors.onSurfaceVariant;
}

function truthy(value: unknown) {
  return value === true || value === "true" || value === 1 || value === "1";
}

type Open = (route: DeskRoute) => void;

function samePayload(left: unknown, right: unknown) {
  try {
    return JSON.stringify(left) === JSON.stringify(right);
  } catch {
    return false;
  }
}

function useRemote<T>(path: string, refreshMs = 0) {
  const cached = peekPageCache<T>(path);
  const [data, setDataState] = useState<T | null>(cached);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(!cached);
  const dataRef = useRef(cached);
  dataRef.current = data;

  const setData = useCallback(
    (value: T | null | ((current: T | null) => T | null)) => {
      setDataState((current) => {
        const next = typeof value === "function" ? (value as (current: T | null) => T | null)(current) : value;
        if (next != null) savePageCache(path, next).catch(() => undefined);
        return next;
      });
    },
    [path],
  );

  const load = useCallback(() => {
    return fetchPage<T>(path)
      .then((body) => {
        setDataState((current) => (samePayload(current, body) ? current : body));
        setError("");
      })
      .catch((err: Error) => {
        if (dataRef.current == null) setError(err.message);
      })
      .finally(() => setLoading(false));
  }, [path]);

  useEffect(() => {
    let stopped = false;
    const hit = peekPageCache<T>(path);
    if (hit != null) {
      setDataState(hit);
      setLoading(false);
    } else {
      setLoading(true);
    }
    loadPageCache<T>(path)
      .then((stored) => {
        if (stopped || stored == null) return;
        setDataState((current) => current ?? stored);
        setLoading(false);
      })
      .catch(() => undefined);
    load();
    const timer = setInterval(load, refreshMs || 12000);
    const appState = AppState.addEventListener("change", (status) => {
      if (status === "active") load();
    });
    return () => {
      stopped = true;
      clearInterval(timer);
      appState.remove();
    };
  }, [load, path, refreshMs]);
  return { data, error, loading, load, setData };
}

export function DeskScreen({
  route,
  user,
  open,
  signOut,
  updateAvailable = false,
  unreadNotices = 0,
}: {
  route: DeskRoute;
  user: User;
  open: Open;
  signOut: () => void;
  updateAvailable?: boolean;
  unreadNotices?: number;
}) {
  const tradesActive = route.name === "trades";
  const homeActive = route.name === "dashboard";
  const accountsActive = route.name === "accounts";
  const walletActive = route.name === "wallet" || route.name === "assets";
  const [kept, setKept] = useState({
    dashboard: homeActive,
    accounts: accountsActive,
    wallet: walletActive,
  });
  useEffect(() => {
    setKept((current) => ({
      dashboard: current.dashboard || homeActive,
      accounts: current.accounts || accountsActive,
      wallet: current.wallet || walletActive,
    }));
  }, [accountsActive, homeActive, walletActive]);
  const held = tradesActive || homeActive || accountsActive || walletActive;
  return (
    <View style={{ flex: 1 }}>
      {held ? null : (
        <DeskRouteScreen
          route={route}
          user={user}
          open={open}
          signOut={signOut}
          updateAvailable={updateAvailable}
          unreadNotices={unreadNotices}
        />
      )}
      {kept.dashboard ? (
        <View
          style={homeActive ? { flex: 1 } : { height: 0, overflow: "hidden" }}
          pointerEvents={homeActive ? "auto" : "none"}
          accessibilityElementsHidden={!homeActive}
          importantForAccessibility={homeActive ? "auto" : "no-hide-descendants"}
        >
          <Dashboard open={open} />
        </View>
      ) : null}
      {kept.accounts ? (
        <View
          style={accountsActive ? { flex: 1 } : { height: 0, overflow: "hidden" }}
          pointerEvents={accountsActive ? "auto" : "none"}
          accessibilityElementsHidden={!accountsActive}
          importantForAccessibility={accountsActive ? "auto" : "no-hide-descendants"}
        >
          <Accounts open={open} />
        </View>
      ) : null}
      {kept.wallet ? (
        <View
          style={walletActive ? { flex: 1 } : { height: 0, overflow: "hidden" }}
          pointerEvents={walletActive ? "auto" : "none"}
          accessibilityElementsHidden={!walletActive}
          importantForAccessibility={walletActive ? "auto" : "no-hide-descendants"}
        >
          <Wallet />
        </View>
      ) : null}
      <View
        style={tradesActive ? { flex: 1 } : { height: 0, overflow: "hidden" }}
        pointerEvents={tradesActive ? "auto" : "none"}
        accessibilityElementsHidden={!tradesActive}
        importantForAccessibility={tradesActive ? "auto" : "no-hide-descendants"}
      >
        <TradesScreen active={tradesActive} openCopy={() => open({ name: "copy" })} />
      </View>
    </View>
  );
}

function DeskRouteScreen({
  route,
  user,
  open,
  signOut,
  updateAvailable = false,
  unreadNotices = 0,
}: {
  route: DeskRoute;
  user: User;
  open: Open;
  signOut: () => void;
  updateAvailable?: boolean;
  unreadNotices?: number;
}) {
  if (route.name === "dashboard") return <Dashboard open={open} />;
  if (route.name === "accounts") return <Accounts open={open} />;
  if (route.name === "account") return <AccountRoute id={route.id} open={open} />;
  if (route.name === "rules") return <Rules id={route.id} />;
  if (route.name === "newAccount") return <NewAccount user={user} open={open} />;
  if (route.name === "journal") return <Journal />;
  if (route.name === "funds") return <Funds />;
  if (route.name === "wallet") return <Wallet />;
  if (route.name === "alerts") return <Alerts />;
  if (route.name === "contracts") return <Contracts />;
  if (route.name === "flash") return <FlashYieldScreen user={user} open={() => open({ name: "wallet" })} />;
  if (route.name === "notify") return <NotifyScreen />;
  if (route.name === "inbox") return <NotificationsScreen openSetup={() => open({ name: "notify" })} />;
  if (route.name === "coin") return <CoinHome open={open} />;
  if (route.name === "coinPage") return <CoinPage page={route.page} open={open} />;
  if (route.name === "webhooks") return <Webhooks open={open} />;
  if (route.name === "telegram") return <Telegram />;
  if (route.name === "users") return <Users user={user} />;
  if (route.name === "withdrawals") return <Withdrawals user={user} />;
  if (route.name === "settings") return <Settings user={user} open={open} />;
  if (route.name === "software") return <SoftwareScreen open={open} />;
  if (route.name === "privacy") return <PrivacyScreen open={open} />;
  if (route.name === "terms") return <TermsScreen open={open} />;
  if (route.name === "updates") return <UpdatesScreen />;
  if (route.name === "recovery") return <RecoveryAdmin />;
  if (route.name === "audit") return <AuditLogs user={user} />;
  if (route.name === "setup") return <Setup open={open} />;
  if (route.name === "assets") return <Wallet />;
  if (route.name === "riskEngine") return <Remote title="Risk engine" path="/api/v1/risk-decisions" />;
  if (route.name === "mining") return <CoinPage page="mine" open={open} />;
  if (route.name === "riskRules") return <Accounts open={open} rules />;
  if (route.name === "transfer") return <TransferAssetsScreen />;
  if (route.name === "investor") {
    const deskUser = (user.roles || []).some((role) => ["SUPER_ADMIN", "ADMIN", "RISK_MANAGER", "TRADER", "VIEWER"].includes(role));
    if (!deskUser && (user.roles || []).includes("INVESTOR")) return <Investor />;
    return <InvestorDeskScreen />;
  }
  if (route.name === "investorEnrollments") return <InvestorEnrollments user={user} />;
  if (route.name === "broadcast") return <BroadcastAdmin user={user} />;
  if (route.name === "adminPush") return <AdminPushScreen user={user} />;
  if (route.name === "copy") return <CopyTradingScreen openTrades={() => open({ name: "trades" })} />;
  if (route.name === "pocket") return <PocketOptionScreen accountId={route.id} openAccount={(id) => open({ name: "account", id })} />;
  if (route.name === "rewards") return <RewardsScreen />;
  if (route.name === "support") return <SupportScreen name={user.full_name || ""} />;
  if (route.name === "trader") return <Trader />;
  if (route.name === "pending") return <Pending open={open} />;
  return <More user={user} open={open} signOut={signOut} updateAvailable={updateAvailable} unreadNotices={unreadNotices} />;
}

function Remote({ title, path }: { title: string; path: string }) {
  const remote = useRemote<unknown>(path);
  return (
    <Screen>
      <Title title={title} />
      <Button label="Refresh" tone="ghost" onPress={() => remote.load()} />
      <ErrorText>{remote.error}</ErrorText>
      {remote.loading && remote.data == null ? <SkeletonCard lines={5} /> : <DataBlock value={remote.data} />}
    </Screen>
  );
}

function Dashboard({ open }: { open: Open }) {
  const summary = useRemote<Record<string, string | number>>("/api/v1/dashboard/summary");
  const operating = useRemote<Record<string, unknown>>("/api/v1/operating-status");
  const prefs = useRemote<{ phone?: string; whatsapp_ready?: boolean; email_alerts?: boolean; email_ready?: boolean }>("/api/v1/notify/prefs");
  const telegram = useRemote<{ connected?: boolean }>("/api/v1/telegram/notify");
  const [update, setUpdate] = useState<AppUpdate | null>(null);
  useEffect(() => {
    fetchAppUpdate()
      .then(setUpdate)
      .catch(() => setUpdate(null));
  }, []);
  const updateAvailable = needsUpdate(update, installedVersion().versionCode);
  const updateRequired = needsForceUpdate(update, installedVersion().versionCode);
  const needsNotice = Boolean(
    prefs.data &&
      telegram.data &&
      !prefs.data.email_alerts &&
      !prefs.data.phone &&
      !telegram.data.connected,
  );
  const tiles: [string, string][] = [
    ["total_equity", "Equity"],
    ["total_balance", "Cash"],
    ["today_pl", "Today P/L"],
    ["current_drawdown", "Drawdown"],
    ["total_accounts", "Accounts"],
    ["open_positions", "Open trades"],
    ["trades_today", "Trades today"],
    ["risk_violations", "Risk alerts"],
  ];
  return (
    <Screen>
      <Title title="Home" detail="Welcome back. Here’s your trading overview." />
      <ErrorText>{summary.error || operating.error}</ErrorText>
      {updateAvailable || updateRequired ? (
        <Card>
          <Label>Maestro update</Label>
          <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>
            {updateRequired ? "Update required" : "New version available"}
          </Text>
          <Muted>
            Version {update?.version || ""} is ready. Install it from Updates to keep using the latest desk.
          </Muted>
          {(update?.notes || []).slice(0, 3).map((note) => (
            <Muted key={note}>{note}</Muted>
          ))}
          <Button label="Open Updates" onPress={() => open({ name: "updates" })} />
        </Card>
      ) : null}
      {needsNotice ? (
        <Card>
          <Label>Stay in the loop</Label>
          <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>Add email, WhatsApp, or Telegram</Text>
          <Muted>Get a quiet ping when deposits land or trades need attention.</Muted>
          <Button label="Set up alerts" onPress={() => open({ name: "notify" })} />
        </Card>
      ) : null}
      {summary.loading && !summary.data ? <SkeletonGrid tiles={8} /> : null}
      {operating.loading && !operating.data ? <SkeletonCard lines={2} /> : null}
      {operating.data ? (
        <Grid columns={3}>
          <Card style={{ backgroundColor: colors.panelSoft }}>
            <Label>Status</Label>
            <Text style={{ color: colors.text, fontWeight: "700" }}>{operating.data.allowed ? "Ready" : "Paused"}</Text>
          </Card>
          <Card style={{ backgroundColor: colors.panelSoft }}>
            <Label>License</Label>
            <Text style={{ color: colors.text, fontWeight: "700" }}>{truthy(operating.data.licensed) ? "Active" : "Needed"}</Text>
          </Card>
          <Card style={{ backgroundColor: colors.panelSoft }}>
            <Label>Funding</Label>
            <Text style={{ color: colors.text, fontWeight: "700" }}>{truthy(operating.data.funded) ? "Ready" : "Pending"}</Text>
          </Card>
        </Grid>
      ) : null}
      {summary.data ? (
        <Grid columns={2}>
          {tiles.map(([key, label]) => (
            <Card key={key}>
              <Label>{label}</Label>
              <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>{textOf(summary.data?.[key])}</Text>
            </Card>
          ))}
        </Grid>
      ) : null}
      <Grid columns={2}>
        <Pressable onPress={() => open({ name: "accounts" })} accessibilityRole="button" accessibilityLabel="Accounts">
          <Card>
            <Ionicons name="briefcase-outline" size={22} color={colors.smartBlue} />
            <Text style={{ color: colors.text, fontWeight: "700" }}>Accounts</Text>
            <Muted>Your connected books</Muted>
          </Card>
        </Pressable>
        <Pressable onPress={() => open({ name: "investor" })} accessibilityRole="button" accessibilityLabel="Investor">
          <Card>
            <Ionicons name="briefcase-outline" size={22} color={colors.smartBlue} />
            <Text style={{ color: colors.text, fontWeight: "700" }}>Investor</Text>
            <Muted>Broker results and withdrawals</Muted>
          </Card>
        </Pressable>
      </Grid>
    </Screen>
  );
}

function Accounts({ open, rules }: { open: Open; rules?: boolean }) {
  const remote = useRemote<Record<string, string>[]>("/api/v1/accounts");
  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "flex-start", justifyContent: "space-between", gap: 12 }}>
        <View style={{ flex: 1 }}>
          <Title title={rules ? "Risk rules" : "Accounts"} detail={rules ? "Choose an account to review its limits." : "Your connected trading accounts."} />
        </View>
        {!rules ? (
          <Pressable
            onPress={() => open({ name: "newAccount" })}
            accessibilityRole="button"
            accessibilityLabel="Add account"
            android_ripple={{ color: "#20D6A033" }}
            style={{
              width: 48,
              height: 48,
              borderRadius: 24,
              backgroundColor: colors.smartBlue,
              alignItems: "center",
              justifyContent: "center",
              marginTop: 4,
            }}
          >
            <Ionicons name="add" size={28} color={colors.onAccent} />
          </Pressable>
        ) : null}
      </View>
      <ErrorText>{remote.error}</ErrorText>
      {remote.loading && !remote.data ? <SkeletonGrid tiles={4} /> : null}
      <Grid columns={2}>
        {(remote.data || []).map((row) => (
          <Pressable
            key={row.id}
            onPress={() => {
              if (rules) {
                open({ name: "rules", id: row.id });
                return;
              }
              if (row.connection_method === "flash_yield") {
                open({ name: "flash" });
                return;
              }
              if (row.connection_method === "mining") {
                open({ name: "coinPage", page: "mine" });
                return;
              }
              if (row.connection_method === "blockchain") {
                open({ name: "contracts" });
                return;
              }
              open({ name: "account", id: row.id });
            }}
            accessibilityRole="button"
            accessibilityLabel={row.display_name}
            style={{ minHeight: 48 }}
          >
            <Card style={{ minHeight: 132, alignItems: "flex-start" }}>
              <View style={{ width: 40, height: 40, borderRadius: 12, backgroundColor: colors.panelSoft, alignItems: "center", justifyContent: "center" }}>
                <Ionicons name={accountGlyph(row.connection_method || "")} size={22} color={colors.smartBlue} />
              </View>
              <Text style={{ color: colors.text, fontWeight: "700" }} numberOfLines={1}>
                {row.display_name}
              </Text>
              <Muted numberOfLines={1}>
                {row.broker || (row.connection_method === "metaapi" ? "MetaTrader" : row.connection_method)} · {row.status}
              </Muted>
              <Text style={{ color: colors.text, fontWeight: "700", fontSize: 16 }}>
                {row.equity} {row.currency}
              </Text>
              <Muted numberOfLines={1}>Today P/L {row.today_pl ?? "—"}</Muted>
            </Card>
          </Pressable>
        ))}
      </Grid>
      {!remote.loading && !(remote.data || []).length ? <Muted>No accounts yet. Tap + to connect one.</Muted> : null}
    </Screen>
  );
}

function AccountRoute({ id, open }: { id: string; open: Open }) {
  const account = useRemote<Record<string, unknown>>(`/api/v1/accounts/${id}`);
  useEffect(() => {
    if (account.data?.connection_method === "flash_yield") open({ name: "flash" });
  }, [account.data?.connection_method, open]);
  if (!account.data && account.loading) {
    return (
      <Screen>
        <Title title="Account" />
        <SkeletonCard lines={4} />
      </Screen>
    );
  }
  if (textOf(account.data?.connection_method) === "pocketoption") {
    return <PocketBotScreen accountId={id} onResignIn={() => open({ name: "pocket", id })} />;
  }
  return <AccountDetail id={id} open={open} />;
}

function AccountDetail({ id, open }: { id: string; open: Open }) {
  const account = useRemote<Record<string, unknown>>(`/api/v1/accounts/${id}?sync=1`, 8000);
  const positions = useRemote<Record<string, string>[]>(`/api/v1/accounts/${id}/positions`, 4000);
  useEffect(() => {
    if (account.data?.connection_method === "flash_yield") open({ name: "flash" });
  }, [account.data?.connection_method, open]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  async function patch(body: object) {
    try {
      await apiJson(`/api/v1/accounts/${id}`, { method: "PATCH", body: JSON.stringify(body) });
      account.load();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Update failed");
    }
  }
  async function reconnect() {
    setBusy(true);
    setMessage("");
    try {
      await apiJson(`/api/v1/accounts/${id}/connect`, { method: "POST" });
      const result = await apiJson<{ ok?: boolean; detail?: string; status?: string }>(`/api/v1/accounts/${id}/test-connection`, { method: "POST" });
      setMessage(result.ok ? "Account connected. Stats refreshed." : result.detail || textOf(result.status));
      await account.load();
      await positions.load();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Could not reconnect");
    } finally {
      setBusy(false);
    }
  }
  const rows = positions.data || [];
  const currency = textOf(account.data?.currency || "USD");
  const method = textOf(account.data?.connection_method);
  const isMt5 = method === "metaapi" || method === "local_mt5" || method === "passprop";
  if (method === "pocketoption") {
    return <PocketBotScreen accountId={id} onResignIn={() => open({ name: "pocket", id })} />;
  }
  return (
    <Screen>
      <Title title={textOf(account.data?.display_name || "Account")} detail={textOf(account.data?.broker || (isMt5 ? "MetaTrader via MetaAPI" : method))} />
      <ErrorText>{account.error || textOf(account.data?.sync_error)}</ErrorText>
      <Notice>{message}</Notice>
      {account.loading && !account.data ? <SkeletonCard lines={4} /> : null}
      {account.data ? (
        <Card>
          <Label>Equity</Label>
          <Text style={{ color: colors.onSurface, fontSize: 32, fontWeight: "700", letterSpacing: -0.5 }}>
            {textOf(account.data.equity)} {currency}
          </Text>
          <View style={{ flexDirection: "row", gap: 12, marginTop: 8 }}>
            <View style={{ flex: 1 }}>
              <Muted>Balance</Muted>
              <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 17 }}>{textOf(account.data.balance)}</Text>
            </View>
            <View style={{ flex: 1 }}>
              <Muted>Today P/L</Muted>
              <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 17 }}>{textOf(account.data.today_pl)}</Text>
            </View>
            <View style={{ flex: 1 }}>
              <Muted>Status</Muted>
              <Text style={{ color: statusTone(textOf(account.data.status)), fontWeight: "700" }}>{textOf(account.data.status)}</Text>
            </View>
          </View>
          <Row label="Free margin" value={textOf(account.data.free_margin)} />
          <Row label="Server" value={textOf(account.data.server)} />
          <Row label="Login" value={textOf(account.data.account_number)} />
          <Row label="Last refresh" value={textOf(account.data.last_sync_at || "Not yet")} />
          {isMt5 && Number(account.data.balance || 0) === 0 && Number(account.data.equity || 0) === 0 ? (
            <Muted>The broker snapshot is 0.00. Refresh to read MetaTrader again. If it stays 0, check the deposit on this login and MetaAPI billing.</Muted>
          ) : null}
        </Card>
      ) : null}
      <Grid columns={2}>
        <Button label={busy ? "…" : "Refresh account"} tone="secondary" onPress={reconnect} disabled={busy} />
        <Button label="Risk rules" tone="ghost" onPress={() => open({ name: "rules", id })} />
        <Button label="Pause risk" tone="ghost" onPress={() => patch({ risk_blocks_paused: true })} />
        <Button label="Resume risk" tone="ghost" onPress={() => patch({ risk_blocks_paused: false })} />
      </Grid>
      <Button label="Enable AI trading" tone="ghost" onPress={() => patch({ ai_trading_enabled: true })} />

      <Label>Open positions</Label>
      {positions.loading && !positions.data ? <SkeletonCard lines={3} /> : null}
      {rows.length ? (
        <View style={{ backgroundColor: colors.surface, borderRadius: 14, borderWidth: 1, borderColor: colors.outlineVariant, paddingHorizontal: 12 }}>
          {rows.map((row, index) => (
            <View
              key={String(row.id || row.ticket || index)}
              style={{
                paddingVertical: 12,
                borderBottomWidth: index === rows.length - 1 ? 0 : 1,
                borderBottomColor: colors.outlineVariant,
                gap: 4,
              }}
            >
              <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 8 }}>
                <Text style={{ color: colors.onSurface, fontWeight: "700" }}>
                  {textOf(row.symbol)} · {textOf(row.side || row.direction)}
                </Text>
                <Text style={{ color: colors.onSurface, fontWeight: "700" }}>{textOf(row.profit || row.floating_pl)}</Text>
              </View>
              <Muted>
                {textOf(row.volume || row.lots)} lot · {textOf(row.open_price)}
              </Muted>
            </View>
          ))}
        </View>
      ) : !positions.loading ? (
        <Muted>No open positions.</Muted>
      ) : null}

      <Button
        label="Delete account"
        tone="white"
        onPress={() =>
          Alert.alert("Delete account", "Remove this account from Maestro?", [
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

const ACCOUNT_METHODS: { id: string; label: string; detail: string }[] = [
  { id: "metaapi", label: "MT5 Copy Trading", detail: "Connect MetaTrader 5, then set master and follower" },
  { id: "pocketoption", label: "Pocket Option", detail: "Demo or Real options book" },
  { id: "blockchain", label: "Contracts", detail: "Blockchain contracts" },
  { id: "mining", label: "Project Coin", detail: "PCoin mining account" },
  { id: "flash_yield", label: "Flash Yield", detail: "Yield product" },
];

function NewAccount({ user, open }: { user: User; open: Open }) {
  const system = useRemote<{ enabled?: Record<string, boolean> }>("/api/v1/system");
  const [method, setMethod] = useState("metaapi");
  const [form, setForm] = useState({ display_name: "", account_number: "", broker: "", server: "", password: "", login: "", server_ip: "", server_specs: "", server_expires_at: "" });
  const [recover, setRecover] = useState({ login: "", password: "" });
  const [recoverOpen, setRecoverOpen] = useState(false);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const methods = ACCOUNT_METHODS.filter((item) => item.id !== "flash_yield" || flashYieldVisible(user)).filter(
    (item) => system.data?.enabled?.[item.id] !== false,
  );
  const needsMt5 = method === "metaapi";
  async function submit() {
    setMessage("");
    if (needsMt5 && (!form.login.trim() || !form.password || !form.server.trim())) {
      setMessage("Enter the same login, password, and server you use in MetaTrader / MetaAPI.");
      return;
    }
    setBusy(true);
    try {
      const credentials =
        method === "mining"
          ? { accepted_terms: true, server_ip: form.server_ip, server_specs: form.server_specs, server_expires_at: form.server_expires_at }
          : method === "blockchain" || method === "flash_yield"
            ? { accepted_terms: true }
            : { login: form.login.trim(), password: form.password, server: form.server.trim(), broker: form.broker.trim() };
      const body = await apiJson<{ id: string }>("/api/v1/accounts", {
        method: "POST",
        body: JSON.stringify({
          display_name: form.display_name || form.broker || (needsMt5 ? `MT5 ${form.login}` : method),
          account_number: form.login || form.account_number || method,
          broker: form.broker,
          server: form.server,
          connection_method: method,
          currency: method === "mining" ? "PCOIN" : method === "flash_yield" ? "USDT" : "USD",
          leverage: "100",
          trading_day_timezone: "UTC",
          credentials,
        }),
      });
      if (needsMt5) {
        await apiJson(`/api/v1/accounts/${body.id}/connect`, { method: "POST" });
        await apiJson(`/api/v1/accounts/${body.id}/test-connection`, { method: "POST" });
      }
      if (method === "flash_yield") open({ name: "flash" });
      else if (method === "mining") open({ name: "coin" });
      else if (method === "blockchain") open({ name: "contracts" });
      else if (method === "metaapi") open({ name: "trades" });
      else open({ name: "account", id: body.id });
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Could not create account");
    } finally {
      setBusy(false);
    }
  }
  async function recoverConnection() {
    setMessage("");
    if (!recover.login.trim() || !recover.password) {
      setMessage("Enter the MT5 account ID and password.");
      return;
    }
    setBusy(true);
    setMessage("Recovering the MetaAPI connection. This can take about a minute.");
    try {
      const body = await apiJson<{ id: string }>("/api/v1/accounts/recover-metaapi", {
        method: "POST",
        timeoutMs: 180000,
        body: JSON.stringify({ login: recover.login.trim(), password: recover.password, display_name: form.display_name }),
      });
      await apiJson(`/api/v1/accounts/${body.id}/test-connection`, { method: "POST" }).catch(() => undefined);
      open({ name: "trades" });
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "That MT5 connection could not be recovered");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Screen>
      <Title title="Add account" detail={needsMt5 ? "Use the same login, password, and server as in MetaAPI. Maestro already holds the MetaAPI token." : "Choose Flash Yield, Contracts, Project Coin, MetaTrader 5, or Pocket Option."} />
      <ErrorText>{message || system.error}</ErrorText>
      <Button label="Open Investor" tone="ghost" onPress={() => open({ name: "investor" })} />
      <Grid columns={2}>
        {methods.map((item) => (
          <Pressable
            key={item.id}
            onPress={() => {
              if (item.id === "pocketoption") {
                open({ name: "pocket" });
                return;
              }
              setMethod(item.id);
            }}
            accessibilityRole="button"
            accessibilityState={{ selected: method === item.id }}
          >
            <Card style={{ borderColor: method === item.id ? colors.primary : colors.outlineVariant, minHeight: 88 }}>
              <Text style={{ color: colors.onSurface, fontWeight: "700" }}>{item.label}</Text>
              <Muted numberOfLines={2}>{item.detail}</Muted>
            </Card>
          </Pressable>
        ))}
      </Grid>
      <Field label="Alias (optional)" value={form.display_name} onChangeText={(display_name) => setForm({ ...form, display_name })} placeholder="My trading account" />
      {needsMt5 ? (
        <>
          <Field label="Login" value={form.login} onChangeText={(login) => setForm({ ...form, login })} placeholder="MT5 login" keyboardType="number-pad" />
          <Field label="Password" value={form.password} onChangeText={(password) => setForm({ ...form, password })} placeholder="Investor or trading password" secureTextEntry />
          <Field label="Server" value={form.server} onChangeText={(server) => setForm({ ...form, server })} placeholder="Broker server name" autoCapitalize="none" />
          <Field label="Broker (optional)" value={form.broker} onChangeText={(broker) => setForm({ ...form, broker })} placeholder="Broker name" />
        </>
      ) : method === "mining" || method === "blockchain" || method === "flash_yield" ? null : (
        <>
          <Field label="Account number" value={form.account_number} onChangeText={(account_number) => setForm({ ...form, account_number })} placeholder="Account number" />
          <Field label="Broker" value={form.broker} onChangeText={(broker) => setForm({ ...form, broker })} placeholder="Broker" />
          <Field label="Server" value={form.server} onChangeText={(server) => setForm({ ...form, server })} placeholder="Server" />
        </>
      )}
      {method === "mining" ? (
        <>
          <Field label="Server IP" value={form.server_ip} onChangeText={(server_ip) => setForm({ ...form, server_ip })} placeholder="Mining server IP" />
          <Field label="Specs" value={form.server_specs} onChangeText={(server_specs) => setForm({ ...form, server_specs })} placeholder="Server specs" />
          <Field label="Expires" value={form.server_expires_at} onChangeText={(server_expires_at) => setForm({ ...form, server_expires_at })} placeholder="Expire date" />
        </>
      ) : null}
      <Button label={busy ? "Connecting…" : needsMt5 ? "Connect MetaTrader" : "Save account"} onPress={submit} disabled={busy} />
      {needsMt5 && !busy ? (
        recoverOpen ? (
          <Card>
            <Text style={{ color: colors.onSurface, fontWeight: "700" }}>Recover a lost connection</Text>
            <Muted>If MetaAPI already has this MT5 account, enter the account ID and password. Maestro checks MetaAPI, reads the account, and connects it.</Muted>
            <Field label="MT5 account ID" value={recover.login} onChangeText={(login) => setRecover({ ...recover, login })} placeholder="MT5 account ID" keyboardType="number-pad" />
            <Field label="Password" value={recover.password} onChangeText={(password) => setRecover({ ...recover, password })} placeholder="Investor or trading password" secureTextEntry />
            <Button label="Recover connection" tone="ghost" onPress={recoverConnection} disabled={busy} />
            <Button label="Cancel recovery" tone="ghost" onPress={() => setRecoverOpen(false)} disabled={busy} />
          </Card>
        ) : (
          <Button label="Start recovery" tone="ghost" onPress={() => setRecoverOpen(true)} />
        )
      ) : needsMt5 && recoverOpen ? (
        <Card>
          <Text style={{ color: colors.onSurface, fontWeight: "700" }}>Recover a lost connection</Text>
          <Muted>Checking MetaAPI, applying the password, and waiting for the broker connection.</Muted>
        </Card>
      ) : null}
    </Screen>
  );
}

function Journal() {
  const accounts = useRemote<{ id: string; display_name: string; currency?: string }[]>("/api/v1/journal/accounts");
  const [accountId, setAccountId] = useState("");
  const [journal, setJournal] = useState<{
    account_name?: string;
    currency?: string;
    error?: string;
    summary?: Record<string, string | number>;
    days?: { date: string; net: string; result: string; trade_count: number; trades: Record<string, string | null>[] }[];
  } | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [cursor, setCursor] = useState(() => {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), 1);
  });
  const [selectedDay, setSelectedDay] = useState<string>("");

  const dayMap = useMemo(() => {
    const map = new Map<string, { date: string; net: string; result: string; trade_count: number; trades: Record<string, string | null>[] }>();
    for (const day of journal?.days || []) map.set(day.date, day);
    return map;
  }, [journal]);

  async function loadJournal(id: string) {
    setAccountId(id);
    setLoading(true);
    setError("");
    setSelectedDay("");
    try {
      const body = await apiJson<NonNullable<typeof journal>>(`/api/v1/journal?account_id=${id}`);
      setJournal(body);
      const first = body.days?.[0]?.date;
      if (first) {
        const [y, m] = first.split("-").map(Number);
        setCursor(new Date(y, m - 1, 1));
      }
    } catch (err) {
      setJournal(null);
      setError(err instanceof Error ? err.message : "Journal could not be loaded");
    } finally {
      setLoading(false);
    }
  }

  const year = cursor.getFullYear();
  const month = cursor.getMonth();
  const monthLabel = cursor.toLocaleString(undefined, { month: "long", year: "numeric" });
  const firstWeekday = new Date(year, month, 1).getDay();
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const cells: (number | null)[] = [...Array(firstWeekday).fill(null), ...Array.from({ length: daysInMonth }, (_, i) => i + 1)];
  while (cells.length % 7 !== 0) cells.push(null);
  const selected = selectedDay ? dayMap.get(selectedDay) : undefined;

  return (
    <Screen>
      <Title title="Journal" detail="Calendar of daily profit and loss." />
      <ErrorText>{error || accounts.error || journal?.error}</ErrorText>
      {accounts.loading && !accounts.data ? <SkeletonGrid tiles={4} /> : null}
      <Grid columns={2}>
        {(accounts.data || []).map((row) => (
          <Pressable key={row.id} onPress={() => loadJournal(row.id)} accessibilityRole="button" accessibilityLabel={row.display_name}>
            <Card style={{ borderColor: accountId === row.id ? colors.primary : colors.outlineVariant, minHeight: 88 }}>
              <Ionicons name="calendar-outline" size={22} color={accountId === row.id ? colors.primary : colors.onSurfaceVariant} />
              <Text style={{ color: colors.onSurface, fontWeight: "700" }} numberOfLines={1}>
                {row.display_name}
              </Text>
              <Muted>{row.currency || "USD"}</Muted>
            </Card>
          </Pressable>
        ))}
      </Grid>
      {loading ? <SkeletonCard lines={6} /> : null}
      {journal && !loading ? (
        <>
          <Card>
            <Label>{journal.account_name || "Account"}</Label>
            <Text style={{ color: Number(journal.summary?.net || 0) >= 0 ? colors.good : colors.danger, fontSize: 28, fontWeight: "700" }}>
              {textOf(journal.summary?.net)} {journal.currency || ""}
            </Text>
            <Grid columns={3}>
              <View>
                <Muted>Trades</Muted>
                <Text style={{ color: colors.onSurface, fontWeight: "700" }}>{textOf(journal.summary?.trades)}</Text>
              </View>
              <View>
                <Muted>Profit days</Muted>
                <Text style={{ color: colors.good, fontWeight: "700" }}>{textOf(journal.summary?.profitable_days)}</Text>
              </View>
              <View>
                <Muted>Loss days</Muted>
                <Text style={{ color: colors.danger, fontWeight: "700" }}>{textOf(journal.summary?.loss_days)}</Text>
              </View>
            </Grid>
          </Card>

          <Card>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
              <Button label="Prev" tone="ghost" block={false} onPress={() => setCursor(new Date(year, month - 1, 1))} />
              <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 16 }}>{monthLabel}</Text>
              <Button label="Next" tone="ghost" block={false} onPress={() => setCursor(new Date(year, month + 1, 1))} />
            </View>
            <View style={{ flexDirection: "row", marginTop: 8 }}>
              {["S", "M", "T", "W", "T", "F", "S"].map((d, i) => (
                <Text key={`${d}-${i}`} style={{ flex: 1, textAlign: "center", color: colors.onSurfaceVariant, fontWeight: "700", fontSize: 12 }}>
                  {d}
                </Text>
              ))}
            </View>
            <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
              {cells.map((day, index) => {
                if (day == null) {
                  return <View key={`e-${index}`} style={{ width: `${100 / 7}%`, aspectRatio: 1, padding: 2 }} />;
                }
                const key = `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
                const entry = dayMap.get(key);
                const selectedCell = selectedDay === key;
                const tone =
                  entry?.result === "profit" ? colors.good : entry?.result === "loss" ? colors.danger : entry ? colors.onSurfaceVariant : colors.outlineVariant;
                return (
                  <Pressable
                    key={key}
                    onPress={() => setSelectedDay(key)}
                    accessibilityRole="button"
                    accessibilityLabel={`${key}${entry ? ` ${entry.net}` : ""}`}
                    style={{
                      width: `${100 / 7}%`,
                      aspectRatio: 1,
                      padding: 2,
                    }}
                  >
                    <View
                      style={{
                        flex: 1,
                        borderRadius: 10,
                        alignItems: "center",
                        justifyContent: "center",
                        backgroundColor: selectedCell ? colors.surfaceContainerHigh : colors.surface,
                        borderWidth: 1,
                        borderColor: entry ? tone : colors.outlineVariant,
                      }}
                    >
                      <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 13 }}>{day}</Text>
                      {entry ? (
                        <Text style={{ color: tone, fontSize: 9, fontWeight: "700" }} numberOfLines={1}>
                          {Number(entry.net) > 0 ? "+" : ""}
                          {Number(entry.net).toFixed(0)}
                        </Text>
                      ) : null}
                    </View>
                  </Pressable>
                );
              })}
            </View>
            <Muted>Bright days are profit · Dimmer days are loss · Tap a day for detail</Muted>
          </Card>

          {selected ? (
            <Card>
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 18 }}>{selected.date}</Text>
                <Text style={{ color: selected.result === "profit" ? colors.good : selected.result === "loss" ? colors.danger : colors.muted, fontWeight: "700", fontSize: 20 }}>
                  {selected.net} {journal.currency || ""}
                </Text>
              </View>
              <Muted>
                {selected.trade_count} trade{selected.trade_count === 1 ? "" : "s"}
              </Muted>
              {(selected.trades || []).slice(0, 12).map((trade, index) => (
                <View key={`${trade.ticket || index}`} style={{ borderTopWidth: 1, borderTopColor: colors.outlineVariant, paddingTop: 8, gap: 2 }}>
                  <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                    <Text style={{ color: colors.onSurface, fontWeight: "700" }}>
                      {textOf(trade.symbol)} {textOf(trade.direction)} {textOf(trade.lot)}
                    </Text>
                    <Text style={{ color: Number(trade.profit || 0) >= 0 ? colors.good : colors.danger, fontWeight: "700" }}>{textOf(trade.profit)}</Text>
                  </View>
                </View>
              ))}
            </Card>
          ) : journal.days?.length ? (
            <Muted>Select a day on the calendar.</Muted>
          ) : (
            <Muted>No journal days for this account yet.</Muted>
          )}
        </>
      ) : !loading ? (
        <Muted>Choose an account to open its calendar.</Muted>
      ) : null}
    </Screen>
  );
}

function Funds() {
  const [links, setLinks] = useState<LinkedWallet[] | null>(null);
  const [kind, setKind] = useState("ledger_nano_x");
  const [label, setLabel] = useState("");
  const [address, setAddress] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const catalog: { id: string; title: string; detail: string; icon: keyof typeof Ionicons.glyphMap }[] = [
    { id: "ledger_nano_x", title: "Ledger Nano X", detail: "Bluetooth hardware wallet", icon: "hardware-chip-outline" },
    { id: "ledger_nano_s_plus", title: "Ledger Nano S Plus", detail: "USB hardware wallet", icon: "hardware-chip-outline" },
    { id: "ledger_nano_s", title: "Ledger Nano S", detail: "Classic Ledger device", icon: "hardware-chip-outline" },
    { id: "trezor", title: "Trezor", detail: "Hardware wallet", icon: "shield-checkmark-outline" },
    { id: "metamask", title: "MetaMask", detail: "Browser / mobile wallet app", icon: "logo-firefox" },
    { id: "trust", title: "Trust Wallet", detail: "Mobile wallet app", icon: "phone-portrait-outline" },
    { id: "other", title: "Other app or device", detail: "Watch-only address link", icon: "link-outline" },
  ];

  async function refresh() {
    const raw = await readStore(LINKED_WALLETS_KEY);
    try {
      setLinks(raw ? (JSON.parse(raw) as LinkedWallet[]) : []);
    } catch {
      setLinks([]);
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  async function save(next: LinkedWallet[]) {
    setLinks(next);
    await writeStore(LINKED_WALLETS_KEY, JSON.stringify(next));
  }

  async function linkDevice() {
    if (!label.trim() && !address.trim()) {
      setMessage("Enter a label or a watch-only address.");
      return;
    }
    setBusy(true);
    try {
      const item: LinkedWallet = {
        id: `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`,
        kind,
        label: label.trim() || catalog.find((row) => row.id === kind)?.title || kind,
        address: address.trim(),
        status: address.trim() ? "linked" : "pending",
        linked_at: new Date().toISOString(),
      };
      await save([item, ...(links || [])]);
      setLabel("");
      setAddress("");
      setMessage(item.status === "linked" ? "Wallet linked on this phone." : "Device saved. Add an address when ready.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen>
      <Title title="Linked wallets" detail="Connect a Ledger, Trezor, or wallet app. Links stay on this phone." />
      <Notice>{message}</Notice>
      {links == null ? <SkeletonCard lines={3} /> : null}

      <Label>Linked now</Label>
      {links && !links.length ? (
        <Card>
          <Muted>No devices linked yet. Choose a Ledger, Trezor, or wallet app below.</Muted>
        </Card>
      ) : null}
      <Grid columns={1}>
        {(links || []).map((row) => (
          <Card key={row.id}>
            <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 12 }}>
              <View style={{ flexDirection: "row", gap: 10, flex: 1 }}>
                <View style={{ width: 42, height: 42, borderRadius: 12, backgroundColor: colors.panelSoft, alignItems: "center", justifyContent: "center" }}>
                  <Ionicons name={row.kind.includes("ledger") ? "hardware-chip-outline" : "wallet-outline"} size={22} color={colors.smartBlue} />
                </View>
                <View style={{ flex: 1 }}>
                  <Text style={{ color: colors.text, fontWeight: "700" }}>{row.label}</Text>
                  <Muted>{catalog.find((item) => item.id === row.kind)?.title || row.kind}</Muted>
                  {row.address ? (
                    <Text selectable style={{ color: colors.lavenderGrey, fontSize: 13 }} numberOfLines={1}>
                      {row.address}
                    </Text>
                  ) : (
                    <Muted>Address not set</Muted>
                  )}
                  <Text style={{ color: statusTone(row.status), fontSize: 13, fontWeight: "700", marginTop: 4 }}>{row.status.toUpperCase()}</Text>
                </View>
              </View>
              <Button
                label="Remove"
                tone="ghost"
                block={false}
                onPress={() => save((links || []).filter((item) => item.id !== row.id)).then(() => setMessage("Link removed."))}
              />
            </View>
          </Card>
        ))}
      </Grid>

      <Label>Add a device or app</Label>
      <Grid columns={2}>
        {catalog.map((row) => (
          <Pressable key={row.id} onPress={() => setKind(row.id)} accessibilityRole="button" accessibilityState={{ selected: kind === row.id }}>
            <Card style={{ borderColor: kind === row.id ? colors.smartBlue : colors.line, minHeight: 110 }}>
              <Ionicons name={row.icon} size={22} color={kind === row.id ? colors.smartBlue : colors.lavenderGrey} />
              <Text style={{ color: colors.text, fontWeight: "700" }}>{row.title}</Text>
              <Muted>{row.detail}</Muted>
            </Card>
          </Pressable>
        ))}
      </Grid>
      <Field label="Display name" value={label} onChangeText={setLabel} placeholder="My Nano X" />
      <Field label="Watch-only address (optional)" value={address} onChangeText={setAddress} placeholder="0x… or T…" autoCapitalize="none" />
      <Muted>Hardware confirmation happens on the device itself. Maestro stores the link locally for this login.</Muted>
      <Button label={busy ? "Saving…" : "Link wallet"} onPress={linkDevice} disabled={busy} />
    </Screen>
  );
}

const WITHDRAW_FEE = 1.3;

function moneyAmount(value: unknown) {
  const amount = Number(value);
  return Number.isFinite(amount) ? amount.toFixed(2) : "0.00";
}

function assetTicker(currency: unknown) {
  const raw = String(currency || "").toUpperCase();
  if (!raw || raw.includes("USDT")) return "USDT";
  return raw;
}

function formatAsset(amount: unknown, currency?: unknown) {
  return `${moneyAmount(amount)} ${assetTicker(currency)}`;
}

function withdrawStatus(status: string) {
  const value = status.toLowerCase();
  if (value === "paused") return "Held until the earlier withdrawal is finished.";
  if (value === "pending") return "Sending.";
  if (value === "posted") return "Sent.";
  if (value === "rejected") return "Rejected.";
  return "Waiting for approval.";
}

function WalletTransferRow({ row, detailed }: { row: Record<string, string>; detailed?: boolean }) {
  const direction = String(row.direction || "").toLowerCase();
  const isFee = direction.includes("fee");
  const isOut = isFee || direction.includes("withdraw") || direction.includes("payout") || direction.includes("debit");
  const title = isFee ? "Fee" : isOut ? "Withdraw" : direction.includes("deposit") || direction.includes("credit") ? "Deposit" : textOf(row.direction || "Transfer");
  const sign = isOut ? "−" : "+";
  return (
    <View
      style={{
        flexDirection: "row",
        gap: 12,
        paddingVertical: 12,
        borderBottomWidth: 1,
        borderBottomColor: colors.outlineVariant,
        alignItems: "center",
      }}
    >
      <View
        style={{
          width: 40,
          height: 40,
          borderRadius: 12,
          backgroundColor: colors.surfaceContainer,
          borderWidth: 1,
          borderColor: colors.outlineVariant,
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        <Ionicons name={isOut ? "arrow-up" : "arrow-down"} size={18} color={colors.primary} />
      </View>
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 15 }} numberOfLines={1}>
          {title}
        </Text>
        <Text style={{ color: colors.onSurfaceVariant, fontSize: 12 }} numberOfLines={1}>
          {textOf(row.status).toUpperCase()} · {row.created_at ? new Date(String(row.created_at)).toLocaleString() : "—"}
        </Text>
        {detailed && row.address ? (
          <Text style={{ color: colors.onSurfaceVariant, fontSize: 12 }} numberOfLines={1}>
            {String(row.address).slice(0, 12)}…{String(row.address).slice(-6)}
          </Text>
        ) : null}
        {detailed && row.note ? <Muted numberOfLines={1}>{row.note}</Muted> : null}
        {detailed && (row.tronscan_url || row.tx_hash) ? (
          <Pressable
            onPress={() =>
              Linking.openURL(String(row.tronscan_url || `https://tronscan.org/#/transaction/${row.tx_hash}`)).catch(() => undefined)
            }
            accessibilityRole="link"
            accessibilityLabel="Open on Tronscan"
          >
            <Text style={{ color: colors.smartBlue, fontSize: 12, fontWeight: "700", marginTop: 2 }}>View on Tronscan</Text>
          </Pressable>
        ) : null}
      </View>
      <View style={{ alignItems: "flex-end" }}>
        <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 15 }}>
          {sign}
          {moneyAmount(row.amount)}
        </Text>
        <Text style={{ color: colors.onSurfaceVariant, fontSize: 12 }}>{assetTicker(row.currency)}</Text>
      </View>
    </View>
  );
}

function DepositAddress({ address, onCopied }: { address: string; onCopied: (note: string) => void }) {
  const wallet = address || DEFAULT_USDT_TRC20;
  const addressUrl = `https://tronscan.org/#/address/${wallet}`;
  return (
    <Card>
      <Label>USDT · TRC20</Label>
      <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>Deposit address</Text>
      <Muted>Scan the QR or copy the address. Only send USDT on TRON.</Muted>
      <View style={{ alignItems: "center", paddingVertical: 10, backgroundColor: colors.panelSoft, borderRadius: 12 }} accessibilityLabel="USDT TRC20 deposit address QR code">
        <QRCode value={wallet} size={168} backgroundColor="#ffffff" color={colors.prussian3} />
      </View>
      <Text selectable style={{ color: colors.text, fontSize: 14, lineHeight: 22, fontFamily: Platform.select({ ios: "Menlo", android: "monospace", default: undefined }) }}>
        {wallet}
      </Text>
      <Grid columns={2}>
        <Button
          label="Copy address"
          tone="secondary"
          onPress={() =>
            Clipboard.setStringAsync(wallet)
              .then(() => onCopied("Deposit address copied."))
              .catch(() => onCopied("Copy the address shown above."))
          }
        />
        <Button
          label="Share"
          tone="ghost"
          onPress={() =>
            Share.share({ message: `Maestro USDT TRC20 deposit address:\n${wallet}` })
              .then(() => onCopied("Share sheet opened."))
              .catch(() => onCopied("Scan the QR with your exchange wallet."))
          }
        />
      </Grid>
      <Button
        label="Open on Tronscan"
        tone="ghost"
        onPress={() =>
          Linking.openURL(addressUrl)
            .then(() => onCopied("Opened deposit address on Tronscan."))
            .catch(() => onCopied("Could not open Tronscan."))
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
  const [tab, setTab] = useState<"overview" | "deposit" | "withdraw" | "history">("overview");
  const [amount, setAmount] = useState("");
  const [withdrawAmount, setWithdrawAmount] = useState("");
  const [address, setAddress] = useState("");
  const [earned, setEarned] = useState("");
  const [withdrawKind, setWithdrawKind] = useState<"usdt" | "fiat">("usdt");
  const [bankName, setBankName] = useState("");
  const [accountName, setAccountName] = useState("");
  const [accountNumber, setAccountNumber] = useState("");
  const [message, setMessage] = useState("");
  const [toast, setToast] = useState("");
  const hideToast = useCallback(() => setToast(""), []);
  const [depositAddress, setDepositAddress] = useState("");
  const [historyFilter, setHistoryFilter] = useState<"all" | "deposit" | "withdraw">("all");
  const [txHash, setTxHash] = useState("");
  const [trackBusy, setTrackBusy] = useState(false);
  const [withdrawBusy, setWithdrawBusy] = useState(false);
  const [withdrawError, setWithdrawError] = useState("");
  const [withdrawPin, setWithdrawPin] = useState("");
  const [withdrawStep, setWithdrawStep] = useState<"form" | "review" | "processing">("form");
  const [withdrawResult, setWithdrawResult] = useState<{ amount: string; address: string; status: string; kind: string } | null>(null);
  const shownAddress =
    depositAddress ||
    home.data?.deposit_address ||
    home.data?.transfers?.find((row) => row.direction === "deposit" && row.address)?.address ||
    DEFAULT_USDT_TRC20;
  const balances = home.data?.balances || [];
  const usdt = balances.find((row) => /usdt/i.test(row.currency)) || balances[0];
  const availableUsdt = Number(usdt?.available || 0);
  const total = balances.reduce((sum, row) => sum + (Number(row.available) || 0), 0);
  const transfers = home.data?.transfers || [];
  const openWithdrawals = transfers.filter((row) => {
    const direction = String(row.direction || "").toLowerCase();
    const status = String(row.status || "").toLowerCase();
    return direction.includes("withdraw") && ["requested", "pending", "paused"].includes(status);
  });
  const historyRows = useMemo(() => {
    return transfers.filter((row) => {
      const direction = String(row.direction || "").toLowerCase();
      if (historyFilter === "deposit") return direction.includes("deposit") || direction.includes("credit");
      if (historyFilter === "withdraw") return direction.includes("withdraw") || direction.includes("payout");
      return true;
    });
  }, [transfers, historyFilter]);

  function withdrawDestination(kind: "usdt" | "fiat") {
    return kind === "usdt"
      ? address.trim()
      : [bankName, accountName, accountNumber].map((part) => part.trim()).filter(Boolean).join(" / ");
  }

  function reviewWithdrawal(kind: "usdt" | "fiat") {
    const cash = withdrawAmount.trim();
    const destination = withdrawDestination(kind);
    setWithdrawError("");
    if (!cash || !Number.isFinite(Number(cash)) || Number(cash) <= 0) {
      setWithdrawError("Enter an amount greater than zero.");
      setToast("Enter an amount greater than zero.");
      return;
    }
    if (kind === "usdt" && !destination) {
      setWithdrawError("Enter the USDT TRC20 address that should receive this withdrawal.");
      setToast("Enter the USDT TRC20 address.");
      return;
    }
    if (kind === "fiat" && destination.split(" / ").length < 3) {
      setWithdrawError("Enter the bank name, account name, and account number.");
      setToast("Enter the bank details.");
      return;
    }
    if (Number(cash) + WITHDRAW_FEE > availableUsdt) {
      setWithdrawError("That amount plus the 1.30 USDT fee is more than the wallet has available.");
      setToast("Not enough USDT for this withdrawal and fee.");
      return;
    }
    setWithdrawStep("review");
  }

  function closeProcessing() {
    setWithdrawStep("form");
    setWithdrawResult(null);
    setWithdrawError("");
    setWithdrawAmount("");
    setAddress("");
    setBankName("");
    setAccountName("");
    setAccountNumber("");
    setEarned("");
    setWithdrawPin("");
  }

  async function submitWithdrawal(kind: "usdt" | "fiat") {
    const cash = withdrawAmount.trim();
    const destination = withdrawDestination(kind);
    setWithdrawError("");
    setWithdrawBusy(true);
    try {
      if (withdrawPin.trim().length < 4) {
        setWithdrawError("Enter your PIN to approve this withdrawal.");
        setToast("Enter your PIN to approve this withdrawal.");
        setWithdrawBusy(false);
        return;
      }
      const body =
        kind === "usdt"
          ? { method: "usdt", currency: "usdttrc20", amount: cash, address: destination, earned_on: earned, pin: withdrawPin.trim() }
          : { method: "fiat", currency: "usdttrc20", amount: cash, address: destination, pin: withdrawPin.trim() };
      const row = await apiJson<{ amount?: string; address?: string; status?: string; message?: string }>("/api/v1/assets/withdrawals", {
        method: "POST",
        body: JSON.stringify(body),
      });
      const status = String(row.status || "requested");
      setWithdrawResult({
        amount: String(row.amount || cash),
        address: String(row.address || destination),
        status,
        kind,
      });
      const note = row.message || "Withdrawal saved and is under processing.";
      setMessage(note);
      setToast("Withdrawal under processing.");
      setWithdrawStep("processing");
      home.load();
    } catch (err) {
      const detail = err instanceof Error ? err.message : "The withdrawal could not be requested.";
      setWithdrawError(detail);
      setToast(detail);
    } finally {
      setWithdrawBusy(false);
    }
  }

  return (
    <View style={{ flex: 1 }}>
    <Screen>
      {tab === "withdraw" && withdrawStep !== "form" ? null : (
        <>
      <Title title="Wallet" detail="Balances, deposits, and withdrawals in one place." />
      <ErrorText>{home.error}</ErrorText>
      <Notice>{message}</Notice>
        </>
      )}

      {tab === "withdraw" && withdrawStep !== "form" ? null : home.loading && !home.data ? (
        <>
          <SkeletonCard lines={3} />
          <SkeletonGrid tiles={4} />
          <SkeletonCard lines={4} />
        </>
      ) : null}

      {tab === "withdraw" && withdrawStep !== "form" ? null : home.data ? (
        <Card>
          <Label>Estimated balance</Label>
          <Text style={{ color: colors.onSurface, fontSize: 34, fontWeight: "700", letterSpacing: -0.5 }}>{formatAsset(total)}</Text>
          <Muted>Available USDT</Muted>
        </Card>
      ) : null}

      {tab === "withdraw" && withdrawStep !== "form" ? null : (
      <Grid columns={4}>
        {(
          [
            ["overview", "Assets", "pie-chart"],
            ["deposit", "Deposit", "arrow-down-circle"],
            ["withdraw", "Withdraw", "arrow-up-circle"],
            ["history", "History", "time-outline"],
          ] as const
        ).map(([key, label, icon]) => {
          const active = tab === key;
          return (
            <Pressable
              key={key}
              onPress={() => setTab(key)}
              accessibilityRole="tab"
              accessibilityState={{ selected: active }}
              accessibilityLabel={label}
              android_ripple={{ color: "#20D6A033" }}
              style={{
                minHeight: 72,
                borderRadius: 12,
                borderWidth: 1,
                borderColor: active ? colors.smartBlue : colors.line,
                backgroundColor: active ? colors.sapphire : colors.panel,
                alignItems: "center",
                justifyContent: "center",
                gap: 4,
                padding: 8,
              }}
            >
              <Ionicons name={icon} size={20} color={active ? colors.onAccent : colors.lavenderGrey} />
              <Text style={{ color: active ? colors.onAccent : colors.text, fontWeight: "700", fontSize: 12 }}>{label}</Text>
            </Pressable>
          );
        })}
      </Grid>
      )}

      {tab === "overview" ? (
        <>
          <Card>
            <Label>Assets</Label>
            {balances.length ? (
              balances.map((row, index) => (
                <View
                  key={row.currency}
                  style={{
                    flexDirection: "row",
                    justifyContent: "space-between",
                    alignItems: "center",
                    paddingVertical: 10,
                    borderTopWidth: index === 0 ? 0 : 1,
                    borderTopColor: colors.outlineVariant,
                  }}
                >
                  <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
                    <View style={{ width: 36, height: 36, borderRadius: 10, backgroundColor: colors.surface, alignItems: "center", justifyContent: "center" }}>
                      <Text style={{ color: colors.primary, fontWeight: "800" }}>{assetTicker(row.currency).slice(0, 1)}</Text>
                    </View>
                    <View>
                      <Text style={{ color: colors.onSurface, fontSize: 15, fontWeight: "700" }}>{assetTicker(row.currency)}</Text>
                      <Muted>Available</Muted>
                    </View>
                  </View>
                  <Text style={{ color: colors.onSurface, fontSize: 17, fontWeight: "700" }}>{formatAsset(row.available, row.currency)}</Text>
                </View>
              ))
            ) : home.data ? (
              <Muted>No spot balances yet.</Muted>
            ) : null}
          </Card>

          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
            <Label>Recent activity</Label>
            <Button label="History" tone="ghost" block={false} onPress={() => setTab("history")} />
          </View>
          <Card style={{ paddingVertical: 4 }}>
            {transfers.slice(0, 5).length ? (
              transfers.slice(0, 5).map((row, index) => <WalletTransferRow key={String(row.id || index)} row={row} />)
            ) : home.data ? (
              <Muted>No wallet transfers yet.</Muted>
            ) : null}
          </Card>
        </>
      ) : null}

      {tab === "history" ? (
        <>
          <Title title="Transaction history" detail="Deposit and withdraw records." />
          <Grid columns={3}>
            {(
              [
                ["all", "All"],
                ["deposit", "Deposit"],
                ["withdraw", "Withdraw"],
              ] as const
            ).map(([key, label]) => (
              <Pressable
                key={key}
                onPress={() => setHistoryFilter(key)}
                accessibilityRole="button"
                accessibilityState={{ selected: historyFilter === key }}
                style={{
                  minHeight: 44,
                  borderRadius: 22,
                  borderWidth: 1,
                  borderColor: historyFilter === key ? colors.smartBlue : colors.line,
                  backgroundColor: historyFilter === key ? colors.sapphire : colors.panelSoft,
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <Text style={{ color: colors.text, fontWeight: "700" }}>{label}</Text>
              </Pressable>
            ))}
          </Grid>
          {historyRows.length ? historyRows.map((row, index) => <WalletTransferRow key={String(row.id || index)} row={row} detailed />) : <Muted>No matching transactions.</Muted>}
        </>
      ) : null}

      {tab === "deposit" ? (
        <>
          <DepositAddress
            address={shownAddress}
            onCopied={(note) => {
              setMessage(note);
              setToast(note);
            }}
          />
          <Card>
            <Label>Network</Label>
            <Text style={{ color: colors.text, fontWeight: "700" }}>TRC20 · USDT</Text>
            <Muted>Only send USDT on TRON (TRC20). Other networks can lose funds.</Muted>
            <Field label="Optional amount note" value={amount} onChangeText={setAmount} placeholder="Amount you plan to send" keyboardType="decimal-pad" />
            <Button
              label="Confirm deposit request"
              tone="secondary"
              onPress={() =>
                apiJson<{ address?: string }>("/api/v1/assets/deposits", { method: "POST", body: JSON.stringify({ currency: "usdttrc20", amount: amount || "0" }) })
                  .then((row) => {
                    if (row.address) setDepositAddress(row.address);
                    setMessage("Send USDT TRC20 to the address above. Desk is notified.");
                    setToast("Deposit request saved.");
                    home.load();
                  })
                  .catch(() => {
                    setDepositAddress(DEFAULT_USDT_TRC20);
                    setMessage("Use the USDT TRC20 address above, then track your tx hash.");
                    setToast("Use the USDT address above, then track your tx hash.");
                    home.load();
                  })
              }
            />
          </Card>
          <Card>
            <Label>Track deposit</Label>
            <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>Verify on Tronscan</Text>
            <Muted>After you send, paste the transaction hash. We check Tronscan and notify the desk.</Muted>
            <Field label="Transaction hash" value={txHash} onChangeText={setTxHash} placeholder="64-character tx hash" autoCapitalize="none" />
            <Button
              label={trackBusy ? "Checking…" : "Check on Tronscan"}
              onPress={() => {
                setTrackBusy(true);
                apiJson<{ confirmed?: boolean; tronscan_url?: string; status?: string; amount?: string }>(
                  "/api/v1/assets/deposits/track",
                  { method: "POST", body: JSON.stringify({ tx_hash: txHash, amount: amount || null }) },
                )
                  .then((row) => {
                    const state = row.confirmed ? "confirmed" : row.status || "pending";
                    const note = `Deposit ${state} on Tronscan${row.amount ? ` · ${formatAsset(row.amount)}` : ""}.`;
                    setMessage(note);
                    setToast(note);
                    if (row.tronscan_url) {
                      Linking.openURL(row.tronscan_url).catch(() => undefined);
                    }
                    home.load();
                  })
                  .catch((err: Error) => {
                    setMessage(err.message);
                    setToast(err.message);
                  })
                  .finally(() => setTrackBusy(false));
              }}
              disabled={trackBusy || !txHash.trim()}
            />
            <Button
              label="Open Tronscan search"
              tone="ghost"
              onPress={() => {
                const url = txHash.trim()
                  ? `https://tronscan.org/#/transaction/${txHash.trim().replace(/^0x/, "")}`
                  : `https://tronscan.org/#/address/${shownAddress}`;
                Linking.openURL(url).catch(() => {
                  setMessage("Could not open Tronscan.");
                  setToast("Could not open Tronscan.");
                });
              }}
            />
          </Card>
        </>
      ) : null}

      {tab === "withdraw" && withdrawStep === "processing" && withdrawResult ? (
        <>
          <Title title="Withdrawal under processing" detail="Your withdrawal was saved and is waiting to be paid." />
          <Card>
            <Label>Amount</Label>
            <Text style={{ color: colors.text, fontSize: 28, fontWeight: "700" }}>{formatAsset(withdrawResult.amount)}</Text>
            <Row label="Fee" value={`${WITHDRAW_FEE.toFixed(2)} USDT`} />
            <Row label="Total" value={formatAsset(Number(withdrawResult.amount) + WITHDRAW_FEE)} />
            <Row label={withdrawResult.kind === "fiat" ? "Bank details" : "Address"} value={withdrawResult.address} />
            <Muted>{withdrawStatus(withdrawResult.status)}</Muted>
          </Card>
          <Button
            label="Okay"
            onPress={() => {
              closeProcessing();
              setTab("overview");
            }}
          />
          <Button
            label="Dismiss"
            tone="ghost"
            onPress={() => {
              closeProcessing();
              setHistoryFilter("withdraw");
              setTab("history");
            }}
          />
        </>
      ) : null}

      {tab === "withdraw" && withdrawStep === "review" ? (
        <>
          <Title title="Approve withdrawal" detail="Check the amount and address, then approve to save this withdrawal." />
          <Card>
            <Label>Available</Label>
            <Text style={{ color: colors.text, fontSize: 24, fontWeight: "700" }}>{usdt ? formatAsset(usdt.available, usdt.currency) : "0.00 USDT"}</Text>
            <Row label="Amount" value={formatAsset(withdrawAmount)} />
            <Row label="Fee" value={`${WITHDRAW_FEE.toFixed(2)} USDT`} />
            <Row label="Total" value={formatAsset(Number(withdrawAmount) + WITHDRAW_FEE)} />
            <Row label={withdrawKind === "fiat" ? "Bank details" : "Address"} value={withdrawDestination(withdrawKind)} />
          </Card>
          {withdrawError ? (
            <Text style={{ color: colors.text, fontSize: 16, fontWeight: "700" }} accessibilityLiveRegion="polite" accessibilityRole="alert">
              {withdrawError}
            </Text>
          ) : null}
          <Field
            label="PIN"
            value={withdrawPin}
            onChangeText={(value) => setWithdrawPin(value.replace(/\D/g, "").slice(0, 6))}
            placeholder="PIN"
            keyboardType="number-pad"
            secureTextEntry
            autoComplete="off"
            importantForAutofill="no"
          />
          <Button
            label={withdrawBusy ? "Saving…" : "Approve"}
            disabled={withdrawBusy}
            onPress={() => submitWithdrawal(withdrawKind)}
          />
          <Button label="Back" tone="ghost" disabled={withdrawBusy} onPress={() => setWithdrawStep("form")} />
        </>
      ) : null}

      {tab === "withdraw" && withdrawStep === "form" ? (
        <>
          <Title title="Withdraw" detail="Enter the amount and address, then continue to approve." />
          <Card>
            <Label>Available</Label>
            <Text style={{ color: colors.text, fontSize: 24, fontWeight: "700" }}>{usdt ? formatAsset(usdt.available, usdt.currency) : "0.00 USDT"}</Text>
            <Muted>Each withdrawal charges a {WITHDRAW_FEE.toFixed(2)} USDT fee.</Muted>
          </Card>
          <Grid columns={2}>
            <Pressable
              onPress={() => setWithdrawKind("usdt")}
              accessibilityRole="button"
              accessibilityLabel="USDT withdraw"
              accessibilityState={{ selected: withdrawKind === "usdt" }}
              android_ripple={{ color: "#20D6A033" }}
              style={{ minHeight: 72, borderRadius: 12, borderWidth: 1, borderColor: withdrawKind === "usdt" ? colors.smartBlue : colors.line, backgroundColor: colors.panel, padding: 12, alignItems: "center", justifyContent: "center", gap: 6 }}
            >
              <Ionicons name="logo-usd" size={22} color={withdrawKind === "usdt" ? colors.smartBlue : colors.muted} />
              <Text style={{ color: colors.text, fontWeight: "700" }}>USDT</Text>
            </Pressable>
            <Pressable
              onPress={() => setWithdrawKind("fiat")}
              accessibilityRole="button"
              accessibilityLabel="Fiat withdraw"
              accessibilityState={{ selected: withdrawKind === "fiat" }}
              android_ripple={{ color: "#20D6A033" }}
              style={{ minHeight: 72, borderRadius: 12, borderWidth: 1, borderColor: withdrawKind === "fiat" ? colors.smartBlue : colors.line, backgroundColor: colors.panel, padding: 12, alignItems: "center", justifyContent: "center", gap: 6 }}
            >
              <Ionicons name="cash-outline" size={22} color={withdrawKind === "fiat" ? colors.smartBlue : colors.muted} />
              <Text style={{ color: colors.text, fontWeight: "700" }}>Fiat</Text>
            </Pressable>
          </Grid>
          <Field label="Amount" value={withdrawAmount} onChangeText={setWithdrawAmount} placeholder="Withdraw amount" keyboardType="decimal-pad" />
          <Muted>
            Fee {WITHDRAW_FEE.toFixed(2)} USDT
            {withdrawAmount && Number(withdrawAmount) > 0 ? ` · total ${formatAsset(Number(withdrawAmount) + WITHDRAW_FEE)}` : ""}
          </Muted>
          {withdrawKind === "usdt" ? (
            <>
              <Field label="USDT TRC20 address" value={address} onChangeText={setAddress} placeholder="T..." autoCapitalize="none" />
              <Field label="Earned on (if required)" value={earned} onChangeText={setEarned} placeholder="YYYY-MM-DD" />
            </>
          ) : (
            <>
              <Field label="Bank name" value={bankName} onChangeText={setBankName} placeholder="Bank name" />
              <Field label="Account name" value={accountName} onChangeText={setAccountName} placeholder="Account name" />
              <Field label="Account number" value={accountNumber} onChangeText={setAccountNumber} placeholder="Account number" autoCapitalize="none" />
            </>
          )}
          {withdrawError ? (
            <Text style={{ color: colors.text, fontSize: 16, fontWeight: "700" }} accessibilityLiveRegion="polite" accessibilityRole="alert">
              {withdrawError}
            </Text>
          ) : null}
          <Button label="Continue" onPress={() => reviewWithdrawal(withdrawKind)} />
          {openWithdrawals.length ? (
            <Card>
              <Label>Open withdrawals</Label>
              {openWithdrawals.map((row, index) => (
                <WalletTransferRow key={String(row.id || index)} row={row} detailed />
              ))}
            </Card>
          ) : null}
        </>
      ) : null}
    </Screen>
    <Toast message={toast} onHide={hideToast} />
    </View>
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
      {(notes.data || []).slice(0, 8).map((row) => (
        <Card key={row.id}>
          <Text style={{ color: colors.text, fontWeight: "700" }}>{row.title}</Text>
          <Muted>{row.body}</Muted>
        </Card>
      ))}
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

function auditDetail(after: unknown): string {
  if (after == null || after === "") return "";
  if (typeof after === "string") return after;
  if (typeof after !== "object") return String(after);
  const entries = Object.entries(after as Record<string, unknown>)
    .filter(([, v]) => v != null && v !== "")
    .slice(0, 4)
    .map(([k, v]) => `${k.replace(/_/g, " ")} ${typeof v === "object" ? JSON.stringify(v) : String(v)}`);
  return entries.join(" · ");
}

function AuditLogs({ user }: { user: User }) {
  if (!isSystemAdmin(user.roles)) {
    return (
      <Screen>
        <Title title="More" detail="This page is not available." />
      </Screen>
    );
  }
  return <AdminAuditLogs />;
}

function AdminAuditLogs() {
  const remote = useRemote<Record<string, unknown>[]>("/api/v1/audit-logs");
  const rows = remote.data || [];
  return (
    <Screen>
      <Title title="Activity" detail="Recent account activity. Newest first." />
      <ErrorText>{remote.error}</ErrorText>
      {remote.loading && !remote.data ? <SkeletonCard lines={6} /> : null}
      <View style={{ backgroundColor: colors.surface, borderRadius: 14, borderWidth: 1, borderColor: colors.outlineVariant, paddingHorizontal: 12 }}>
        {rows.map((row, index) => {
          const action = textOf(row.action).replace(/_/g, " ");
          const when = row.created_at ? new Date(String(row.created_at)).toLocaleString() : "—";
          const detail = auditDetail(row.after);
          return (
            <View
              key={String(row.id || index)}
              style={{
                borderBottomWidth: index === rows.length - 1 ? 0 : 1,
                borderBottomColor: colors.outlineVariant,
                paddingVertical: 14,
                gap: 4,
              }}
            >
              <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 10, alignItems: "flex-start" }}>
                <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 15, flex: 1, textTransform: "capitalize" }}>{action}</Text>
                <Text style={{ color: colors.onSurfaceVariant, fontSize: 12 }}>{when}</Text>
              </View>
              <Muted>
                {textOf(row.actor_type)} · {textOf(row.entity_type)}
              </Muted>
              {detail ? (
                <Text style={{ color: colors.onSurfaceVariant, fontSize: 13, lineHeight: 18 }} numberOfLines={2}>
                  {detail}
                </Text>
              ) : null}
            </View>
          );
        })}
        {!remote.loading && !rows.length ? <Muted>No log lines.</Muted> : null}
      </View>
      <Button label="Refresh" tone="ghost" onPress={() => remote.load()} />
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

type CoinPlan = {
  id?: string;
  code?: string;
  name?: string;
  price?: string;
  currency?: string;
  multiplier?: string;
  duration_days?: string | number;
  daily_limit?: string;
  benefits?: string;
  free?: boolean | string;
  active?: boolean | string;
  kind?: string;
  speed_daily?: string;
  base_daily?: string;
  enabled?: boolean | string;
};

const COIN_MENU: { page: string; label: string; detail: string; icon: keyof typeof Ionicons.glyphMap }[] = [
  { page: "mine", label: "Mine", detail: "Run miner & earnings", icon: "flash-outline" },
  { page: "wallet", label: "Wallet", detail: "PCoin balance", icon: "wallet-outline" },
  { page: "convert", label: "Convert", detail: "PCoin → USDT", icon: "swap-horizontal-outline" },
  { page: "history", label: "History", detail: "Reward log", icon: "time-outline" },
  { page: "plans", label: "Plans", detail: "Speed upgrades", icon: "ribbon-outline" },
];

function CoinMetric({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <View style={{ flex: 1, minWidth: "30%" }}>
      <Muted>{label}</Muted>
      <Text style={{ color: tone || colors.onSurface, fontWeight: "700", fontSize: 16 }} numberOfLines={1}>
        {value}
      </Text>
    </View>
  );
}

function CoinHero({
  kicker,
  value,
  unit,
  detail,
  accent,
}: {
  kicker: string;
  value: string;
  unit?: string;
  detail?: string;
  accent?: string;
}) {
  return (
    <Card>
      <Label>{kicker}</Label>
      <View style={{ flexDirection: "row", alignItems: "baseline", gap: 8, flexWrap: "wrap" }}>
        <Text style={{ color: accent || colors.onSurface, fontSize: 34, fontWeight: "700", letterSpacing: -0.5 }}>{value}</Text>
        {unit ? <Text style={{ color: colors.onSurfaceVariant, fontSize: 16, fontWeight: "600" }}>{unit}</Text> : null}
      </View>
      {detail ? <Muted>{detail}</Muted> : null}
    </Card>
  );
}

function CoinMenuTile({
  icon,
  label,
  detail,
  onPress,
}: {
  icon: keyof typeof Ionicons.glyphMap;
  label: string;
  detail: string;
  onPress: () => void;
}) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={label} style={{ minHeight: 48 }}>
      <Card style={{ minHeight: 118, justifyContent: "space-between" }}>
        <View style={{ width: 40, height: 40, borderRadius: 12, backgroundColor: colors.surface, alignItems: "center", justifyContent: "center" }}>
          <Ionicons name={icon} size={22} color={colors.primary} />
        </View>
        <View style={{ gap: 2 }}>
          <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 17 }}>{label}</Text>
          <Muted numberOfLines={2}>{detail}</Muted>
        </View>
      </Card>
    </Pressable>
  );
}

function CoinHome({ open }: { open: Open }) {
  const dash = useRemote<{
    wallet?: { available?: string; mined?: string; usdt_available?: string; symbol?: string };
    mining?: { status?: string; rewards?: string; hashrate?: number; symbol?: string };
  }>("/api/v1/chain/dashboard?span=24h", 8000);
  const mining = dash.data?.mining;
  const wallet = dash.data?.wallet;
  const running = mining?.status === "running" || mining?.status === "paused";
  return (
    <Screen>
      <Title title="Project Coin" detail="Mine PCoin, convert to USDT, and move funds to your wallet." />
      <ErrorText>{dash.error}</ErrorText>
      {dash.loading && !dash.data ? <SkeletonCard lines={4} /> : null}
      {dash.data ? (
        <CoinHero
          kicker="Available PCoin"
          value={textOf(wallet?.available ?? "0")}
          unit={wallet?.symbol || mining?.symbol || "PCOIN"}
          detail={running ? "Miner is running" : "Miner is stopped"}
          accent={running ? colors.good : colors.onSurface}
        />
      ) : null}
      {dash.data ? (
        <Card>
          <View style={{ flexDirection: "row", gap: 12 }}>
            <CoinMetric label="Status" value={textOf(mining?.status || "stopped")} tone={running ? colors.good : colors.onSurface} />
            <CoinMetric label="Mined" value={textOf(wallet?.mined || mining?.rewards || "0")} tone={colors.good} />
            <CoinMetric label="Wallet USDT" value={textOf(wallet?.usdt_available || "0")} />
          </View>
        </Card>
      ) : null}
      <Label>Workspace</Label>
      <Grid columns={2}>
        {COIN_MENU.map((item) => (
          <CoinMenuTile key={item.page} icon={item.icon} label={item.label} detail={item.detail} onPress={() => open({ name: "coinPage", page: item.page })} />
        ))}
      </Grid>
    </Screen>
  );
}

function MiningHistoryLog({
  rows,
  dismissed,
  onDismiss,
}: {
  rows: { height?: number; hash?: string; reward?: string; found_at?: string }[];
  dismissed: Set<string>;
  onDismiss: (id: string) => void;
}) {
  const visible = rows.filter((row) => !dismissed.has(String(row.hash || row.height))).slice(0, 5);
  if (!visible.length) return <Muted>No mining log lines.</Muted>;
  return (
    <View style={{ backgroundColor: colors.surface, borderRadius: 12, borderWidth: 1, borderColor: colors.outlineVariant, paddingHorizontal: 10 }}>
      {visible.map((row, index) => {
        const id = String(row.hash || row.height || index);
        return (
          <View
            key={id}
            style={{
              flexDirection: "row",
              gap: 10,
              paddingVertical: 12,
              borderBottomWidth: index === visible.length - 1 ? 0 : 1,
              borderBottomColor: colors.outlineVariant,
              alignItems: "flex-start",
            }}
          >
            <Text style={{ color: colors.primary, fontFamily: Platform.select({ ios: "Menlo", android: "monospace", default: undefined }), fontSize: 12 }}>#{textOf(row.height)}</Text>
            <View style={{ flex: 1, gap: 2 }}>
              <Text style={{ color: colors.good, fontWeight: "700" }}>+{textOf(row.reward)} PCOIN</Text>
              <Text style={{ color: colors.onSurfaceVariant, fontFamily: Platform.select({ ios: "Menlo", android: "monospace", default: undefined }), fontSize: 11 }} numberOfLines={1}>
                {textOf(row.hash)}
              </Text>
              <Muted>{row.found_at ? new Date(row.found_at).toLocaleString() : "—"}</Muted>
            </View>
            <Pressable onPress={() => onDismiss(id)} accessibilityRole="button" accessibilityLabel="Dismiss log" hitSlop={8} style={{ minWidth: 44, minHeight: 44, alignItems: "center", justifyContent: "center" }}>
              <Ionicons name="close" size={18} color={colors.onSurfaceVariant} />
            </Pressable>
          </View>
        );
      })}
    </View>
  );
}

function CoinPage({ page, open }: { page: string; open?: Open }) {
  const mine = useRemote<{
    status?: string;
    hashrate?: number;
    rewards?: string;
    blocks_mined?: number;
    last_reward?: string;
    symbol?: string;
    height?: number;
    duration_seconds?: number;
    history?: { height?: number; hash?: string; reward?: string; found_at?: string }[];
  }>("/api/v1/chain/mining/statistics", page === "mine" || page === "history" ? 4000 : 0);
  const wallet = useRemote<{
    available?: string;
    mined?: string;
    address?: string;
    symbol?: string;
    usdt_available?: string;
    lifetime_earnings?: string;
  }>("/api/v1/chain/wallet", page === "mine" || page === "wallet" || page === "convert" ? 6000 : 0);
  const plans = useRemote<CoinPlan[] | { plans?: CoinPlan[] }>("/api/v1/chain/mining/plans", page === "plans" ? 12000 : 0);
  const hybrid = useRemote<{
    plan?: { name?: string; multiplier?: string };
    speed_daily?: string;
    multiplier?: string;
    detail?: string;
    paused?: boolean;
  }>("/api/v1/chain/mining/hybrid", page === "plans" || page === "mine" ? 12000 : 0);
  const [amount, setAmount] = useState("");
  const [recipient, setRecipient] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState("");
  const [dismissed, setDismissed] = useState<Set<string>>(new Set());

  const planList = useMemo(() => {
    const raw = Array.isArray(plans.data) ? plans.data : plans.data?.plans || [];
    return raw.filter((row) => row.kind !== "server" && row.kind !== "explorer");
  }, [plans.data]);

  async function buyPlan(plan: CoinPlan, method: "wallet" | "invoice") {
    if (!plan.id) return;
    setBusy(`${plan.id}-${method}`);
    setMessage("");
    try {
      const result = await apiJson<{ activated?: boolean; invoice_url?: string; invoice?: { invoice_url?: string }; upgrade?: { plan?: string; multiplier?: string } }>(
        "/api/v1/chain/mining/upgrades",
        { method: "POST", body: JSON.stringify({ plan_id: plan.id, method }) },
      );
      if (result.activated) {
        setMessage(`${result.upgrade?.plan || plan.name || "Plan"} is active.`);
      } else if (result.invoice_url || result.invoice?.invoice_url) {
        setMessage("Invoice created. Plan activates after payment confirms.");
      } else {
        setMessage("Payment waiting. Plan is not active yet.");
      }
      await Promise.all([plans.load(), hybrid.load()]);
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Upgrade failed");
    } finally {
      setBusy("");
    }
  }

  if (page === "mine") {
    const running = mine.data?.status === "running" || mine.data?.status === "paused";
    const symbol = mine.data?.symbol || wallet.data?.symbol || "PCOIN";
    return (
      <Screen>
        <Title title="Mining" detail="See status and earnings, convert PCoin, then send USDT to your wallet." />
        <ErrorText>{mine.error || (wallet.error && !String(wallet.error).toLowerCase().includes("wallet") ? wallet.error : "")}</ErrorText>
        <Notice>{message}</Notice>
        {mine.loading && !mine.data ? <SkeletonCard lines={5} /> : null}

        <CoinHero
          kicker="Miner status"
          value={textOf(mine.data?.status || "stopped").toUpperCase()}
          detail={running ? `${textOf(mine.data?.hashrate || 0)} H/s · height ${textOf(mine.data?.height)}` : "Start to earn PCoin rewards"}
          accent={running ? colors.good : colors.onSurface}
        />

        <Card>
          <View style={{ flexDirection: "row", gap: 12, flexWrap: "wrap" }}>
            <CoinMetric label="Hashrate" value={`${textOf(mine.data?.hashrate || 0)} H/s`} />
            <CoinMetric label="Blocks" value={textOf(mine.data?.blocks_mined || 0)} />
            <CoinMetric label="Session" value={`${Math.floor(Number(mine.data?.duration_seconds || 0) / 60)}m`} />
          </View>
          <Grid columns={2}>
            <Button
              label={busy ? "…" : "Start mining"}
              onPress={() => {
                setBusy("start");
                apiJson("/api/v1/chain/mining/start", { method: "POST", body: "{}" })
                  .then(() => {
                    setMessage("Miner started.");
                    return mine.load();
                  })
                  .catch((err: Error) => setMessage(err.message))
                  .finally(() => setBusy(""));
              }}
              disabled={Boolean(busy) || running}
            />
            <Button
              label="Stop"
              tone="ghost"
              onPress={() => {
                setBusy("stop");
                apiJson("/api/v1/chain/mining/stop", { method: "POST" })
                  .then(() => {
                    setMessage("Miner stopped.");
                    return mine.load();
                  })
                  .catch((err: Error) => setMessage(err.message))
                  .finally(() => setBusy(""));
              }}
              disabled={Boolean(busy) || !running}
            />
          </Grid>
        </Card>

        <CoinHero
          kicker="Lifetime earnings"
          value={textOf(wallet.data?.lifetime_earnings || mine.data?.rewards || "0")}
          unit={symbol}
          detail={`Available ${textOf(wallet.data?.available || "0")} · last reward ${textOf(mine.data?.last_reward || "0")}`}
          accent={colors.good}
        />

        <Card>
          <Label>Convert & send</Label>
          <Muted>Convert PCoin to USDT, then open Wallet to withdraw.</Muted>
          <Row label="Wallet USDT" value={textOf(wallet.data?.usdt_available || "0")} />
          <Field label="PCoin amount" value={amount} onChangeText={setAmount} placeholder="Amount to convert" keyboardType="decimal-pad" />
          <Button
            label={busy === "convert" ? "Converting…" : "Convert to USDT"}
            onPress={() => {
              setBusy("convert");
              apiJson("/api/v1/chain/conversion", { method: "POST", body: JSON.stringify({ amount }) })
                .then(() => {
                  setMessage("Converted. USDT is in your wallet.");
                  setAmount("");
                  return Promise.all([wallet.load(), mine.load()]);
                })
                .catch((err: Error) => setMessage(err.message))
                .finally(() => setBusy(""));
            }}
            disabled={Boolean(busy) || !amount}
          />
          <Grid columns={2}>
            <Button label="Open wallet" tone="secondary" onPress={() => open?.({ name: "wallet" })} />
            <Button label="Plans" tone="ghost" onPress={() => open?.({ name: "coinPage", page: "plans" })} />
          </Grid>
        </Card>

        <Label>Recent rewards</Label>
        <MiningHistoryLog rows={mine.data?.history || []} dismissed={dismissed} onDismiss={(id) => setDismissed((prev) => new Set(prev).add(id))} />
        <Button label="Refresh" tone="ghost" onPress={() => Promise.all([mine.load(), wallet.load()])} />
      </Screen>
    );
  }

  if (page === "history") {
    return (
      <Screen>
        <Title title="Mining history" detail="Reward log · max 5 · dismiss lines you do not need." />
        <ErrorText>{mine.error}</ErrorText>
        {mine.loading && !mine.data ? <SkeletonCard lines={4} /> : null}
        <MiningHistoryLog rows={mine.data?.history || []} dismissed={dismissed} onDismiss={(id) => setDismissed((prev) => new Set(prev).add(id))} />
        <Grid columns={2}>
          <Button label="Restore" tone="ghost" onPress={() => setDismissed(new Set())} />
          <Button label="Refresh" tone="ghost" onPress={() => mine.load()} />
        </Grid>
      </Screen>
    );
  }

  if (page === "wallet") {
    return (
      <Screen>
        <Title title="Coin wallet" detail="PCoin balance from mining rewards." />
        <IncomingAssets kind="mining" />
        <Button label="Transfer assets" tone="ghost" onPress={() => open?.({ name: "transfer" })} />
        <ErrorText>{wallet.error && !String(wallet.error).toLowerCase().includes("no wallet") ? wallet.error : ""}</ErrorText>
        <Notice>{message}</Notice>
        {wallet.loading && !wallet.data ? <SkeletonCard lines={4} /> : null}
        {wallet.data ? (
          <CoinHero kicker="Available" value={textOf(wallet.data.available)} unit={wallet.data.symbol || "PCOIN"} detail={`Lifetime mined ${textOf(wallet.data.mined)}`} />
        ) : (
          <Card>
            <Muted>No coin wallet yet.</Muted>
            <Button
              label="Create coin wallet"
              onPress={() =>
                apiJson("/api/v1/chain/wallet", { method: "POST", body: "{}" })
                  .then(() => {
                    setMessage("Wallet created.");
                    return wallet.load();
                  })
                  .catch((err: Error) => setMessage(err.message))
              }
            />
          </Card>
        )}
        {wallet.data ? (
          <Card>
            <Label>Address</Label>
            <Text style={{ color: colors.onSurface, fontFamily: Platform.select({ ios: "Menlo", android: "monospace", default: undefined }), fontSize: 13 }} selectable>
              {textOf(wallet.data.address)}
            </Text>
          </Card>
        ) : null}
        <Card>
          <Label>Send PCoin</Label>
          <Field label="Recipient" value={recipient} onChangeText={setRecipient} placeholder="Address" autoCapitalize="none" />
          <Field label="Amount" value={amount} onChangeText={setAmount} placeholder="Amount" keyboardType="decimal-pad" />
          <Button
            label="Send"
            onPress={() =>
              apiJson("/api/v1/chain/wallet/send", { method: "POST", body: JSON.stringify({ recipient, amount }) })
                .then(() => {
                  setMessage("Transfer submitted.");
                  setAmount("");
                  return wallet.load();
                })
                .catch((err: Error) => setMessage(err.message))
            }
            disabled={!recipient || !amount}
          />
          <Button label="Convert to USDT" tone="secondary" onPress={() => open?.({ name: "coinPage", page: "convert" })} />
        </Card>
      </Screen>
    );
  }

  if (page === "convert") {
    return (
      <Screen>
        <Title title="Convert" detail="Turn mined PCoin into wallet USDT." />
        <ErrorText>{wallet.error && !String(wallet.error).toLowerCase().includes("wallet") ? wallet.error : ""}</ErrorText>
        <Notice>{message}</Notice>
        <CoinHero kicker="PCoin ready" value={textOf(wallet.data?.available || "0")} unit={wallet.data?.symbol || "PCOIN"} detail={`Wallet USDT ${textOf(wallet.data?.usdt_available || "0")}`} />
        <Card>
          <Field label="PCoin amount" value={amount} onChangeText={setAmount} placeholder="Amount" keyboardType="decimal-pad" />
          <Button
            label={busy ? "Converting…" : "Convert to USDT"}
            onPress={() => {
              setBusy("convert");
              apiJson("/api/v1/chain/conversion", { method: "POST", body: JSON.stringify({ amount }) })
                .then(() => {
                  setMessage("Converted. Open Wallet for USDT.");
                  setAmount("");
                  return wallet.load();
                })
                .catch((err: Error) => setMessage(err.message))
                .finally(() => setBusy(""));
            }}
            disabled={Boolean(busy) || !amount}
          />
          <Button label="Open wallet" tone="ghost" onPress={() => open?.({ name: "wallet" })} />
        </Card>
      </Screen>
    );
  }

  if (page === "plans") {
    return (
      <Screen>
        <Title title="Plans" detail="Full-width mining upgrades. Pick a speed tier." />
        <ErrorText>{plans.error || hybrid.error}</ErrorText>
        <Notice>{message}</Notice>
        {plans.loading && !plans.data ? <SkeletonCard lines={5} /> : null}
        <CoinHero
          kicker="Current plan"
          value={textOf(hybrid.data?.plan?.name || "Free Miner")}
          detail={`${textOf(hybrid.data?.multiplier || hybrid.data?.plan?.multiplier || "1")}x · ~${textOf(hybrid.data?.speed_daily || "10")} PCoin/day`}
          accent={colors.primary}
        />
        {hybrid.data?.paused ? <Muted>Mining is paused. New premium extras wait until mining runs again.</Muted> : null}

        {planList.map((row) => {
          const active = truthy(row.active);
          const free = truthy(row.free);
          const price = free ? "Free" : `${textOf(row.price)} ${row.currency || "USDT"}`;
          const days = Number(row.duration_days || 0);
          return (
            <Card key={String(row.id || row.code || row.name)} style={{ borderColor: active ? colors.primary : colors.outlineVariant, gap: 10 }}>
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <Label>{active ? "Active" : free ? "Included" : "Upgrade"}</Label>
                <Text style={{ color: colors.primary, fontWeight: "700", fontSize: 18 }}>{price}</Text>
              </View>
              <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 24 }}>{textOf(row.name || row.code)}</Text>
              <Text style={{ color: colors.good, fontWeight: "700", fontSize: 16 }}>
                {textOf(row.multiplier || "1")}x · ~{textOf(row.speed_daily || row.base_daily || "10")} PCoin/day
              </Text>
              <Muted>{textOf(row.benefits)}</Muted>
              <View style={{ flexDirection: "row", gap: 12, flexWrap: "wrap" }}>
                <CoinMetric label="Duration" value={days ? `${days} days` : "No expiry"} />
                <CoinMetric label="Daily cap" value={String(row.daily_limit || "0") === "0" ? "None" : textOf(row.daily_limit)} />
              </View>
              {free || active ? (
                <Muted>{active ? "This is your current plan." : "No purchase required."}</Muted>
              ) : (
                <Grid columns={2}>
                  <Button
                    label={busy === `${row.id}-wallet` ? "…" : "Pay wallet"}
                    onPress={() => buyPlan(row, "wallet")}
                    disabled={Boolean(busy)}
                  />
                  <Button
                    label={busy === `${row.id}-invoice` ? "…" : "Invoice"}
                    tone="ghost"
                    onPress={() => buyPlan(row, "invoice")}
                    disabled={Boolean(busy)}
                  />
                </Grid>
              )}
            </Card>
          );
        })}
        {!plans.loading && !planList.length ? <Muted>No mining plans listed.</Muted> : null}
        <Button label="Refresh" tone="ghost" onPress={() => Promise.all([plans.load(), hybrid.load()])} />
      </Screen>
    );
  }

  // Drop unused Project Coin destinations (explorer, analytics, network, servers, rates, settings)
  return (
    <Screen>
      <Title title="Project Coin" />
      <Muted>Explorer and unused coin tools were removed. Use Mine, Wallet, Convert, History, or Plans.</Muted>
      <Grid columns={2}>
        {COIN_MENU.map((item) => (
          <CoinMenuTile key={item.page} icon={item.icon} label={item.label} detail={item.detail} onPress={() => open?.({ name: "coinPage", page: item.page })} />
        ))}
      </Grid>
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
  if (!isSystemAdmin(user.roles)) {
    return (
      <Screen>
        <Title title="More" detail="This page is not available." />
      </Screen>
    );
  }
  return <AdminUsers />;
}

function AdminUsers() {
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
  return (
    <Screen>
      <Title title="Team" detail="People on this Maestro workspace." />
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
          <Field value={amount} onChangeText={setAmount} placeholder="Wallet credit amount" />
          <Button label="Credit wallet" onPress={() => act(`/api/v1/users/${current.id}/wallet`, { amount, currency: "usdttrc20", purpose: "earnings" })} />
        </Card>
      ) : null}
    </Screen>
  );
}

function InvestorEnrollments({ user }: { user: User }) {
  if (!isSystemAdmin(user.roles)) {
    return (
      <Screen>
        <Title title="More" detail="This page is not available." />
      </Screen>
    );
  }
  return <AdminInvestorEnrollments />;
}

function AdminInvestorEnrollments() {
  const rows = useRemote<{ enrollments?: Record<string, string | boolean>[] }>("/api/v1/investor-desk/enrollments", 8000);
  const [refs, setRefs] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const enrollments = rows.data?.enrollments || [];
  return (
    <Screen>
      <Title title="Investor enrollments" detail="People who opted in. Create their Qamar account, then save the account reference here." />
      <ErrorText>{rows.error}</ErrorText>
      <Notice>{message}</Notice>
      {enrollments.length === 0 ? <Muted>No Investor enrollments yet.</Muted> : null}
      {enrollments.map((row) => {
        const userId = String(row.user_id || "");
        return (
          <Card key={userId}>
            <Text style={{ color: colors.text, fontWeight: "700" }}>{textOf(row.full_name) || textOf(row.email)}</Text>
            <Muted>{textOf(row.email)}</Muted>
            <Muted>
              {textOf(row.status)} · funded {textOf(row.funded_amount)} USDT · settled {textOf(row.settled_balance)} USDT
            </Muted>
            <Muted>{row.earning_active ? "Earning is active" : row.earning_starts_at ? `Earning starts ${textOf(row.earning_starts_at)}` : "Waiting for funding"}</Muted>
            <Muted>{row.account_created ? `Qamar account ${textOf(row.broker_ref)}` : "Qamar account not created yet"}</Muted>
            <Field
              label="Qamar account reference"
              value={refs[userId] ?? textOf(row.broker_ref)}
              onChangeText={(value) => setRefs((current) => ({ ...current, [userId]: value }))}
              placeholder="Account number or reference"
            />
            <Button
              label="Save Qamar account"
              onPress={() =>
                apiJson(`/api/v1/investor-desk/enrollments/${userId}/account`, {
                  method: "POST",
                  body: JSON.stringify({ broker_ref: refs[userId] ?? textOf(row.broker_ref) }),
                })
                  .then(() => {
                    setMessage("Qamar account saved.");
                    rows.load();
                  })
                  .catch((err: Error) => setMessage(err.message))
              }
            />
          </Card>
        );
      })}
    </Screen>
  );
}

function BroadcastAdmin({ user }: { user: User }) {
  const live = useRemote<{ active?: boolean; alert?: { title?: string; body?: string } | null }>("/api/v1/broadcast", 8000);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [message, setMessage] = useState("");
  if (!isSystemAdmin(user.roles)) {
    return (
      <Screen>
        <Title title="Send alert" detail="Only managers can send an alert to everyone." />
      </Screen>
    );
  }
  return (
    <Screen>
      <Title title="Send alert" detail="Everyone signed in sees this banner until you clear it." />
      <ErrorText>{live.error}</ErrorText>
      <Notice>{message}</Notice>
      {live.data?.active && live.data.alert ? (
        <Card>
          <Label>Showing now</Label>
          <Text style={{ color: colors.text, fontWeight: "700" }}>{textOf(live.data.alert.title)}</Text>
          <Muted>{textOf(live.data.alert.body)}</Muted>
        </Card>
      ) : (
        <Muted>No alert is showing. The banner stays hidden until you send one.</Muted>
      )}
      <Field label="Title" value={title} onChangeText={setTitle} placeholder="Desk notice" />
      <Field label="Message" value={body} onChangeText={setBody} placeholder="What everyone should see" />
      <Button
        label="Send to everyone"
        onPress={() =>
          apiJson("/api/v1/broadcast", { method: "POST", body: JSON.stringify({ title, body }) })
            .then(() => {
              setMessage("Alert sent. Everyone can see it now.");
              setTitle("");
              setBody("");
              live.load();
            })
            .catch((err: Error) => setMessage(err.message))
        }
      />
      <Button
        label="Clear alert"
        tone="ghost"
        onPress={() =>
          apiJson("/api/v1/broadcast/clear", { method: "POST", body: "{}" })
            .then(() => {
              setMessage("Alert cleared. The banner is hidden.");
              live.load();
            })
            .catch((err: Error) => setMessage(err.message))
        }
      />
    </Screen>
  );
}

function Withdrawals({ user }: { user: User }) {
  if (!isSystemAdmin(user.roles)) {
    return (
      <Screen>
        <Title title="More" detail="This page is not available." />
      </Screen>
    );
  }
  return <AdminWithdrawals />;
}

function AdminWithdrawals() {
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

function Settings({ user, open }: { user: User; open: Open }) {
  const integrations = useRemote<{ name: string; connected: boolean }[]>("/api/v1/integrations");
  const keys = useRemote<{ id?: string; name?: string; created_at?: string; prefix?: string }[] | { keys?: { id?: string; name?: string; created_at?: string; prefix?: string }[] }>("/api/v1/api-keys");
  const [message, setMessage] = useState("");
  const [pinError, setPinError] = useState("");
  const [pinEnabled, setPinEnabled] = useState(false);
  const [pinForm, setPinForm] = useState({ password: "", pin: "", confirm: "" });
  const keyRows = Array.isArray(keys.data) ? keys.data : keys.data?.keys || [];
  const installed = installedVersion();
  useEffect(() => {
    Promise.all([
      apiJson<{ enabled?: boolean }>("/api/v1/auth/pin").catch(() => ({ enabled: false })),
      pinLoginReady(),
    ]).then(([status, localReady]) => {
      const enabled = Boolean(status.enabled);
      setPinEnabled(enabled);
      if (enabled) rememberPinLogin(user.email).catch(() => undefined);
      else if (localReady) forgetPinLogin().catch(() => undefined);
    });
  }, [user.email]);
  async function savePin() {
    setPinError("");
    setMessage("");
    try {
      await apiJson("/api/v1/auth/pin", {
        method: "POST",
        body: JSON.stringify({ pin: pinForm.pin, confirm_pin: pinForm.confirm, password: pinForm.password }),
      });
      await rememberPinLogin(user.email);
      setPinEnabled(true);
      setPinForm({ password: "", pin: "", confirm: "" });
      setMessage("PIN sign-in is on for this phone.");
    } catch (err) {
      setPinError(err instanceof Error ? err.message : "PIN could not be saved");
    }
  }
  return (
    <Screen>
      <Title title="Settings" detail="Connections and access for your account." />
      <Muted>{user.email}</Muted>
      <Notice>{message}</Notice>
      <ErrorText>{integrations.error}</ErrorText>
      <ErrorText>{pinError}</ErrorText>
      <Card>
        <Label>App</Label>
        <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>Maestro {installed.version}</Text>
        <Muted>Build {installed.versionCode || "—"}</Muted>
        <Button label="Updates" onPress={() => open({ name: "updates" })} />
      </Card>
      <Card>
        <Label>PIN sign-in</Label>
        <Text style={{ color: colors.onSurface, fontSize: 18, fontWeight: "700" }}>{pinEnabled ? "On for this phone" : "Off"}</Text>
        <Muted>A 4 to 6 digit PIN is required to sign in and to approve withdrawals on this phone.</Muted>
        <Field
          label="Current password"
          value={pinForm.password}
          onChangeText={(password) => setPinForm({ ...pinForm, password })}
          placeholder="Current password"
          secureTextEntry
          autoComplete="off"
          textContentType="none"
          importantForAutofill="no"
        />
        {pinEnabled ? null : (
          <>
            <Field
              label="PIN"
              value={pinForm.pin}
              onChangeText={(pin) => setPinForm({ ...pinForm, pin: pin.replace(/\D/g, "").slice(0, 6) })}
              placeholder="4 to 6 digits"
              keyboardType="number-pad"
              secureTextEntry
              autoComplete="off"
              importantForAutofill="no"
            />
            <Field
              label="Confirm PIN"
              value={pinForm.confirm}
              onChangeText={(confirm) => setPinForm({ ...pinForm, confirm: confirm.replace(/\D/g, "").slice(0, 6) })}
              placeholder="Confirm PIN"
              keyboardType="number-pad"
              secureTextEntry
              autoComplete="off"
              importantForAutofill="no"
            />
            <Button label="Save PIN" onPress={savePin} />
          </>
        )}
        {pinEnabled ? (
          <>
            <Field
              label="New PIN"
              value={pinForm.pin}
              onChangeText={(pin) => setPinForm({ ...pinForm, pin: pin.replace(/\D/g, "").slice(0, 6) })}
              placeholder="4 to 6 digits"
              keyboardType="number-pad"
              secureTextEntry
              autoComplete="off"
              importantForAutofill="no"
            />
            <Field
              label="Confirm new PIN"
              value={pinForm.confirm}
              onChangeText={(confirm) => setPinForm({ ...pinForm, confirm: confirm.replace(/\D/g, "").slice(0, 6) })}
              placeholder="Confirm PIN"
              keyboardType="number-pad"
              secureTextEntry
              autoComplete="off"
              importantForAutofill="no"
            />
            <Button label="Change PIN" onPress={savePin} />
          </>
        ) : null}
      </Card>
      <Label>Connections</Label>
      {integrations.loading && !integrations.data ? <SkeletonGrid tiles={4} /> : null}
      <Grid columns={2}>
        {(integrations.data || []).map((row) => (
          <Card key={row.name} style={{ minHeight: 96 }}>
            <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 16 }}>{row.name}</Text>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 8, marginTop: 4 }}>
              <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: row.connected ? colors.good : colors.onSurfaceVariant }} />
              <Text style={{ color: row.connected ? colors.good : colors.onSurfaceVariant, fontWeight: "700" }}>{row.connected ? "Connected" : "Not connected"}</Text>
            </View>
          </Card>
        ))}
      </Grid>
      <Label>Access keys</Label>
      {keyRows.length ? (
        keyRows.map((row, index) => (
          <Card key={String(row.id || index)}>
            <Text style={{ color: colors.onSurface, fontWeight: "700" }}>{textOf(row.name || "Key")}</Text>
            <Muted>{row.prefix ? `${row.prefix}…` : textOf(row.id)}</Muted>
            <Muted>{row.created_at ? new Date(row.created_at).toLocaleString() : ""}</Muted>
          </Card>
        ))
      ) : (
        <Muted>No access keys yet.</Muted>
      )}
      <Button
        label="Create access key"
        onPress={() =>
          apiJson<{ api_key: string }>("/api/v1/api-keys", { method: "POST", body: JSON.stringify({ name: "Phone" }) })
            .then((body) => setMessage(`Copy this key now: ${body.api_key}`))
            .catch((err: Error) => setMessage(err.message))
        }
      />
      <Button label="Send test email" tone="ghost" onPress={() => apiJson("/api/v1/email/test", { method: "POST" }).then(() => setMessage("Test email sent.")).catch((err: Error) => setMessage(err.message))} />
      <Button label="Refresh" tone="ghost" onPress={() => Promise.all([integrations.load(), keys.load()])} />
    </Screen>
  );
}

function RecoveryAdmin() {
  const record = useRemote<Record<string, string | boolean | null>>("/api/v1/recovery");
  const [form, setForm] = useState({ email: "", password: "", confirm_password: "", trc20_wallet: "", next_of_kin_name: "", second_next_of_kin_name: "" });
  const [message, setMessage] = useState("");
  const configured = truthy(record.data?.configured);
  return (
    <Screen>
      <Title title="Recovery" detail="Save trusted contacts and a recovery password for this account." />
      <ErrorText>{record.error}</ErrorText>
      <Notice>{message}</Notice>
      {record.loading && !record.data ? <SkeletonCard lines={4} /> : null}
      <Card>
        <Label>Status</Label>
        <Text style={{ color: colors.onSurface, fontSize: 22, fontWeight: "700" }}>{configured ? "Configured" : "Not set up"}</Text>
        <Row label="Email" value={textOf(record.data?.email)} />
        <Row label="TRC20 wallet" value={textOf(record.data?.trc20_wallet)} />
        <Row label="Next of kin" value={textOf(record.data?.next_of_kin_name)} />
        <Row label="Second contact" value={textOf(record.data?.second_next_of_kin_name)} />
        <Row label="Password set" value={truthy(record.data?.password_set) ? "Yes" : "No"} />
        <Row label="Updated" value={record.data?.updated_at ? new Date(String(record.data.updated_at)).toLocaleString() : "—"} />
      </Card>
      <Card>
        <Label>Update recovery</Label>
        <Field label="Email" value={form.email} onChangeText={(email) => setForm({ ...form, email })} placeholder="Recovery email" autoCapitalize="none" keyboardType="email-address" />
        <Field label="Recovery password" value={form.password} onChangeText={(password) => setForm({ ...form, password })} placeholder="New recovery password" secureTextEntry />
        <Field label="Confirm password" value={form.confirm_password} onChangeText={(confirm_password) => setForm({ ...form, confirm_password })} placeholder="Confirm password" secureTextEntry />
        <Field label="TRC20 wallet" value={form.trc20_wallet} onChangeText={(trc20_wallet) => setForm({ ...form, trc20_wallet })} placeholder="T…" autoCapitalize="none" />
        <Field label="Next of kin" value={form.next_of_kin_name} onChangeText={(next_of_kin_name) => setForm({ ...form, next_of_kin_name })} placeholder="Full name" />
        <Field label="Second contact" value={form.second_next_of_kin_name} onChangeText={(second_next_of_kin_name) => setForm({ ...form, second_next_of_kin_name })} placeholder="Full name" />
        <Button
          label="Save recovery"
          onPress={() =>
            apiJson("/api/v1/recovery", { method: "PUT", body: JSON.stringify(form) })
              .then(() => {
                setMessage("Recovery details saved.");
                return record.load();
              })
              .catch((err: Error) => setMessage(err.message))
          }
        />
      </Card>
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
      <Title title="Welcome setup" detail={status.data?.complete ? "You’re all set." : "A few short steps to get Maestro ready."} />
      <Notice>{message}</Notice>
      {status.data?.mfa_secret ? <Muted>Authenticator key: {status.data.mfa_secret}</Muted> : null}
      <Field label="Country" value={country} onChangeText={setCountry} placeholder="Country" />
      <Field label="Phone" value={phone} onChangeText={setPhone} placeholder="Phone number" />
      <Field label="Email" value={email} onChangeText={setEmail} placeholder="Your email" autoCapitalize="none" keyboardType="email-address" />
      <Field label="Authenticator code" value={totp} onChangeText={setTotp} placeholder="6-digit code" />
      <Button
        label="Finish setup"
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
      <Muted>{home.data?.application?.review_note || "Thanks for applying. Trading opens after your application is approved."}</Muted>
    </Screen>
  );
}

function More({
  user,
  open,
  signOut,
  updateAvailable = false,
  unreadNotices = 0,
}: {
  user: User;
  open: Open;
  signOut: () => void;
  updateAvailable?: boolean;
  unreadNotices?: number;
}) {
  const admin = isSystemAdmin(user.roles);
  const system = useRemote<{ enabled?: Record<string, boolean> }>("/api/v1/system");
  const accounts = useRemote<{ id: string; connection_method?: string }[]>("/api/v1/accounts");
  const enabled = system.data?.enabled;
  const pocketAccount = (accounts.data || []).find((row) => row.connection_method === "pocketoption");
  const items: [string, string, DeskRoute, keyof typeof Ionicons.glyphMap][] = [
    ["Journal", "Notes and trade history", { name: "journal" }, "book-outline"],
    ["Linked wallets", "Addresses connected to this phone", { name: "funds" }, "hardware-chip-outline"],
    ["Alerts", "Price and account alerts", { name: "alerts" }, "notifications-outline"],
    ["Investor", "Broker program and withdrawals", { name: "investor" }, "briefcase-outline"],
    ["Transfer assets", "Move funds between accounts", { name: "transfer" }, "swap-horizontal"],
    ["Support", "Help and contact", { name: "support" }, "help-circle-outline"],
    ["Notifications", "Messages sent to you", { name: "inbox" }, "notifications-outline"],
    ["Notification setup", "Email, WhatsApp, and Telegram", { name: "notify" }, "options-outline"],
    ["Telegram", "Chat connection", { name: "telegram" }, "paper-plane-outline"],
    ["Settings", "PIN, connections, and access", { name: "settings" }, "settings-outline"],
    ["Software", "Privacy and terms", { name: "software" }, "phone-portrait-outline"],
    ["Updates", "Install the latest Maestro build", { name: "updates" }, "cloud-download-outline"],
    ["Setup", "Finish account setup", { name: "setup" }, "construct-outline"],
  ];
  if (enabled?.blockchain !== false) items.splice(3, 0, ["Contracts", "Open contract positions", { name: "contracts" }, "document-outline"]);
  if (enabled?.mining !== false) items.splice(3, 0, ["Project Coin", "Mining and coin balance", { name: "coin" }, "logo-bitcoin"]);
  if (enabled?.metaapi !== false) items.splice(3, 0, ["Trades", "Live positions and charts", { name: "trades" }, "stats-chart-outline"]);
  if (enabled?.pocketoption !== false) items.splice(3, 0, ["Pocket Option", "Strategy bot and account", { name: "pocket" }, "timer-outline"]);
  if (flashYieldVisible(user) && enabled?.flash_yield !== false) items.splice(3, 0, ["Flash Yield", "Path value and holds", { name: "flash" }, "flash-outline"]);
  if (user.rewards?.visible) items.unshift(["Maestro Rewards", "Points and rewards", { name: "rewards" }, "gift-outline"]);
  if (admin) {
    items.push(
      ["Team", "Users and roles", { name: "users" }, "people-outline"],
      ["Investor enrollments", "People who joined Investor", { name: "investorEnrollments" }, "briefcase-outline"],
      ["Send alert", "Broadcast a notice", { name: "broadcast" }, "megaphone-outline"],
      ...(isOwnerAdmin(user) ? [["Phone notices", "Push messages to phones", { name: "adminPush" }, "notifications-outline"] as [string, string, DeskRoute, keyof typeof Ionicons.glyphMap]] : []),
      ["Withdrawals", "Review withdrawal requests", { name: "withdrawals" }, "arrow-up-circle-outline"],
      ["Recovery", "Account recovery tools", { name: "recovery" }, "key-outline"],
      ["Activity", "Recent system actions", { name: "audit" }, "time-outline"],
    );
  }
  const firstName = (user.full_name || "").trim().split(/\s+/)[0];
  return (
    <Screen flush>
      <View style={{ paddingHorizontal: 16, paddingBottom: 8 }}>
        <Title title="More" detail={firstName ? `Hi ${firstName}` : user.email} />
      </View>
      {items.map(([label, detail, route, icon]) => (
        <MenuRow
          key={label}
          icon={icon}
          title={label}
          detail={detail}
          badge={
            label === "Updates" && updateAvailable
              ? "Update"
              : label === "Notifications" && unreadNotices
                ? unreadNotices > 99
                  ? "99+"
                  : String(unreadNotices)
                : undefined
          }
          accessibilityLabel={
            label === "Updates" && updateAvailable
              ? "Updates, update available"
              : label === "Notifications" && unreadNotices
                ? `Notifications, ${unreadNotices} unread`
                : label
          }
          onPress={() => {
            if (label === "Pocket Option" && pocketAccount) {
              open({ name: "account", id: pocketAccount.id });
              return;
            }
            open(route);
          }}
        />
      ))}
      <MenuRow icon="log-out-outline" title="Sign out" detail="Leave this phone session" onPress={signOut} />
    </Screen>
  );
}
