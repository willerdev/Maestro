import { Children, ReactNode, useEffect, useRef } from "react";
import {
  ActivityIndicator,
  Animated,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  type TextInputProps,
  type ViewStyle,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { colors } from "./theme";

export function Badge({ label }: { label: string }) {
  if (!label) return null;
  return (
    <View
      accessibilityRole="text"
      accessibilityLabel={label}
      style={{
        minWidth: 18,
        minHeight: 18,
        paddingHorizontal: 6,
        borderRadius: 9,
        backgroundColor: colors.primary,
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      <Text style={{ color: colors.onPrimary, fontSize: 11, fontWeight: "700" }}>{label}</Text>
    </View>
  );
}

export function Screen({ children, flush }: { children: ReactNode; flush?: boolean }) {
  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={[styles.screenBody, flush ? styles.screenFlush : null]}
      keyboardShouldPersistTaps="handled"
    >
      {children}
    </ScrollView>
  );
}

export function MenuRow({
  icon,
  title,
  detail,
  onPress,
  badge,
  accessibilityLabel,
}: {
  icon: keyof typeof Ionicons.glyphMap;
  title: string;
  detail?: string;
  onPress: () => void;
  badge?: string;
  accessibilityLabel?: string;
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel || title}
      android_ripple={{ color: "#20D6A033" }}
      style={{
        minHeight: 72,
        paddingHorizontal: 20,
        paddingVertical: 14,
        flexDirection: "row",
        alignItems: "center",
        gap: 20,
      }}
    >
      <Ionicons name={icon} size={24} color={colors.muted} />
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={{ color: colors.text, fontSize: 16, fontWeight: "500" }}>{title}</Text>
        {detail ? <Text style={{ color: colors.muted, fontSize: 14, lineHeight: 20 }}>{detail}</Text> : null}
      </View>
      {badge ? <Badge label={badge} /> : null}
    </Pressable>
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

export function Card({ children, style }: { children: ReactNode; style?: ViewStyle }) {
  return <View style={[styles.card, style]}>{children}</View>;
}

export function Label({ children }: { children: ReactNode }) {
  return <Text style={styles.label}>{children}</Text>;
}

export function Muted({ children, numberOfLines }: { children: ReactNode; numberOfLines?: number }) {
  return (
    <Text style={styles.muted} numberOfLines={numberOfLines}>
      {children}
    </Text>
  );
}

export function ErrorText({ children }: { children: ReactNode }) {
  if (!children) return null;
  return (
    <Text style={styles.error} accessibilityLiveRegion="polite" accessibilityRole="alert">
      {children}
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

export function Toast({ message, onHide }: { message: string; onHide: () => void }) {
  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(onHide, 2800);
    return () => clearTimeout(timer);
  }, [message, onHide]);
  if (!message) return null;
  return (
    <View
      pointerEvents="none"
      accessibilityLiveRegion="polite"
      accessibilityRole="text"
      style={{
        position: "absolute",
        left: 16,
        right: 16,
        bottom: 24,
        backgroundColor: colors.inverseSurface,
        borderRadius: 12,
        paddingHorizontal: 16,
        paddingVertical: 14,
        minHeight: 48,
        justifyContent: "center",
      }}
    >
      <Text style={{ color: colors.inverseOnSurface, fontSize: 16, fontWeight: "700" }}>{message}</Text>
    </View>
  );
}

export function Field({ label, ...props }: TextInputProps & { label?: string }) {
  const name = label || props.placeholder || "Input";
  return (
    <View style={styles.fieldWrap}>
      {label ? <Text style={styles.fieldLabel}>{label}</Text> : null}
      <TextInput
        placeholderTextColor={colors.slateGrey}
        accessibilityLabel={name}
        {...props}
        style={[styles.input, props.style]}
      />
    </View>
  );
}

const BUTTON_TONES = {
  // M3: primary fill + on-primary
  primary: { wrap: { backgroundColor: colors.primary, borderColor: colors.primary }, text: { color: colors.onPrimary } },
  // M3: secondary container
  secondary: { wrap: { backgroundColor: colors.secondary, borderColor: colors.secondary }, text: { color: colors.onSecondary } },
  // M3: outlined
  ghost: { wrap: { backgroundColor: "transparent", borderColor: colors.primary }, text: { color: colors.primary } },
  // White / inverse-surface (sign-out and quiet destructive)
  white: { wrap: { backgroundColor: colors.inverseSurface, borderColor: colors.inverseSurface }, text: { color: colors.inverseOnSurface } },
  // Outlined emphasis — no red fills
  danger: { wrap: { backgroundColor: "transparent", borderColor: colors.outline }, text: { color: colors.onSurface } },
  stop: { wrap: { backgroundColor: "#B42318", borderColor: "#B42318" }, text: { color: "#FFFFFF" } },
} as const;

export function Button({
  label,
  onPress,
  tone = "primary",
  disabled,
  block = true,
}: {
  label: string;
  onPress: () => void;
  tone?: keyof typeof BUTTON_TONES;
  disabled?: boolean;
  block?: boolean;
}) {
  const look = BUTTON_TONES[tone] || BUTTON_TONES.primary;
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: Boolean(disabled) }}
      android_ripple={{ color: "#20D6A033" }}
      style={({ pressed }) => [
        styles.button,
        look.wrap,
        !block && styles.buttonInline,
        disabled && styles.disabled,
        pressed && !disabled && styles.buttonPressed,
      ]}
    >
      <Text style={[styles.buttonText, look.text]}>{label}</Text>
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

export function Grid({ children, columns = 2, gap = 10 }: { children: ReactNode; columns?: 1 | 2 | 3 | 4; gap?: number }) {
  const tileWidth = columns === 1 ? "100%" : columns === 2 ? "48%" : columns === 3 ? "31%" : "22%";
  return (
    <View style={[styles.grid, { gap }]}>
      {Children.map(children, (child, index) =>
        child == null ? null : (
          <View key={index} style={{ width: tileWidth, flexGrow: columns === 1 ? 0 : 1, minWidth: columns === 1 ? "100%" : columns === 2 ? "46%" : 72 }}>
            {child}
          </View>
        ),
      )}
    </View>
  );
}

/** Pulsing placeholder that mirrors the eventual content shape. */
export function Skeleton({ height = 16, width = "100%", radius = 8, style }: { height?: number; width?: number | `${number}%`; radius?: number; style?: ViewStyle }) {
  const pulse = useRef(new Animated.Value(0.35)).current;
  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(pulse, { toValue: 0.85, duration: 700, useNativeDriver: true }),
        Animated.timing(pulse, { toValue: 0.35, duration: 700, useNativeDriver: true }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [pulse]);
  return (
    <Animated.View
      accessibilityLabel="Loading"
      style={[
        {
          height,
          width,
          borderRadius: radius,
          backgroundColor: colors.twilight,
          opacity: pulse,
        },
        style,
      ]}
    />
  );
}

export function SkeletonCard({ lines = 3 }: { lines?: number }) {
  return (
    <Card>
      <Skeleton height={12} width="34%" />
      <Skeleton height={22} width="62%" />
      {Array.from({ length: lines }).map((_, i) => (
        <Skeleton key={i} height={14} width={i === lines - 1 ? "48%" : "100%"} />
      ))}
    </Card>
  );
}

export function SkeletonGrid({ tiles = 4, columns = 2 }: { tiles?: number; columns?: 1 | 2 | 3 | 4 }) {
  return (
    <Grid columns={columns}>
      {Array.from({ length: tiles }).map((_, i) => (
        <Card key={i} style={{ minHeight: 88 }}>
          <Skeleton height={12} width="50%" />
          <Skeleton height={20} width="70%" />
        </Card>
      ))}
    </Grid>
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
  if (value == null) return <Muted>Nothing to show yet.</Muted>;
  if (Array.isArray(value)) {
    if (!value.length) return <Muted>Nothing here yet.</Muted>;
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
  screen: { flex: 1, backgroundColor: colors.background },
  screenBody: { padding: 16, paddingBottom: 40, gap: 12 },
  screenFlush: { paddingHorizontal: 0, paddingTop: 8, gap: 0 },
  block: { marginBottom: 4 },
  title: { color: colors.onSurface, fontSize: 24, fontWeight: "700" },
  detail: { color: colors.onSurfaceVariant, marginTop: 4, fontSize: 16, lineHeight: 24 },
  card: {
    backgroundColor: colors.surfaceContainer,
    borderColor: colors.line,
    borderWidth: 1,
    borderRadius: 14,
    padding: 14,
    gap: 8,
  },
  label: { color: colors.onSurfaceVariant, fontSize: 12, textTransform: "uppercase", letterSpacing: 0.5, fontWeight: "600" },
  muted: { color: colors.onSurfaceVariant, fontSize: 16, lineHeight: 24 },
  error: { color: colors.danger, fontSize: 16, lineHeight: 24 },
  notice: { color: colors.primary, fontSize: 16, lineHeight: 24 },
  fieldWrap: { gap: 6 },
  fieldLabel: { color: colors.onSurface, fontSize: 14, fontWeight: "600" },
  input: {
    backgroundColor: colors.surface,
    borderColor: colors.outline,
    borderWidth: 1,
    borderRadius: 12,
    color: colors.onSurface,
    fontSize: 16,
    minHeight: 48,
    paddingHorizontal: 14,
    paddingVertical: 12,
  },
  button: {
    minHeight: 48,
    borderRadius: 12,
    borderWidth: 1,
    paddingVertical: 12,
    paddingHorizontal: 16,
    alignItems: "center",
    justifyContent: "center",
  },
  buttonInline: { alignSelf: "flex-start", minWidth: 120 },
  buttonPressed: { opacity: 0.88 },
  disabled: { opacity: 0.45 },
  buttonText: { fontWeight: "700", fontSize: 16, letterSpacing: 0.2 },
  row: { flexDirection: "row", justifyContent: "space-between", gap: 12, paddingVertical: 4 },
  rowLabel: { color: colors.muted, flex: 1, fontSize: 16 },
  rowValue: { color: colors.text, flex: 1.2, textAlign: "right", fontSize: 16, fontWeight: "600" },
  nested: { marginTop: 6, gap: 4 },
  grid: { flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between" },
});
