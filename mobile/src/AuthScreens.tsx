import { useEffect, useRef, useState } from "react";
import { AccessibilityInfo, Animated, KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { apiJson, deviceId, type User } from "./api";
import { Button, ErrorText, Field, Muted, Notice, Screen, Title } from "./ui";
import { colors } from "./theme";

type Go = (screen: string) => void;

export function LoginScreen({ go, onAuthed }: { go: Go; onAuthed: (roles: string[]) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [mfaToken, setMfaToken] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [registerOpen, setRegisterOpen] = useState(false);

  useEffect(() => {
    apiJson<{ open: boolean }>("/api/v1/auth/register-open")
      .then((body) => setRegisterOpen(Boolean(body.open)))
      .catch(() => setRegisterOpen(false));
  }, []);

  async function submit() {
    setBusy(true);
    setError("");
    try {
      if (mfaToken) {
        const body = await apiJson<{ access_token: string; user?: User }>("/api/v1/auth/mfa", {
          method: "POST",
          body: JSON.stringify({ mfa_token: mfaToken, code }),
        });
        onAuthed(body.user?.roles || []);
        return;
      }
      const body = await apiJson<{ access_token?: string; mfa_required?: boolean; mfa_token?: string; user?: User }>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      if (body.mfa_required && body.mfa_token) {
        setMfaToken(body.mfa_token);
        return;
      }
      if (!body.access_token) throw new Error("Sign-in did not return a session.");
      onAuthed(body.user?.roles || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  }

  const fade = useRef(new Animated.Value(0)).current;
  const rise = useRef(new Animated.Value(18)).current;
  const pulse = useRef(new Animated.Value(1)).current;

  useEffect(() => {
    let loop: Animated.CompositeAnimation | null = null;
    AccessibilityInfo.isReduceMotionEnabled().then((reduce) => {
      if (reduce) {
        fade.setValue(1);
        rise.setValue(0);
        return;
      }
      Animated.parallel([
        Animated.timing(fade, { toValue: 1, duration: 520, useNativeDriver: true }),
        Animated.timing(rise, { toValue: 0, duration: 520, useNativeDriver: true }),
      ]).start();
      loop = Animated.loop(
        Animated.sequence([
          Animated.timing(pulse, { toValue: 1.04, duration: 1400, useNativeDriver: true }),
          Animated.timing(pulse, { toValue: 1, duration: 1400, useNativeDriver: true }),
        ]),
      );
      loop.start();
    });
    return () => loop?.stop();
  }, [fade, pulse, rise]);

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <ScrollView contentContainerStyle={{ flexGrow: 1, justifyContent: "center", padding: 24 }} keyboardShouldPersistTaps="handled">
        <Animated.View style={{ opacity: fade, transform: [{ translateY: rise }], alignItems: "center", gap: 12 }}>
          <Animated.View
            style={{
              width: 72,
              height: 72,
              borderRadius: 36,
              backgroundColor: colors.panel,
              borderWidth: 1,
              borderColor: colors.line,
              alignItems: "center",
              justifyContent: "center",
              transform: [{ scale: pulse }],
            }}
          >
            <Ionicons name="stats-chart" size={32} color={colors.accent} />
          </Animated.View>
          <Text style={{ color: colors.text, fontSize: 28, fontWeight: "700", textAlign: "center" }}>Maestro</Text>
          <Text style={{ color: colors.muted, textAlign: "center", fontSize: 16, lineHeight: 24 }}>Native desk. Sign in to the Render API.</Text>
          <View style={{ width: "100%", gap: 12, marginTop: 8 }}>
            <ErrorText>{error}</ErrorText>
            {mfaToken ? (
              <Field label="Authenticator code" value={code} onChangeText={setCode} placeholder="6-digit code" keyboardType="number-pad" />
            ) : (
              <>
                <Field label="Email" value={email} onChangeText={setEmail} placeholder="Email" autoCapitalize="none" keyboardType="email-address" autoComplete="email" />
                <Field label="Password" value={password} onChangeText={setPassword} placeholder="Password" secureTextEntry autoComplete="password" />
              </>
            )}
            <Button label={busy ? "Signing in…" : mfaToken ? "Confirm code" : "Enter desk"} onPress={submit} disabled={busy} />
            <View style={{ gap: 12, marginTop: 8, alignItems: "center" }}>
              {registerOpen ? <Link label="Create a firm" onPress={() => go("register")} /> : null}
              <Link label="Apply to join" onPress={() => go("join")} />
              <Link label="Reset password" onPress={() => go("forgot")} />
              <Link label="I have a reset token" onPress={() => go("reset")} />
              <Link label="Lost the account" onPress={() => go("recover")} />
            </View>
          </View>
        </Animated.View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

export function RegisterScreen({ go, onAuthed }: { go: Go; onAuthed: (roles: string[]) => void }) {
  const [form, setForm] = useState({ email: "", password: "", full_name: "", organization_name: "" });
  const [error, setError] = useState("");
  const [open, setOpen] = useState<boolean | null>(null);
  useEffect(() => {
    apiJson<{ open: boolean }>("/api/v1/auth/register-open").then((body) => setOpen(Boolean(body.open))).catch(() => setOpen(false));
  }, []);
  async function submit() {
    setError("");
    try {
      const body = await apiJson<{ user?: User }>("/api/v1/auth/register", { method: "POST", body: JSON.stringify(form) });
      onAuthed(body.user?.roles || ["SUPER_ADMIN"]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed");
    }
  }
  if (open === false) {
    return (
      <Screen>
        <Title title="Signup closed" detail="This desk already has an owner. Apply to join instead." />
        <Button label="Apply to join" onPress={() => go("join")} />
        <Button label="Back to sign in" tone="ghost" onPress={() => go("login")} />
      </Screen>
    );
  }
  return (
    <Screen>
      <Title title="Create a firm" />
      <ErrorText>{error}</ErrorText>
      <Field value={form.organization_name} onChangeText={(organization_name) => setForm({ ...form, organization_name })} placeholder="Firm name" />
      <Field value={form.full_name} onChangeText={(full_name) => setForm({ ...form, full_name })} placeholder="Your name" />
      <Field value={form.email} onChangeText={(email) => setForm({ ...form, email })} placeholder="Email" autoCapitalize="none" />
      <Field value={form.password} onChangeText={(password) => setForm({ ...form, password })} placeholder="Password" secureTextEntry />
      <Button label="Create firm" onPress={submit} />
      <Button label="Back" tone="ghost" onPress={() => go("login")} />
    </Screen>
  );
}

export function JoinScreen({ go, onAuthed }: { go: Go; onAuthed: (roles: string[]) => void }) {
  const [kind, setKind] = useState<"investor" | "trader">("investor");
  const [form, setForm] = useState({
    code: "",
    email: "",
    password: "",
    full_name: "",
    country: "",
    tax_residency: "",
    date_of_birth: "",
    phone: "",
    address: "",
    expected_amount: "",
    id_last4: "",
    years_experience: "1",
    track_record: "",
    emergency_contact_name: "",
    emergency_contact_phone: "",
  });
  const [accepted, setAccepted] = useState(false);
  const [error, setError] = useState("");
  async function submit() {
    setError("");
    if (!accepted) {
      setError(kind === "investor" ? "Confirm that the capital you commit can be lost." : "Confirm that you will follow the desk risk rules.");
      return;
    }
    const answers =
      kind === "investor"
        ? {
            applicant_type: "individual",
            country: form.country,
            tax_residency: form.tax_residency || form.country,
            date_of_birth: form.date_of_birth,
            category: "professional",
            source_of_funds: "business",
            expected_amount: form.expected_amount,
            horizon: "1_to_3y",
            objective: "growth",
            experience: "some",
            pep: "no",
            phone: form.phone,
            address: form.address,
            id_type: "passport",
            id_last4: form.id_last4,
            risk_accepted: true,
          }
        : {
            country: form.country,
            phone: form.phone,
            years_experience: Number(form.years_experience || 0),
            markets: ["fx"],
            style: "discretionary",
            risk_per_trade_pct: "1",
            daily_loss_pct: "3",
            max_drawdown_pct: "10",
            max_positions: 3,
            track_record: form.track_record,
            regulated: "no",
            license_number: "",
            other_desks: "",
            excluded_symbols: "",
            emergency_contact_name: form.emergency_contact_name,
            emergency_contact_phone: form.emergency_contact_phone,
            rules_accepted: true,
          };
    try {
      await apiJson("/api/v1/join", {
        method: "POST",
        body: JSON.stringify({ code: form.code, email: form.email, password: form.password, full_name: form.full_name, kind, answers }),
      });
      onAuthed(["APPLICANT"]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Application was not sent");
    }
  }
  return (
    <Screen>
      <Title title="Apply to join" detail="The desk reviews the application before a book or units open." />
      <ErrorText>{error}</ErrorText>
      <View style={{ flexDirection: "row", gap: 8 }}>
        <Button label="Investor" tone={kind === "investor" ? "primary" : "ghost"} onPress={() => setKind("investor")} />
        <Button label="Trader" tone={kind === "trader" ? "primary" : "ghost"} onPress={() => setKind("trader")} />
      </View>
      <Field value={form.code} onChangeText={(code) => setForm({ ...form, code })} placeholder="Join code" autoCapitalize="characters" />
      <Field value={form.full_name} onChangeText={(full_name) => setForm({ ...form, full_name })} placeholder="Full name" />
      <Field value={form.email} onChangeText={(email) => setForm({ ...form, email })} placeholder="Email" autoCapitalize="none" />
      <Field value={form.password} onChangeText={(password) => setForm({ ...form, password })} placeholder="Password" secureTextEntry />
      <Field value={form.country} onChangeText={(country) => setForm({ ...form, country })} placeholder="Country" />
      <Field value={form.phone} onChangeText={(phone) => setForm({ ...form, phone })} placeholder="Phone" keyboardType="phone-pad" />
      {kind === "investor" ? (
        <>
          <Field value={form.tax_residency} onChangeText={(tax_residency) => setForm({ ...form, tax_residency })} placeholder="Tax residency" />
          <Field value={form.date_of_birth} onChangeText={(date_of_birth) => setForm({ ...form, date_of_birth })} placeholder="Date of birth YYYY-MM-DD" />
          <Field value={form.address} onChangeText={(address) => setForm({ ...form, address })} placeholder="Address" />
          <Field value={form.expected_amount} onChangeText={(expected_amount) => setForm({ ...form, expected_amount })} placeholder="Amount you expect to commit" />
          <Field value={form.id_last4} onChangeText={(id_last4) => setForm({ ...form, id_last4 })} placeholder="Last 4 of passport" maxLength={4} />
        </>
      ) : (
        <>
          <Field value={form.years_experience} onChangeText={(years_experience) => setForm({ ...form, years_experience })} placeholder="Years of experience" keyboardType="numeric" />
          <Field value={form.track_record} onChangeText={(track_record) => setForm({ ...form, track_record })} placeholder="Track record, at least a few sentences" multiline />
          <Field value={form.emergency_contact_name} onChangeText={(emergency_contact_name) => setForm({ ...form, emergency_contact_name })} placeholder="Emergency contact name" />
          <Field value={form.emergency_contact_phone} onChangeText={(emergency_contact_phone) => setForm({ ...form, emergency_contact_phone })} placeholder="Emergency contact phone" />
        </>
      )}
      <Button label={accepted ? "Accepted" : kind === "investor" ? "I understand the capital can be lost" : "I will follow the desk risk rules"} tone={accepted ? "primary" : "ghost"} onPress={() => setAccepted(!accepted)} />
      <Button label="Send application" onPress={submit} />
      <Button label="Back" tone="ghost" onPress={() => go("login")} />
    </Screen>
  );
}

export function ForgotScreen({ go }: { go: Go }) {
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  return (
    <Screen>
      <Title title="Reset password" />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>
      <Field value={email} onChangeText={setEmail} placeholder="Email" autoCapitalize="none" />
      <Button
        label="Send reset token"
        onPress={() =>
          apiJson<{ detail: string }>("/api/v1/auth/forgot-password", { method: "POST", body: JSON.stringify({ email }) })
            .then((body) => setMessage(body.detail))
            .catch((err: Error) => setError(err.message))
        }
      />
      <Muted>If mail is configured, the token arrives by email.</Muted>
      <Button label="I have a token" tone="ghost" onPress={() => go("reset")} />
      <Button label="Back" tone="ghost" onPress={() => go("login")} />
    </Screen>
  );
}

export function ResetScreen({ go }: { go: Go }) {
  const [token, setToken] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  return (
    <Screen>
      <Title title="Choose a new password" />
      <ErrorText>{error}</ErrorText>
      <Field value={token} onChangeText={setToken} placeholder="Reset token" />
      <Field value={password} onChangeText={setPassword} placeholder="New password" secureTextEntry />
      <Button
        label="Save password"
        onPress={() =>
          apiJson("/api/v1/auth/reset-password", { method: "POST", body: JSON.stringify({ token, password }) })
            .then(() => go("login"))
            .catch((err: Error) => setError(err.message))
        }
      />
      <Button label="Back" tone="ghost" onPress={() => go("login")} />
    </Screen>
  );
}

export function RecoverScreen({ go }: { go: Go }) {
  const [form, setForm] = useState({ email: "", password: "", trc20_wallet: "", next_of_kin_name: "", second_next_of_kin_name: "" });
  const [token, setToken] = useState("");
  const [nextPassword, setNextPassword] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  return (
    <Screen>
      <Title title="Account recovery" />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>
      {!token ? (
        <>
          <Field value={form.email} onChangeText={(email) => setForm({ ...form, email })} placeholder="Email" autoCapitalize="none" />
          <Field value={form.password} onChangeText={(password) => setForm({ ...form, password })} placeholder="Recovery password" secureTextEntry />
          <Field value={form.trc20_wallet} onChangeText={(trc20_wallet) => setForm({ ...form, trc20_wallet })} placeholder="TRC20 wallet" autoCapitalize="none" />
          <Field value={form.next_of_kin_name} onChangeText={(next_of_kin_name) => setForm({ ...form, next_of_kin_name })} placeholder="Next of kin" />
          <Field value={form.second_next_of_kin_name} onChangeText={(second_next_of_kin_name) => setForm({ ...form, second_next_of_kin_name })} placeholder="Second next of kin" />
          <Button
            label="Start recovery"
            onPress={() =>
              apiJson<{ recovery_token: string }>("/api/v1/recovery/claim", { method: "POST", body: JSON.stringify(form) })
                .then((body) => setToken(body.recovery_token))
                .catch((err: Error) => setError(err.message))
            }
          />
        </>
      ) : (
        <>
          <Field value={nextPassword} onChangeText={setNextPassword} placeholder="New desk password" secureTextEntry />
          <Button
            label="Restore access"
            onPress={() =>
              apiJson<{ sign_in_email: string; manager_name: string }>("/api/v1/recovery/restore", {
                method: "POST",
                body: JSON.stringify({ recovery_token: token, new_password: nextPassword }),
              })
                .then((body) => setMessage(`Sign in as ${body.sign_in_email}. Manager: ${body.manager_name}.`))
                .catch((err: Error) => setError(err.message))
            }
          />
        </>
      )}
      <Button label="Back" tone="ghost" onPress={() => go("login")} />
    </Screen>
  );
}

export function LicenseScreen({ onLicensed, onSignOut }: { onLicensed: () => void; onSignOut: () => void }) {
  const [code, setCode] = useState("");
  const [detail, setDetail] = useState("Enter a license key to unlock this phone.");
  const [error, setError] = useState("");
  useEffect(() => {
    apiJson<{ licensed: boolean; detail: string }>("/api/v1/licenses/status")
      .then((status) => {
        if (status.licensed) onLicensed();
        else if (status.detail) setDetail(status.detail);
      })
      .catch((err: Error) => setError(err.message));
  }, [onLicensed]);
  return (
    <Screen>
      <Title title="Activate license" detail={detail} />
      <ErrorText>{error}</ErrorText>
      <Field value={code} onChangeText={setCode} placeholder="License key" autoCapitalize="characters" />
      <Button
        label="Activate"
        onPress={() =>
          apiJson("/api/v1/licenses/activate", { method: "POST", body: JSON.stringify({ code, device_id: deviceId() }) })
            .then(() => onLicensed())
            .catch((err: Error) => setError(err.message))
        }
      />
      <Button label="Sign out" tone="ghost" onPress={onSignOut} />
    </Screen>
  );
}

function Link({ label, onPress }: { label: string; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      android_ripple={{ color: "#3dd6c633" }}
      style={{ minHeight: 48, justifyContent: "center", paddingHorizontal: 8 }}
    >
      <Text style={{ color: colors.accent, fontSize: 16 }}>{label}</Text>
    </Pressable>
  );
}
