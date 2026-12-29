import { Pressable, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { Card, Muted, Screen, Title } from "./ui";
import { colors } from "./theme";

type Open = (route: { name: "privacy" } | { name: "terms" } | { name: "updates" }) => void;

const DEVICE_NOTE =
  "Create account and password reset are no longer available in the Maestro app. All of your assets are secured only by your device security. Most of the performance is regulated by your phone hardware specs.";
const UPDATE_NOTE = "Users need to be on the latest update in order to have a smooth experience.";

export function SoftwareScreen({ open }: { open: Open }) {
  const items: [("Privacy" | "Terms and conditions"), { name: "privacy" } | { name: "terms" }, keyof typeof Ionicons.glyphMap][] = [
    ["Privacy", { name: "privacy" }, "shield-checkmark"],
    ["Terms and conditions", { name: "terms" }, "document-text"],
  ];
  return (
    <Screen>
      <Title title="Software" detail="Privacy, terms, and the notes that apply to this Maestro app." />
      {items.map(([label, route, icon]) => (
        <Pressable
          key={label}
          onPress={() => open(route)}
          accessibilityRole="button"
          accessibilityLabel={label}
          android_ripple={{ color: "#20D6A033" }}
          style={{ minHeight: 72, backgroundColor: colors.panel, borderColor: colors.line, borderWidth: 1, borderRadius: 14, padding: 16, flexDirection: "row", alignItems: "center", gap: 12 }}
        >
          <Ionicons name={icon} size={24} color={colors.primary} />
          <Text style={{ color: colors.text, fontWeight: "700", fontSize: 16, flex: 1 }}>{label}</Text>
          <Ionicons name="chevron-forward" size={20} color={colors.muted} />
        </Pressable>
      ))}
    </Screen>
  );
}

export function PrivacyScreen({ open }: { open: Open }) {
  return (
    <Screen>
      <Title title="Privacy" detail="How Maestro protects access on this phone." />
      <Card>
        <Text style={{ color: colors.text, fontSize: 16, lineHeight: 24 }}>{DEVICE_NOTE}</Text>
      </Card>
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
