import { useEffect, useState } from "react";
import { Text } from "react-native";
import { apiJson } from "./api";
import { Button, Card, ErrorText, Field, Label, Muted, Notice, Screen, Title } from "./ui";
import { colors } from "./theme";

type Login = {
  id: string;
  status: string;
  detail: string;
  preferred_mode?: string;
};

export function PocketOptionScreen({ openAccount }: { openAccount: (id: string) => void }) {
  const [mode, setMode] = useState<"demo" | "real">("demo");
  const [alias, setAlias] = useState("");
  const [session, setSession] = useState<Login | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!session?.id || session.status === "captured") return;
    const timer = setInterval(() => {
      apiJson<Login>(`/api/v1/connections/pocketoption/login/${session.id}`)
        .then(setSession)
        .catch((err: Error) => setError(err.message));
    }, 2000);
    return () => clearInterval(timer);
  }, [session?.id, session?.status]);

  async function start() {
    setBusy(true);
    setError("");
    try {
      const body = await apiJson<Login>("/api/v1/connections/pocketoption/login", {
        method: "POST",
        body: JSON.stringify({ mode, platform: "pocketoption" }),
      });
      setSession(body);
      setMessage(body.detail || "Sign in on Pocket Option, then wait for the book to be read.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Pocket Option login could not start");
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    if (!session?.id) return;
    setBusy(true);
    setError("");
    try {
      const created = await apiJson<{ id: string }>("/api/v1/accounts", {
        method: "POST",
        body: JSON.stringify({
          display_name: alias || "Pocket Option",
          account_number: "pocketoption",
          broker: "Pocket Option",
          server: "pocketoption",
          connection_method: "pocketoption",
          currency: "USD",
          leverage: "1",
          trading_day_timezone: "UTC",
          credentials: { pocket_session_id: session.id, pocket_mode: mode, options_platform: "pocketoption" },
        }),
      });
      openAccount(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Pocket Option could not be connected");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen>
      <Title title="Pocket Option" detail="Start Demo or Real login. Maestro reads the book after the connector captures the session." />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>
      <Card>
        <Label>Book</Label>
        <Button label={mode === "demo" ? "Demo selected" : "Use Demo"} tone={mode === "demo" ? "primary" : "ghost"} onPress={() => setMode("demo")} />
        <Button label={mode === "real" ? "Real selected" : "Use Real"} tone={mode === "real" ? "primary" : "ghost"} onPress={() => setMode("real")} />
        <Field label="Alias" value={alias} onChangeText={setAlias} placeholder="Pocket Option" />
        <Button label={busy ? "Opening…" : "Start Pocket Option login"} onPress={start} disabled={busy} />
      </Card>
      {session ? (
        <Card>
          <Label>Login status</Label>
          <Text style={{ color: colors.text, fontWeight: "700" }}>{session.status}</Text>
          <Muted>{session.detail}</Muted>
          {session.status === "captured" ? <Button label={busy ? "Saving…" : "Save Pocket Option"} onPress={save} disabled={busy} /> : null}
        </Card>
      ) : null}
    </Screen>
  );
}
