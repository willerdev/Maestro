import { useEffect, useState } from "react";
import { Alert, Pressable, Text, View } from "react-native";
import * as FileSystem from "expo-file-system/legacy";
import * as Sharing from "expo-sharing";
import { apiJson, apiText, clearSession } from "./api";
import { forgetPinLogin } from "./pin";
import { Button, Card, ErrorText, Field, MenuRow, Muted, Notice, Screen, Title } from "./ui";
import { colors } from "./theme";

type Open = (route: { name: "privacy" } | { name: "terms" } | { name: "updates" }) => void;

const DEVICE_NOTE =
  "Create account and password reset are no longer available in the Maestro app. All of your assets are secured only by your device security. Most of the performance is regulated by your phone hardware specs.";
const UPDATE_NOTE = "Users need to be on the latest update in order to have a smooth experience.";

export function SoftwareScreen({ open }: { open: Open }) {
  return (
    <Screen flush>
      <View style={{ paddingHorizontal: 16, paddingBottom: 8 }}>
        <Title title="Software" detail="Privacy, terms, and the notes that apply to this Maestro app." />
      </View>
      <MenuRow
        icon="shield-checkmark-outline"
        title="Privacy"
        detail="Device security and the latest update"
        onPress={() => open({ name: "privacy" })}
      />
      <MenuRow
        icon="document-text-outline"
        title="Terms and conditions"
        detail="How Maestro is used on this phone"
        onPress={() => open({ name: "terms" })}
      />
    </Screen>
  );
}

const sectionTitle = { color: colors.text, fontSize: 17, fontWeight: "700" as const, marginBottom: 6 };

