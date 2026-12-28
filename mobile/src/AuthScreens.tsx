import { useEffect, useRef, useState } from "react";
import { AccessibilityInfo, Animated, KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, View } from "react-native";
import { apiJson, deviceId, type User } from "./api";
import { MaestroLogoImage } from "./MaestroLogo";
import { forgetPinLogin, pinLoginEmail, pinLoginReady, rememberLoginEmail, rememberPinLogin } from "./pin";
import { Button, ErrorText, Field, Muted, Notice, Screen, Title } from "./ui";
import { colors } from "./theme";

type Go = (screen: string) => void;

export function LoginScreen({ go, onAuthed }: { go: Go; onAuthed: (roles: string[]) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pin, setPin] = useState("");
  const [pinReady, setPinReady] = useState(false);
  const [pinEmail, setPinEmail] = useState("");
  const [usePassword, setUsePassword] = useState(false);
  const [code, setCode] = useState("");
  const [mfaToken, setMfaToken] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    Promise.all([pinLoginReady(), pinLoginEmail()]).then(([ready, savedEmail]) => {
      setPinReady(ready);
      setPinEmail(savedEmail);
      if (savedEmail) setEmail(savedEmail);
      setUsePassword(!ready);
    });
  }, []);

  async function finishAuth(body: { access_token?: string; mfa_required?: boolean; mfa_token?: string; user?: User }) {
    if (body.mfa_required && body.mfa_token) {
      setMfaToken(body.mfa_token);
      return;
    }
    if (!body.access_token) throw new Error("Sign-in did not return a session.");
    onAuthed(body.user?.roles || []);
  }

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
      if (pinReady && !usePassword) {
        const body = await apiJson<{ access_token?: string; mfa_required?: boolean; mfa_token?: string; user?: User }>("/api/v1/auth/pin/login", {
          method: "POST",
          body: JSON.stringify({ pin, device_id: deviceId() }),
        });
        await finishAuth(body);
        return;
      }
      const body = await apiJson<{ access_token?: string; mfa_required?: boolean; mfa_token?: string; user?: User }>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      if (email.trim()) await rememberLoginEmail(email.trim());
      await finishAuth(body);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Login failed";
      if (pinReady && !usePassword && /not set on this phone/i.test(message)) {
        await forgetPinLogin();
        setPinReady(false);
        setUsePassword(true);
      }
      setError(message);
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
          <Animated.View style={{ transform: [{ scale: pulse }] }}>
            <MaestroLogoImage size={84} />
          </Animated.View>
          <Text style={{ color: colors.text, fontSize: 28, fontWeight: "700", textAlign: "center" }}>Maestro</Text>
          <Text style={{ color: colors.muted, textAlign: "center", fontSize: 16, lineHeight: 24 }}>
            {pinReady && !usePassword && !mfaToken ? "Enter your PIN to continue." : "Welcome back. Sign in to continue."}
          </Text>
          <View style={{ width: "100%", gap: 12, marginTop: 8 }}>
            <ErrorText>{error}</ErrorText>
            {mfaToken ? (
              <Field label="Authenticator code" value={code} onChangeText={setCode} placeholder="6-digit code" keyboardType="number-pad" />
            ) : pinReady && !usePassword ? (
              <>
                {pinEmail ? <Muted>{pinEmail}</Muted> : null}
                <PinPad value={pin} onChange={setPin} />
              </>
            ) : (
              <>
                <Field
                  label="Email"
                  value={email}
                  onChangeText={setEmail}
                  placeholder="Email"
                  autoCapitalize="none"
                  keyboardType="email-address"
                  autoComplete="off"
                  textContentType="none"
                  importantForAutofill="no"
                  autoCorrect={false}
                />
                <Field
                  label="Password"
                  value={password}
                  onChangeText={setPassword}
                  placeholder="Password"
                  secureTextEntry
                  autoComplete="off"
                  textContentType="none"
                  importantForAutofill="no"
                  autoCorrect={false}
                  spellCheck={false}
                />
              </>
            )}
            <Button
              label={busy ? "Signing in…" : mfaToken ? "Confirm code" : pinReady && !usePassword ? "Sign in with PIN" : "Sign in"}
              onPress={submit}
              disabled={busy || (pinReady && !usePassword && !mfaToken && pin.length < 4)}
            />
            <View style={{ gap: 12, marginTop: 8, alignItems: "center" }}>
              {pinReady && !mfaToken && usePassword ? (
                <Link
                  label="Use PIN instead"
                  onPress={() => {
                    setError("");
                    setPin("");
                    setUsePassword(false);
                  }}
                />
              ) : null}
              <Link label="Create account as a trader" onPress={() => go("join")} />
              <Link label="Reset password" onPress={() => go("forgot")} />
            </View>
          </View>
        </Animated.View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

