import { useEffect, useState } from "react";
import { Text } from "react-native";
import { fetchAppUpdate, installAppUpdate, installedVersion, needsForceUpdate, needsUpdate, type AppUpdate } from "./appUpdate";
import { Button, Card, ErrorText, Label, Muted, Notice, Screen, Spinner, Title } from "./ui";
import { colors } from "./theme";

export function UpdatesScreen({ force = false }: { force?: boolean }) {
  const installed = installedVersion();
  const [update, setUpdate] = useState<AppUpdate | null>(null);
  const [checking, setChecking] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);

  async function load() {
    setChecking(true);
    setError("");
    try {
      const next = await fetchAppUpdate();
      setUpdate(next);
    } catch (err) {
      setUpdate(null);
      setError(err instanceof Error ? err.message : "Updates could not be loaded");
    } finally {
      setChecking(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  const available = needsUpdate(update, installed.versionCode);
  const required = force || needsForceUpdate(update, installed.versionCode);
  const notes = update?.notes || [];

  return (
    <Screen>
      <Title title="Updates" detail="See what changed, then install the latest Maestro from here." />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>

      <Card>
        <Label>Installed</Label>
        <Text style={{ color: colors.text, fontSize: 22, fontWeight: "700" }}>{installed.version}</Text>
        <Muted>Build {installed.versionCode || "—"}</Muted>
      </Card>

      <Card>
        <Label>Latest</Label>
        {checking ? (
          <>
            <Spinner />
            <Muted>Checking for updates…</Muted>
          </>
        ) : (
          <>
            <Text style={{ color: colors.text, fontSize: 22, fontWeight: "700" }}>{update?.version || "Unavailable"}</Text>
            {update?.released_at ? <Muted>Released {new Date(update.released_at).toLocaleString()}</Muted> : null}
            {required ? <Muted>This version is required before you continue.</Muted> : null}
            {!required && available ? <Muted>A new version is available.</Muted> : null}
            {update && !available ? <Muted>You’re up to date.</Muted> : null}
          </>
        )}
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
            disabled={busy || checking || !update || update.apk_available === false}
          />
        ) : (
          <Button label={checking ? "Checking…" : "Check again"} tone="ghost" onPress={() => load()} disabled={checking} />
        )}
      </Card>

      <Label>What’s new</Label>
      {checking ? <Muted>Loading release notes…</Muted> : null}
      {!checking && !notes.length ? <Muted>Release notes will appear here when an update is published.</Muted> : null}
      {notes.map((note) => (
        <Card key={note}>
          <Text style={{ color: colors.text, fontSize: 16, lineHeight: 24 }}>{note}</Text>
        </Card>
      ))}
    </Screen>
  );
}