export function PrivacyScreen({ open, signOut }: { open: Open; signOut: () => void }) {
  const [investorStatus, setInvestorStatus] = useState("");
  const [busy, setBusy] = useState<"" | "export" | "optout" | "delete">("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [showDelete, setShowDelete] = useState(false);
  const [password, setPassword] = useState("");
  const [confirmWord, setConfirmWord] = useState("");

  useEffect(() => {
    apiJson<{ investor_status?: string }>("/api/v1/me/privacy")
      .then((body) => setInvestorStatus(body.investor_status || ""))
      .catch(() => {});
  }, []);

  const downloadData = async () => {
    setBusy("export");
    setError("");
    setMessage("");
    try {
      const raw = await apiText("/api/v1/me/export");
      const directory = FileSystem.cacheDirectory || FileSystem.documentDirectory;
      if (!directory) throw new Error("This device cannot save the export file.");
      const uri = `${directory}maestro-data-${Date.now()}.json`;
      await FileSystem.writeAsStringAsync(uri, raw);
      if (await Sharing.isAvailableAsync()) {
        await Sharing.shareAsync(uri, { mimeType: "application/json", dialogTitle: "Maestro data export", UTI: "public.json" });
        setMessage("Your data export is ready. Choose where to save or send it.");
      } else {
        setMessage(`Your data export was saved to ${uri}`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "The export could not be created. Try again.");
    } finally {
      setBusy("");
    }
  };

  const runOptOut = async () => {
    setBusy("optout");
    setError("");
    setMessage("");
    try {
      const body = await apiJson<{ message?: string }>("/api/v1/investor-desk/opt-out", { method: "POST", body: "{}" });
      setInvestorStatus("opted_out");
      setMessage(body.message || "You have opted out of the Investor program.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Opt-out failed. Try again.");
    } finally {
      setBusy("");
    }
  };

  const optOut = () => {
    Alert.alert(
      "Opt out of Investor?",
      "Daily earnings stop from today. Your balance, history, and pending withdrawals stay available.",
      [
        { text: "Cancel", style: "cancel" },
        { text: "Opt out", style: "destructive", onPress: () => void runOptOut() },
      ],
    );
  };

  const runDelete = async () => {
    setBusy("delete");
    setError("");
    try {
      await apiJson("/api/v1/me/deletion", { method: "POST", body: JSON.stringify({ password, confirm: confirmWord }) });
      await clearSession();
      await forgetPinLogin();
      signOut();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Deletion failed. Try again.");
      setBusy("");
    }
  };

  const confirmDelete = () => {
    setError("");
    if (!password) {
      setError("Enter your account password first.");
      return;
    }
    if (confirmWord !== "DELETE") {
      setError("Type DELETE in the confirmation field.");
      return;
    }
    Alert.alert(
      "Permanently delete your data?",
      "Your personal data is erased and sign-in is disabled. This cannot be undone. Financial and audit records are retained as required.",
      [
        { text: "Cancel", style: "cancel" },
        { text: "Delete forever", style: "destructive", onPress: () => void runDelete() },
      ],
    );
  };

  return (
    <Screen>
      <Title title="Privacy" detail="How Maestro protects access on this phone." />
      <Card>
        <Text style={{ color: colors.text, fontSize: 16, lineHeight: 24 }}>{DEVICE_NOTE}</Text>
      </Card>
      <Card>
        <Text style={sectionTitle}>Your data</Text>
        <Muted>Download a portable copy of your profile, investor history, wallet transfers, and notifications.</Muted>
        <View style={{ height: 10 }} />
        <Button label={busy === "export" ? "Preparing export…" : "Download my data"} tone="ghost" onPress={() => void downloadData()} disabled={busy !== ""} />
      </Card>
      <Card>
        <Text style={sectionTitle}>Investor program</Text>
        <Muted>
          {investorStatus === "opted_out"
            ? "You are opted out. Daily earnings are stopped; your balance stays withdrawable."
            : investorStatus === "not_enrolled"
              ? "You are not enrolled in the Investor program."
              : "Opting out stops daily Investor earnings. Your balance and history stay available for withdrawal."}
        </Muted>
        {investorStatus && investorStatus !== "opted_out" && investorStatus !== "not_enrolled" ? (
          <>
            <View style={{ height: 10 }} />
            <Button label={busy === "optout" ? "Opting out…" : "Opt out of Investor"} tone="ghost" onPress={optOut} disabled={busy !== ""} />
          </>
        ) : null}
      </Card>
      <Card>
        <Text style={sectionTitle}>Delete my data</Text>
        <Muted>Erase your personal data and disable sign-in. Financial and audit records are retained as required. This cannot be undone.</Muted>
        <View style={{ height: 10 }} />
        {!showDelete ? (
          <Button label="Delete my data" tone="stop" onPress={() => setShowDelete(true)} disabled={busy !== ""} />
        ) : (
          <>
            <Field label="Account password" value={password} onChangeText={setPassword} secureTextEntry autoCapitalize="none" autoCorrect={false} />
            <Field label="Type DELETE to confirm" value={confirmWord} onChangeText={setConfirmWord} autoCapitalize="characters" autoCorrect={false} />
            <Button label={busy === "delete" ? "Deleting…" : "Permanently delete my data"} tone="stop" onPress={confirmDelete} disabled={busy !== ""} />
          </>
        )}
      </Card>
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>
      <Card>
        <Text style={{ color: colors.text, fontSize: 16, lineHeight: 24 }}>{UPDATE_NOTE}</Text>
        <Muted>Open Updates and install the latest Maestro build before you continue.</Muted>
      </Card>
      <Pressable onPress={() => open({ name: "updates" })} accessibilityRole="button" accessibilityLabel="Open Updates" style={{ minHeight: 48, justifyContent: "center" }}>
        <Text style={{ color: colors.primary, fontSize: 16, fontWeight: "700" }}>Open Updates</Text>
      </Pressable>
    </Screen>
  );
}

export function TermsScreen({ open }: { open: Open }) {
  return (
    <Screen>
      <Title title="Terms and conditions" detail="The conditions for using Maestro on this phone." />
      <Card>
        <Text style={{ color: colors.text, fontSize: 16, lineHeight: 24 }}>{DEVICE_NOTE}</Text>
      </Card>
      <Card>
        <Text style={{ color: colors.text, fontSize: 16, lineHeight: 24 }}>{UPDATE_NOTE}</Text>
        <Muted>A smooth experience depends on the latest update and on this phone’s hardware.</Muted>
      </Card>
      <Pressable onPress={() => open({ name: "updates" })} accessibilityRole="button" accessibilityLabel="Open Updates" style={{ minHeight: 48, justifyContent: "center" }}>
        <Text style={{ color: colors.primary, fontSize: 16, fontWeight: "700" }}>Open Updates</Text>
      </Pressable>
    </Screen>
  );
}