export function PinSetupScreen({ email, onDone }: { email: string; onDone: () => void }) {
  const [password, setPassword] = useState("");
  const [pin, setPin] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    setError("");
    try {
      await apiJson("/api/v1/auth/pin", {
        method: "POST",
        body: JSON.stringify({ pin, confirm_pin: confirm, password }),
      });
      await rememberPinLogin(email);
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "PIN could not be saved");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen>
      <Title title="Set a PIN" detail="This update requires a PIN to sign in and to approve withdrawals." />
      <ErrorText>{error}</ErrorText>
      <Field
        label="Current password"
        value={password}
        onChangeText={setPassword}
        placeholder="Current password"
        secureTextEntry
        autoComplete="off"
        textContentType="none"
        importantForAutofill="no"
      />
      <Field
        label="PIN"
        value={pin}
        onChangeText={(value) => setPin(value.replace(/\D/g, "").slice(0, 6))}
        placeholder="4 to 6 digits"
        keyboardType="number-pad"
        secureTextEntry
        autoComplete="off"
        importantForAutofill="no"
      />
      <Field
        label="Confirm PIN"
        value={confirm}
        onChangeText={(value) => setConfirm(value.replace(/\D/g, "").slice(0, 6))}
        placeholder="Confirm PIN"
        keyboardType="number-pad"
        secureTextEntry
        autoComplete="off"
        importantForAutofill="no"
      />
      <Button label={busy ? "Saving…" : "Save PIN"} onPress={save} disabled={busy || pin.length < 4 || confirm.length < 4 || !password} />
    </Screen>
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
        <Title title="Signup closed" detail="An account already exists here. You can still apply as a trader." />
        <Button label="Create trader account" onPress={() => go("join")} />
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
  const [form, setForm] = useState({
    code: "",
    email: "",
    password: "",
    full_name: "",
    country: "",
    phone: "",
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
      setError("Please confirm that you will follow the trading risk rules.");
      return;
    }
    const answers = {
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
        body: JSON.stringify({
          code: form.code,
          email: form.email,
          password: form.password,
          full_name: form.full_name,
          kind: "trader",
          answers,
        }),
      });
      onAuthed(["APPLICANT"]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Application was not sent");
    }
  }
  return (
    <Screen>
      <Title title="Create trader account" detail="Tell us a little about yourself. We review applications before trading opens." />
      <ErrorText>{error}</ErrorText>
      <Field label="Join code" value={form.code} onChangeText={(code) => setForm({ ...form, code })} placeholder="Join code" autoCapitalize="characters" />
      <Field label="Full name" value={form.full_name} onChangeText={(full_name) => setForm({ ...form, full_name })} placeholder="Full name" />
      <Field label="Email" value={form.email} onChangeText={(email) => setForm({ ...form, email })} placeholder="Email" autoCapitalize="none" keyboardType="email-address" />
      <Field label="Password" value={form.password} onChangeText={(password) => setForm({ ...form, password })} placeholder="Password" secureTextEntry />
      <Field label="Country" value={form.country} onChangeText={(country) => setForm({ ...form, country })} placeholder="Country" />
      <Field label="Phone" value={form.phone} onChangeText={(phone) => setForm({ ...form, phone })} placeholder="Phone" keyboardType="phone-pad" />
      <Field label="Years of experience" value={form.years_experience} onChangeText={(years_experience) => setForm({ ...form, years_experience })} placeholder="Years" keyboardType="numeric" />
      <Field label="Track record" value={form.track_record} onChangeText={(track_record) => setForm({ ...form, track_record })} placeholder="Short track record" multiline />
      <Field label="Emergency contact" value={form.emergency_contact_name} onChangeText={(emergency_contact_name) => setForm({ ...form, emergency_contact_name })} placeholder="Name" />
      <Field label="Emergency phone" value={form.emergency_contact_phone} onChangeText={(emergency_contact_phone) => setForm({ ...form, emergency_contact_phone })} placeholder="Phone" keyboardType="phone-pad" />
      <Button label={accepted ? "Rules accepted" : "I will follow the trading risk rules"} tone={accepted ? "primary" : "ghost"} onPress={() => setAccepted(!accepted)} />
      <Button label="Submit application" onPress={submit} />
      <Button label="Back to sign in" tone="ghost" onPress={() => go("login")} />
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
        label="Send reset email"
        onPress={() =>
          apiJson<{ detail: string }>("/api/v1/auth/forgot-password", { method: "POST", body: JSON.stringify({ email }) })
            .then((body) => setMessage(body.detail))
            .catch((err: Error) => setError(err.message))
        }
      />
      <Muted>If email is set up for your account, a reset code will arrive shortly. Open I have a reset code to choose a new password.</Muted>
      <Button label="I have a reset code" tone="ghost" onPress={() => go("reset")} />
      <Button label="Back to sign in" tone="ghost" onPress={() => go("login")} />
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
      <Field label="Reset code" value={token} onChangeText={setToken} placeholder="Paste your reset code" />
      <Field label="New password" value={password} onChangeText={setPassword} placeholder="New password" secureTextEntry />
      <Button
        label="Save password"
        onPress={() =>
          apiJson("/api/v1/auth/reset-password", { method: "POST", body: JSON.stringify({ token, password }) })
            .then(() => go("login"))
            .catch((err: Error) => setError(err.message))
        }
      />
      <Button label="Back to sign in" tone="ghost" onPress={() => go("login")} />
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
          <Field value={nextPassword} onChangeText={setNextPassword} placeholder="New password" secureTextEntry />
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

function PinPad({ value, onChange }: { value: string; onChange: (next: string) => void }) {
  const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "", "0", "⌫"];
  return (
    <View style={{ gap: 12 }}>
      <View
        accessibilityLabel={`${value.length} PIN digits entered`}
        style={{ flexDirection: "row", justifyContent: "center", gap: 10, minHeight: 24 }}
      >
        {Array.from({ length: 6 }).map((_, index) => (
          <View
            key={index}
            style={{
              width: 14,
              height: 14,
              borderRadius: 7,
              backgroundColor: index < value.length ? colors.onSurface : "transparent",
              borderWidth: 1,
              borderColor: colors.outline,
            }}
          />
        ))}
      </View>
      <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", gap: 10 }}>
        {keys.map((key, index) => {
          if (!key) return <View key={`empty-${index}`} style={{ width: "30%", minHeight: 56 }} />;
          const backspace = key === "⌫";
          return (
            <Pressable
              key={key}
              onPress={() => {
                if (backspace) onChange(value.slice(0, -1));
                else if (value.length < 6) onChange(`${value}${key}`);
              }}
              accessibilityRole="button"
              accessibilityLabel={backspace ? "Delete last PIN digit" : `PIN digit ${key}`}
              android_ripple={{ color: "#979DAC33" }}
              style={{
                width: "30%",
                minHeight: 56,
                borderRadius: 12,
                borderWidth: 1,
                borderColor: colors.outline,
                backgroundColor: colors.surfaceContainer,
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <Text style={{ color: colors.onSurface, fontSize: 22, fontWeight: "700" }}>{key}</Text>
            </Pressable>
          );
        })}
      </View>
    </View>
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
