import { useEffect, useState } from "react";
import { Text } from "react-native";
import { fetchAppUpdate, installAppUpdate, installedVersion, needsForceUpdate, needsUpdate, type AppUpdate } from "./appUpdate";
import { Button, Card, ErrorText, Label, Muted, Notice, Screen, Title } from "./ui";
import { colors } from "./theme";

export function UpdatesScreen({ force = false }: { force?: boolean }) {
  const installed = installedVersion();
  const [update, setUpdate] = useState<AppUpdate | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);

  async function load() {
    try {
      const next = await fetchAppUpdate();
      setUpdate(next);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Updates could not be loaded");
    }
  }

  useEffect(() => {
    load();
  }, []);

  const available = needsUpdate(update, installed.versionCode);
  const required = force || needsForceUpdate(update, installed.versionCode);

  return (
    <Screen>
      <Title title="Updates" detail="See the latest Maestro version and install it from here." />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>

      <Card>
        <Label>Installed</Label>
        <Text style={{ color: colors.text, fontSize: 22, fontWeight: "700" }}>{installed.version}</Text>
        <Muted>Build {installed.versionCode || "—"}</Muted>
      </Card>

      <Card>
        <Label>Latest</Label>
        <Text style={{ color: colors.text, fontSize: 22, fontWeight: "700" }}>{update?.version || "Checking…"}</Text>
        {update?.released_at ? <Muted>Released {new Date(update.released_at).toLocaleString()}</Muted> : null}
        {required ? <Muted>This version is required before you continue.</Muted> : null}
        {!required && available ? <Muted>A new version is available.</Muted> : null}
        {update && !available ? <Muted>You’re up to date.</Muted> : null}
        {available ? (
          <Button
            label={busy ? `Downloading ${Math.round(progress * 100)}%` : "Update now"}
            onPress={() => {
              if (!update) return;
              setBusy(true);
              setProgress(0);
              setMessage("");
              installAppUpdate(update, setProgress)
                .then((note) => setMessage(note))
                .catch((err: Error) => setError(err.message))
                .finally(() => setBusy(false));
            }}
            disabled={busy || !update || update.apk_available === false}
          />
        ) : (
          <Button label="Check again" tone="ghost" onPress={() => load()} />
        )}
      </Card>

      {(update?.notes || []).length ? (
        <>
          <Label>What’s new</Label>
          {(update?.notes || []).map((note) => (
            <Card key={note}>
              <Text style={{ color: colors.text, fontSize: 16, lineHeight: 24 }}>{note}</Text>
            </Card>
          ))}
        </>
      ) : null}
    </Screen>
  );
}
