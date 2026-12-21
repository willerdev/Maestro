import { useEffect, useState } from "react";
import { apiJson } from "./api";
import { Button, Card, ErrorText, Field, Label, Muted, Notice, Screen, Title } from "./ui";
import { colors } from "./theme";
import { Text } from "react-native";

type Prefs = { phone: string; whatsapp_alerts: boolean; trade_alerts: boolean; whatsapp_ready: boolean };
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

  return (
    <Screen>
      <Title title="Notifications" detail="Add a WhatsApp number or set up Telegram so Maestro can reach you." />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>

      <Card>
        <Label>WhatsApp</Label>
        <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700" }}>{prefs?.whatsapp_ready ? "WhatsApp is ready" : "WhatsApp number needed"}</Text>
        <Muted>Use an international number. Deposit and trade notices use this number.</Muted>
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
