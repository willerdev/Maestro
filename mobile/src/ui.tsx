import { ReactNode } from "react";
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  type TextInputProps,
} from "react-native";
import { colors } from "./theme";

export function Screen({ children }: { children: ReactNode }) {
  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.screenBody} keyboardShouldPersistTaps="handled">
      {children}
    </ScrollView>
  );
}

export function Title({ title, detail }: { title: string; detail?: string }) {
  return (
    <View style={styles.block}>
      <Text style={styles.title}>{title}</Text>
      {detail ? <Text style={styles.detail}>{detail}</Text> : null}
    </View>
  );
}

export function Card({ children }: { children: ReactNode }) {
  return <View style={styles.card}>{children}</View>;
}

export function Label({ children }: { children: ReactNode }) {
  return <Text style={styles.label}>{children}</Text>;
}

export function Muted({ children }: { children: ReactNode }) {
  return <Text style={styles.muted}>{children}</Text>;
}

export function ErrorText({ children }: { children: ReactNode }) {
  if (!children) return null;
  return (
    <Text style={styles.error} accessibilityLiveRegion="polite" accessibilityRole="alert">
      Error: {children}
    </Text>
  );
}

export function Notice({ children }: { children: ReactNode }) {
  if (!children) return null;
  return (
    <Text style={styles.notice} accessibilityLiveRegion="polite">
      {children}
    </Text>
  );
}

export function Field({ label, ...props }: TextInputProps & { label?: string }) {
  const name = label || props.placeholder || "Input";
  return (
    <View style={styles.fieldWrap}>
      {label ? <Text style={styles.fieldLabel}>{label}</Text> : null}
      <TextInput
        placeholderTextColor={colors.muted}
        accessibilityLabel={name}
        {...props}
        style={[styles.input, props.style]}
      />
    </View>
  );
}

export function Button({
  label,
  onPress,
  tone = "primary",
  disabled,
}: {
  label: string;
  onPress: () => void;
  tone?: "primary" | "ghost" | "danger";
  disabled?: boolean;
}) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: Boolean(disabled) }}
      android_ripple={{ color: "#3dd6c633" }}
      style={[styles.button, tone === "ghost" && styles.ghost, tone === "danger" && styles.danger, disabled && styles.disabled]}
    >
      <Text style={[styles.buttonText, tone !== "primary" && styles.ghostText]}>{label}</Text>
    </Pressable>
  );
}

export function Row({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.row}>
      <Text style={styles.rowLabel}>{label}</Text>
      <Text style={styles.rowValue}>{value}</Text>
    </View>
  );
}

export function Spinner() {
  return <ActivityIndicator color={colors.accent} style={{ marginVertical: 16 }} />;
}

export function textOf(value: unknown): string {
  if (value == null || value === "") return "—";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}

export function DataBlock({ value, depth = 0 }: { value: unknown; depth?: number }) {
  if (value == null) return <Muted>Nothing returned.</Muted>;
  if (Array.isArray(value)) {
    if (!value.length) return <Muted>No rows.</Muted>;
    return (
      <View>
        {value.slice(0, 80).map((item, index) => (
          <Card key={index}>
            <DataBlock value={item} depth={depth + 1} />
          </Card>
        ))}
      </View>
    );
  }
  if (typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>);
    return (
      <View>
        {entries.map(([key, item]) => {
          if (item && typeof item === "object") {
            return (
              <View key={key} style={styles.nested}>
                <Label>{key}</Label>
                {depth > 2 ? <Muted>{textOf(item)}</Muted> : <DataBlock value={item} depth={depth + 1} />}
              </View>
            );
          }
          return <Row key={key} label={key} value={textOf(item)} />;
        })}
      </View>
    );
  }
  return <Text style={styles.rowValue}>{String(value)}</Text>;
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  screenBody: { padding: 16, paddingBottom: 40, gap: 12 },
  block: { marginBottom: 8 },
  title: { color: colors.text, fontSize: 24, fontWeight: "700" },
  detail: { color: colors.muted, marginTop: 4, fontSize: 16, lineHeight: 24 },
  card: { backgroundColor: colors.panel, borderColor: colors.line, borderWidth: 1, borderRadius: 12, padding: 12, gap: 8 },
  label: { color: colors.muted, fontSize: 12, textTransform: "uppercase", letterSpacing: 0.4 },
  muted: { color: colors.muted, fontSize: 16, lineHeight: 24 },
  error: { color: colors.danger, fontSize: 16, lineHeight: 24 },
  notice: { color: colors.good, fontSize: 16, lineHeight: 24 },
  fieldWrap: { gap: 6 },
  fieldLabel: { color: colors.text, fontSize: 14, fontWeight: "600" },
  input: {
    backgroundColor: colors.panel,
    borderColor: colors.line,
    borderWidth: 1,
    borderRadius: 10,
    color: colors.text,
    fontSize: 16,
    minHeight: 48,
    paddingHorizontal: 12,
    paddingVertical: 12,
  },
  button: { backgroundColor: colors.accent, borderRadius: 10, minHeight: 48, paddingVertical: 12, paddingHorizontal: 16, alignItems: "center", justifyContent: "center" },
  ghost: { backgroundColor: "transparent", borderWidth: 1, borderColor: colors.line },
  danger: { backgroundColor: "#5a2430", borderWidth: 1, borderColor: colors.danger },
  disabled: { opacity: 0.5 },
  buttonText: { color: "#06221f", fontWeight: "700", fontSize: 16 },
  ghostText: { color: colors.text },
  row: { flexDirection: "row", justifyContent: "space-between", gap: 12, paddingVertical: 4 },
  rowLabel: { color: colors.muted, flex: 1, fontSize: 16 },
  rowValue: { color: colors.text, flex: 1.2, textAlign: "right", fontSize: 16 },
  nested: { marginTop: 6, gap: 4 },
});
