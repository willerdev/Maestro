import { useMemo, useRef, useState } from "react";
import { Text, View } from "react-native";
import { WebView, type WebViewMessageEvent } from "react-native-webview";
import { apiJson } from "./api";
import { Button, Card, ErrorText, Field, Label, Muted, Notice, Screen, Title } from "./ui";
import { colors } from "./theme";

const LOGIN_URL = "https://pocketoption.com/en/login";
const DEMO_URL = "https://pocketoption.com/en/cabinet/demo-quick-high-low/";
const REAL_URL = "https://pocketoption.com/en/cabinet/quick-high-low/";

const CAPTURE_SCRIPT = `
(function () {
  if (window.__maestroPocket) return;
  window.__maestroPocket = true;
  function post(payload) {
    try {
      var text = typeof payload === "string" ? payload : "";
      if (!text) return;
      if (text.indexOf('42["auth"') !== 0 && text.indexOf('42["successauth"') !== 0 && text.indexOf("balance") === -1 && text.indexOf("Balance") === -1) return;
      window.ReactNativeWebView.postMessage(JSON.stringify({ frame: text.slice(0, 4000) }));
    } catch (err) {}
  }
  function read(data) {
    if (typeof data === "string") {
      post(data);
      return;
    }
    if (data && typeof data.arrayBuffer === "function") {
      data.arrayBuffer().then(function (buf) {
        try { post(new TextDecoder().decode(buf)); } catch (err) {}
      }).catch(function () {});
      return;
    }
    if (data && data.byteLength) {
      try { post(new TextDecoder().decode(data)); } catch (err) {}
    }
  }
  var Orig = window.WebSocket;
  if (!Orig) return;
  function Wrapped(url, protocols) {
    var socket = protocols === undefined ? new Orig(url) : new Orig(url, protocols);
    var send = socket.send;
    socket.send = function (data) {
      read(data);
      return send.apply(socket, arguments);
    };
    socket.addEventListener("message", function (event) { read(event.data); });
    return socket;
  }
  Wrapped.prototype = Orig.prototype;
  Wrapped.CONNECTING = Orig.CONNECTING;
  Wrapped.OPEN = Orig.OPEN;
  Wrapped.CLOSING = Orig.CLOSING;
  Wrapped.CLOSED = Orig.CLOSED;
  window.WebSocket = Wrapped;
})();
true;
`;

type Book = { uid?: string; balance?: string; currency?: string } | null;

type Capture = {
  status: string;
  detail: string;
  uid: string;
  preferred_mode?: string;
  demo: Book;
  real: Book;
};

