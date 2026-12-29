import { useCallback, useEffect, useState } from "react";
import { BackHandler, Platform, Pressable, StatusBar as RNStatusBar, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { StatusBar } from "expo-status-bar";
import { apiJson, bootSession, clearSession, hasAccessToken, restoreSession, setAuthHandlers, type User } from "./api";
import { ForgotScreen, JoinScreen, LicenseScreen, LoginScreen, PinSetupScreen, RecoverScreen, RegisterScreen, ResetScreen } from "./AuthScreens";
import { DeskRoute, DeskScreen } from "./DeskScreens";
import { MaestroLogoMark } from "./MaestroLogo";
import { OnboardingScreens, ONBOARDING_KEY } from "./OnboardingScreens";
import { SplashScreen } from "./SplashScreen";
import { UpdatesScreen } from "./UpdatesScreen";
import { fetchAppUpdate, installedVersion, needsForceUpdate, needsUpdate } from "./appUpdate";
import { rememberPinLogin } from "./pin";
import { readStore } from "./storage";
import { colors } from "./theme";
import { Badge } from "./ui";
import { BroadcastBanner, type BroadcastAlert } from "./BroadcastBanner";
import { listenForPush, registerPush, reportAppVersion, unregisterPush } from "./push";
import { clearTradesCache, startTradesWatch, stopTradesWatch } from "./tradesCache";
import { clearPageCache, prefetchPages } from "./pageCache";

const DESK_ROLES = ["SUPER_ADMIN", "ADMIN", "RISK_MANAGER", "TRADER", "VIEWER"];
const SPLASH_MS = 1800;

function homeFor(roles: string[]): DeskRoute {
  if (roles.some((role) => DESK_ROLES.includes(role))) return { name: "dashboard" };
  if (roles.includes("INVESTOR")) return { name: "investor" };
  if (roles.includes("PORTAL_TRADER")) return { name: "trader" };
  return { name: "pending" };
}

const ACCOUNT_ROUTES = new Set(["accounts", "account", "rules", "newAccount", "riskRules"]);
const TRADES_ROUTES = new Set(["copy", "trades"]);
const WALLET_ROUTES = new Set(["wallet", "assets"]);

function tabIsActive(label: string, route: DeskRoute, home: DeskRoute) {
  if (label === "Home") return route.name === home.name;
  if (label === "Accounts") return ACCOUNT_ROUTES.has(route.name);
  if (label === "Trades") return TRADES_ROUTES.has(route.name);
  if (label === "Wallet") return WALLET_ROUTES.has(route.name);
  if (label === "More") {
    return route.name !== home.name && !ACCOUNT_ROUTES.has(route.name) && !TRADES_ROUTES.has(route.name) && !WALLET_ROUTES.has(route.name);
  }
  return false;
}

export function MaestroApp() {
  const [splash, setSplash] = useState(true);
  const [ready, setReady] = useState(false);
  const [showOnboarding, setShowOnboarding] = useState(false);
  const [authScreen, setAuthScreen] = useState("login");
  const [user, setUser] = useState<User | null>(null);
  const [needsLicense, setNeedsLicense] = useState(false);
  const [route, setRoute] = useState<DeskRoute>({ name: "dashboard" });
  const [history, setHistory] = useState<DeskRoute[]>([]);
  const [bootError, setBootError] = useState("");
  const [forceUpdate, setForceUpdate] = useState(false);
  const [needsPin, setNeedsPin] = useState(false);
  const [updateAvailable, setUpdateAvailable] = useState(false);
  const [unreadNotices, setUnreadNotices] = useState(0);
  const [broadcast, setBroadcast] = useState<BroadcastAlert | null>(null);

  const openRoute = useCallback((next: DeskRoute) => {
    setHistory((stack) => [...stack, route]);
    setRoute(next);
  }, [route]);

  const goBack = useCallback(() => {
    setHistory((stack) => {
      const previous = stack[stack.length - 1];
      if (!previous) return stack;
      setRoute(previous);
      return stack.slice(0, -1);
    });
  }, []);

  useEffect(() => {
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      if (!history.length) return false;
      goBack();
      return true;
    });
    return () => sub.remove();
  }, [goBack, history.length]);

  const signOut = useCallback(async () => {
    await unregisterPush();
    try {
      await apiJson("/api/v1/auth/logout", { method: "POST" });
    } catch {
      /* local sign-out still clears the phone session */
    }
    await clearSession();
    stopTradesWatch();
    await clearTradesCache();
    await clearPageCache();
    setUser(null);
    setNeedsLicense(false);
    setNeedsPin(false);
    setAuthScreen("login");
  }, []);

  const loadMe = useCallback(async () => {
    const me = await apiJson<User>("/api/v1/auth/me");
    setUser(me);
    if (!me.licensed) {
      setNeedsLicense(true);
      return;
    }
    setNeedsLicense(false);
    try {
      const pin = await apiJson<{ enabled?: boolean }>("/api/v1/auth/pin");
      setNeedsPin(!pin.enabled);
      if (pin.enabled) await rememberPinLogin(me.email);
    } catch {
      setNeedsPin(true);
    }
    try {
      const setup = await apiJson<{ complete: boolean }>("/api/v1/setup/status");
      const next = !setup.complete && me.roles.some((role) => DESK_ROLES.includes(role)) ? { name: "setup" as const } : homeFor(me.roles || []);
      setHistory([]);
      setRoute(next);
    } catch {
      setHistory([]);
      setRoute(homeFor(me.roles || []));
    }
  }, []);

  useEffect(() => {
    setAuthHandlers({
      license: () => setNeedsLicense(true),
      signedOut: () => {
        setUser(null);
        setAuthScreen("login");
      },
    });
    const started = Date.now();
    (async () => {
      const seen = await readStore(ONBOARDING_KEY);
      setShowOnboarding(seen !== "1");
      await bootSession();
      try {
        const update = await fetchAppUpdate();
        const installed = installedVersion().versionCode;
        setForceUpdate(needsForceUpdate(update, installed));
        setUpdateAvailable(needsUpdate(update, installed));
      } catch {
        setForceUpdate(false);
        setUpdateAvailable(false);
      }
      if (!hasAccessToken()) await restoreSession();
      if (hasAccessToken()) {
        try {
          await loadMe();
        } catch (err) {
          setBootError(err instanceof Error ? err.message : "Couldn’t reach Maestro. Try again in a moment.");
        }
      }
      const wait = Math.max(0, SPLASH_MS - (Date.now() - started));
      if (wait) await new Promise((resolve) => setTimeout(resolve, wait));
      setReady(true);
      setSplash(false);
    })();
  }, [loadMe]);

  useEffect(() => {
    if (!user) {
      setUnreadNotices(0);
      setBroadcast(null);
      stopTradesWatch();
      return;
    }
    startTradesWatch();
    prefetchPages(["/api/v1/dashboard/summary", "/api/v1/operating-status", "/api/v1/accounts", "/api/v1/assets", "/api/v1/notify/prefs"]);
    let cancelled = false;
    async function refreshDeskFlags() {
      try {
        const update = await fetchAppUpdate();
        if (cancelled) return;
        const installed = installedVersion().versionCode;
        setForceUpdate(needsForceUpdate(update, installed));
        setUpdateAvailable(needsUpdate(update, installed));
      } catch {
        /* keep the last known update flag */
      }
      try {
        const notes = await apiJson<{ read_at?: string | null }[]>("/api/v1/notifications");
        if (cancelled) return;
        setUnreadNotices(Array.isArray(notes) ? notes.filter((row) => !row.read_at).length : 0);
      } catch {
        if (!cancelled) setUnreadNotices(0);
      }
      try {
        const live = await apiJson<{ active?: boolean; alert?: BroadcastAlert | null }>("/api/v1/broadcast");
        if (cancelled) return;
        setBroadcast(live.active && live.alert ? live.alert : null);
      } catch {
        if (!cancelled) setBroadcast(null);
      }
    }
    refreshDeskFlags();
    const timer = setInterval(refreshDeskFlags, 15000);
    registerPush().catch(() => undefined);
    reportAppVersion().catch(() => undefined);
    const stopPush = listenForPush(() => {
      refreshDeskFlags();
    });
    return () => {
      cancelled = true;
      clearInterval(timer);
      stopPush();
      stopTradesWatch();
    };
  }, [user, route.name]);

  async function afterAuth() {
    setBootError("");
    try {
      await loadMe();
    } catch (err) {
      setBootError(err instanceof Error ? err.message : "Signed in, but Maestro didn’t respond. Try again.");
    }
  }

  const top = Platform.OS === "android" ? RNStatusBar.currentHeight || 0 : 48;

  if (splash || !ready) {
    return (
      <View style={{ flex: 1, backgroundColor: colors.bg }}>
        <StatusBar style="light" />
        <SplashScreen />
      </View>
    );
  }

  if (showOnboarding && !user) {
    return (
      <View style={{ flex: 1, backgroundColor: colors.bg, paddingTop: top }}>
        <StatusBar style="light" />
        <OnboardingScreens onDone={() => setShowOnboarding(false)} />
      </View>
    );
  }

  if (forceUpdate) {
    return (
      <View style={{ flex: 1, backgroundColor: colors.bg, paddingTop: top }}>
        <StatusBar style="light" />
        <UpdatesScreen force />
      </View>
    );
  }

  if (!user) {
    return (
      <View style={{ flex: 1, backgroundColor: colors.bg, paddingTop: top }}>
        <StatusBar style="light" />
        {bootError ? <Text style={{ color: colors.danger, padding: 16 }}>{bootError}</Text> : null}
        {authScreen === "register" ? <RegisterScreen go={setAuthScreen} onAuthed={afterAuth} /> : null}
        {authScreen === "join" ? <JoinScreen go={setAuthScreen} onAuthed={afterAuth} /> : null}
        {authScreen === "forgot" ? <ForgotScreen go={setAuthScreen} /> : null}
        {authScreen === "reset" ? <ResetScreen go={setAuthScreen} /> : null}
        {authScreen === "recover" ? <RecoverScreen go={setAuthScreen} /> : null}
        {authScreen === "login" ? <LoginScreen go={setAuthScreen} onAuthed={afterAuth} /> : null}
      </View>
    );
  }

  if (needsLicense) {
    return (
      <View style={{ flex: 1, backgroundColor: colors.bg, paddingTop: top }}>
        <StatusBar style="light" />
        <BroadcastBanner alert={broadcast} />
        <LicenseScreen onLicensed={afterAuth} onSignOut={signOut} />
      </View>
    );
  }

  if (needsPin) {
    return (
      <View style={{ flex: 1, backgroundColor: colors.bg, paddingTop: top }}>
        <StatusBar style="light" />
        <PinSetupScreen
          email={user.email}
          onDone={() => {
            setNeedsPin(false);
          }}
        />
      </View>
    );
  }

  const tabs: [string, DeskRoute, keyof typeof Ionicons.glyphMap][] = [
    ["Home", homeFor(user.roles || []), "home"],
    ["Accounts", { name: "accounts" }, "briefcase"],
    ["Trades", { name: "trades" }, "stats-chart"],
    ["Wallet", { name: "wallet" }, "wallet"],
    ["More", { name: "more" }, "grid"],
  ];
  const deskUser = (user.roles || []).some((role) => DESK_ROLES.includes(role));
  const canGoBack = history.length > 0;

  return (
    <View style={{ flex: 1, backgroundColor: colors.bg, paddingTop: top }}>
      <StatusBar style="light" />
      <View style={{ paddingHorizontal: 8, paddingBottom: 8, flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        {canGoBack ? (
          <Pressable
            onPress={goBack}
            accessibilityRole="button"
            accessibilityLabel="Back"
            android_ripple={{ color: "#20D6A033" }}
            style={{ minHeight: 48, minWidth: 48, alignItems: "center", justifyContent: "center" }}
          >
            <Ionicons name="arrow-back" size={24} color={colors.text} />
          </Pressable>
        ) : (
          <View style={{ minWidth: 48 }} />
        )}
        <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
          <MaestroLogoMark size={28} />
          <Text style={{ color: colors.text, fontWeight: "700", fontSize: 18 }}>Maestro</Text>
        </View>
        <View style={{ minWidth: 48 }} />
      </View>
      <BroadcastBanner alert={broadcast} />
      <View style={{ flex: 1 }}>
        <DeskScreen
          route={route}
          user={user}
          open={openRoute}
          signOut={signOut}
          updateAvailable={updateAvailable}
          unreadNotices={unreadNotices}
        />
      </View>
      {deskUser ? (
        <View style={{ flexDirection: "row", minHeight: 72, borderTopWidth: 1, borderTopColor: colors.line, backgroundColor: colors.panel, paddingBottom: 6 }}>
          {tabs.map(([label, target, icon]) => {
            const active = tabIsActive(label, route, homeFor(user.roles || []));
            const color = active ? colors.primary : colors.inactive;
            const iconColor = active ? colors.primary : colors.inactive;
            return (
              <Pressable
                key={label}
                onPress={() => {
                  setHistory([]);
                  setRoute(target);
                }}
                accessibilityRole="tab"
                accessibilityLabel={
                  label === "More" && updateAvailable
                    ? "More, update available"
                    : label === "More" && unreadNotices
                      ? `More, ${unreadNotices} unread notifications`
                      : label
                }
                accessibilityState={{ selected: active }}
                android_ripple={{ color: "#20D6A033" }}
                style={{
                  flex: 1,
                  minHeight: 72,
                  alignItems: "center",
                  justifyContent: "center",
                  gap: 4,
                }}
              >
                <View>
                  <Ionicons name={icon} size={24} color={iconColor} />
                  {label === "More" && updateAvailable ? (
                    <View style={{ position: "absolute", top: -8, right: -28 }}>
                      <Badge label="Update" />
                    </View>
                  ) : label === "More" && unreadNotices ? (
                    <View style={{ position: "absolute", top: -6, right: -14 }}>
                      <Badge label={unreadNotices > 99 ? "99+" : String(unreadNotices)} />
                    </View>
                  ) : null}
                </View>
                <Text style={{ color, fontWeight: active ? "800" : "600", fontSize: 12 }}>{label}</Text>
                <View
                  style={{
                    width: 22,
                    height: 3,
                    borderRadius: 2,
                    backgroundColor: active ? colors.primary : "transparent",
                  }}
                />
              </Pressable>
            );
          })}
        </View>
      ) : null}
    </View>
  );
}
