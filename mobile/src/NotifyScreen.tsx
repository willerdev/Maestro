import { useEffect, useState } from "react";
import { Text } from "react-native";
import { apiJson } from "./api";
import { registerPush } from "./push";
import { Button, Card, ErrorText, Field, Label, Muted, Notice, Screen, Title } from "./ui";
import { colors } from "./theme";

type Prefs = {
  phone: string;
  whatsapp_alerts: boolean;
  trade_alerts: boolean;
  whatsapp_ready: boolean;
  email_alerts?: boolean;
  email_ready?: boolean;
  email?: string;
  email_from?: string;
  email_configured?: boolean;
};
type TelegramNotice = { connected: boolean; app_id: string; chat_id: string; api_hash_set: boolean; bot_token_set: boolean };

export function NotifyScreen() {
  const [prefs, setPrefs] = useState<Prefs | null>(null);
  const [telegram, setTelegram] = useState<TelegramNotice | null>(null);
  const [phone, setPhone] = useState("");
  const [appId, setAppId] = useState("");
  const [apiHash, setApiHash] = useState("");
  const [botToken, setBotToken] = useState("");
  const [chatId, setChatId] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      const [nextPrefs, nextTelegram] = await Promise.all([
        apiJson<Prefs>("/api/v1/notify/prefs"),
        apiJson<TelegramNotice>("/api/v1/telegram/notify"),
      ]);
      setPrefs(nextPrefs);
      setTelegram(nextTelegram);
      setPhone(nextPrefs.phone || "");
      setAppId(nextTelegram.app_id || "");
      setChatId(nextTelegram.chat_id || "");
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Notification setup could not be loaded");
    }
  }

  useEffect(() => {
    load();
  }, []);

  const emailReady = Boolean(prefs?.email_configured);

  return (
    <Screen>
      <Title title="Notification setup" detail="Get deposit and trade notices by email, WhatsApp, Telegram, or this phone." />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>

      <Card>
        <Label>Phone</Label>
        <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>Phone alerts</Text>
        <Muted>Allow notifications so Maestro can reach this phone when the app is closed.</Muted>
        <Button
          label={busy ? "…" : "Allow phone alerts"}
          onPress={() => {
            setBusy(true);
            registerPush()
              .then((token) => setMessage(token ? "This phone can receive Maestro alerts." : "Allow notifications for Maestro, then try again."))
              .catch((err: Error) => setMessage(err.message))
              .finally(() => setBusy(false));
          }}
          disabled={busy}
        />
        <Button
          label="Send phone test"
          tone="ghost"
          onPress={() => {
            setBusy(true);
            apiJson("/api/v1/notify/push/test", { method: "POST" })
              .then(() => setMessage("Test sent. Check this phone."))
              .catch((err: Error) => setMessage(err.message))
              .finally(() => setBusy(false));
          }}
          disabled={busy}
        />
      </Card>

      <Card>
        <Label>Email</Label>
        {emailReady ? (
          <>
            <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>
              {prefs?.email_alerts ? "Email alerts on" : "Email alerts off"}
            </Text>
            <Muted>Notices go to {prefs?.email || "your login email"} when deposits and trades need attention.</Muted>
            <Button
              label={busy ? "…" : prefs?.email_alerts ? "Turn email alerts off" : "Turn email alerts on"}
              onPress={() => {
                setBusy(true);
                apiJson<Prefs>("/api/v1/notify/prefs", { method: "PUT", body: JSON.stringify({ email_alerts: !prefs?.email_alerts }) })
                  .then((body) => {
                    setPrefs(body);
                    setMessage(body.email_alerts ? "Email alerts are on." : "Email alerts are off.");
                  })
                  .catch((err: Error) => setMessage(err.message))
                  .finally(() => setBusy(false));
              }}
              disabled={busy}
            />
            <Button
              label="Send test email"
              tone="ghost"
              onPress={() => {
                setBusy(true);
                apiJson<{ to?: string }>("/api/v1/notify/email/test", { method: "POST" })
                  .then((body) => setMessage(`Test sent to ${body.to || prefs?.email || "your email"}.`))
                  .catch((err: Error) => setMessage(err.message))
                  .finally(() => setBusy(false));
              }}
              disabled={busy || !prefs?.email_alerts}
            />
          </>
        ) : (
          <>
            <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>Email alerts unavailable</Text>
            <Muted>Email delivery is not connected yet. You can still use WhatsApp or Telegram below.</Muted>
          </>
        )}
      </Card>

      <Card>
        <Label>WhatsApp</Label>
        <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>{prefs?.whatsapp_ready ? "WhatsApp is ready" : "WhatsApp number needed"}</Text>
        <Muted>Use an international number for deposit and trade notices.</Muted>
        <Field label="WhatsApp number" value={phone} onChangeText={setPhone} placeholder="+254712345678" keyboardType="phone-pad" />
        <Button
          label="Save WhatsApp number"
          onPress={() =>
            apiJson<Prefs>("/api/v1/notify/prefs", { method: "PUT", body: JSON.stringify({ phone, whatsapp_alerts: true }) })
              .then((body) => {
                setPrefs(body);
                setPhone(body.phone);
                setMessage("WhatsApp number saved.");
              })
              .catch((err: Error) => setMessage(err.message))
          }
        />
        <Button
          label={prefs?.trade_alerts ? "Trade alerts on" : "Turn on trade alerts"}
          tone="ghost"
          onPress={() =>
            apiJson<Prefs>("/api/v1/notify/prefs", { method: "PUT", body: JSON.stringify({ trade_alerts: !prefs?.trade_alerts }) })
              .then((body) => {
                setPrefs(body);
                setMessage(body.trade_alerts ? "Trade alerts are on." : "Trade alerts are off.");
              })
              .catch((err: Error) => setMessage(err.message))
          }
        />
      </Card>

      <Card>
        <Label>Telegram</Label>
        <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>{telegram?.connected ? "Telegram is connected" : "Telegram is not connected"}</Text>
        <Muted>Save the bot details for this login. Account updates can arrive in Telegram.</Muted>
        <Field label="App ID" value={appId} onChangeText={setAppId} placeholder="App ID from my.telegram.org" keyboardType="number-pad" />
        <Field
          label="API hash"
          value={apiHash}
          onChangeText={setApiHash}
          placeholder={telegram?.api_hash_set ? "API hash saved. Leave blank to keep it" : "API hash"}
          secureTextEntry
        />
        <Field
          label="Bot token"
          value={botToken}
          onChangeText={setBotToken}
          placeholder={telegram?.bot_token_set ? "Bot token saved. Leave blank to keep it" : "Bot token from BotFather"}
          secureTextEntry
        />
        <Field label="Chat ID" value={chatId} onChangeText={setChatId} placeholder="Chat ID" keyboardType="numbers-and-punctuation" />
        <Button
          label="Save Telegram"
          onPress={() =>
            apiJson<TelegramNotice>("/api/v1/telegram/notify", {
              method: "PUT",
              body: JSON.stringify({ app_id: appId, api_hash: apiHash, bot_token: botToken, chat_id: chatId }),
            })
              .then((body) => {
                setTelegram(body);
                setApiHash("");
                setBotToken("");
                setMessage("Telegram connected for this login.");
              })
              .catch((err: Error) => setMessage(err.message))
          }
        />
        <Button
          label="Send Telegram test"
          tone="ghost"
          onPress={() =>
            apiJson("/api/v1/telegram/notify/test", { method: "POST" })
              .then(() => setMessage("Test sent. Check Telegram."))
              .catch((err: Error) => setMessage(err.message))
          }
        />
      </Card>
    </Screen>
  );
}