export function PocketOptionScreen({
  openAccount,
  accountId,
}: {
  openAccount: (id: string) => void;
  accountId?: string;
}) {
  const [mode, setMode] = useState<"demo" | "real">("demo");
  const [alias, setAlias] = useState("");
  const [browsing, setBrowsing] = useState(false);
  const [page, setPage] = useState(LOGIN_URL);
  const [capture, setCapture] = useState<Capture | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const seen = useRef(new Set<string>());
  const checking = useRef(false);
  const captured = useRef(false);
  const steered = useRef(false);

  const cabinet = mode === "demo" ? DEMO_URL : REAL_URL;

  function remember(frame: string) {
    if (!frame || seen.current.has(frame)) return;
    seen.current.add(frame);
    const next = [...seen.current].slice(-24);
    if (frame.startsWith('42["auth"') && !steered.current) {
      steered.current = true;
      setPage(cabinet);
    }
    void verify(next);
  }

  async function verify(next: string[]) {
    if (checking.current || captured.current) return;
    const hasAuth = next.some((frame) => frame.startsWith('42["auth"') || frame.startsWith('42["successauth"'));
    if (!hasAuth) return;
    checking.current = true;
    try {
      const body = await apiJson<Capture>("/api/v1/connections/pocketoption/session", {
        method: "POST",
        body: JSON.stringify({ mode, platform: "pocketoption", frames: next }),
      });
      captured.current = true;
      setCapture(body);
      setMessage(body.detail || "Pocket Option is signed in.");
      setError("");
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Waiting for the Pocket Option book.");
    } finally {
      checking.current = false;
    }
  }

  function onMessage(event: WebViewMessageEvent) {
    try {
      const body = JSON.parse(event.nativeEvent.data) as { frame?: string };
      if (body.frame) remember(body.frame);
    } catch {
      /* ignore pages that post something else */
    }
  }

  function start() {
    seen.current = new Set();
    checking.current = false;
    captured.current = false;
    steered.current = false;
    setCapture(null);
    setError("");
    setMessage("Sign in on Pocket Option. Maestro reads the book after the session is captured.");
    setPage(LOGIN_URL);
    setBrowsing(true);
  }

  async function save() {
    const savedFrames = [...seen.current].slice(-24);
    if (!savedFrames.length) return;
    setBusy(true);
    setError("");
    try {
      if (accountId) {
        await apiJson(`/api/v1/accounts/${accountId}/pocketoption/session`, {
          method: "POST",
          body: JSON.stringify({ mode, platform: "pocketoption", frames: savedFrames }),
        });
        openAccount(accountId);
        return;
      }
      const created = await apiJson<{ id: string }>("/api/v1/accounts", {
        method: "POST",
        body: JSON.stringify({
          display_name: alias || "Pocket Option",
          account_number: capture?.uid || "pocketoption",
          broker: "Pocket Option",
          server: mode,
          connection_method: "pocketoption",
          currency: "USD",
          leverage: "1",
          trading_day_timezone: "UTC",
          credentials: {
            pocket_mode: mode,
            options_platform: "pocketoption",
            pocket_frames: savedFrames,
          },
        }),
      });
      openAccount(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Pocket Option could not be connected");
    } finally {
      setBusy(false);
    }
  }

  const bookLine = useMemo(() => {
    if (!capture) return "";
    const chosen = mode === "demo" ? capture.demo : capture.real;
    if (!chosen?.balance || chosen.balance === "—") return capture.detail;
    return `${mode === "demo" ? "Demo" : "Real"} ${chosen.balance} ${chosen.currency || "USD"}`;
  }, [capture, mode]);

  if (browsing) {
    return (
      <View style={{ flex: 1, backgroundColor: colors.background }}>
        <View style={{ paddingHorizontal: 16, paddingTop: 8, gap: 8 }}>
          <Title title={accountId ? "Sign in again" : "Pocket Option"} detail={mode === "demo" ? "Demo book" : "Real book"} />
          <ErrorText>{error}</ErrorText>
          <Notice>{message}</Notice>
          {bookLine ? <Muted>{bookLine}</Muted> : null}
          {capture?.status === "captured" ? (
            <Button label={busy ? "Saving…" : accountId ? "Save this sign-in" : "Save Pocket Option"} onPress={save} disabled={busy} />
          ) : null}
        </View>
        <WebView
          source={{ uri: page }}
          style={{ flex: 1, marginTop: 8 }}
          originWhitelist={["https://*", "http://*"]}
          javaScriptEnabled
          domStorageEnabled
          sharedCookiesEnabled
          thirdPartyCookiesEnabled
          setSupportMultipleWindows={false}
          injectedJavaScriptBeforeContentLoaded={CAPTURE_SCRIPT}
          onMessage={onMessage}
        />
      </View>
    );
  }

  return (
    <Screen>
      <Title
        title={accountId ? "Sign in again" : "Pocket Option"}
        detail="Choose Demo or Real, then sign in on Pocket Option. Maestro keeps that session on the server."
      />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>
      <Card>
        <Label>Book</Label>
        <Button label={mode === "demo" ? "Demo selected" : "Use Demo"} tone={mode === "demo" ? "primary" : "ghost"} onPress={() => setMode("demo")} />
        <Button label={mode === "real" ? "Real selected" : "Use Real"} tone={mode === "real" ? "primary" : "ghost"} onPress={() => setMode("real")} />
        {accountId ? null : <Field label="Alias" value={alias} onChangeText={setAlias} placeholder="Pocket Option" />}
        <Button label="Sign in on Pocket Option" onPress={start} />
      </Card>
      <Text style={{ color: colors.onSurfaceVariant }}>The Pocket Option password stays on Pocket Option. Maestro stores the signed-in session.</Text>
    </Screen>
  );
}
