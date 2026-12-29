import { useEffect, useRef, useState } from "react";
import { AccessibilityInfo, Animated, KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, View } from "react-native";
import { apiJson, deviceId, type User } from "./api";
import { MaestroLogoImage } from "./MaestroLogo";
import { forgetPinLogin, pinLoginEmail, pinLoginReady, rememberLoginEmail, rememberPinLogin } from "./pin";
import { Button, ErrorText, Field, Muted, Screen, Title } from "./ui";
import { colors } from "./theme";

export function LoginScreen({ onAuthed }: { onAuthed: (roles: string[]) => void }) {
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
              android_ripple={{ color: "#20D6A033" }}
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
