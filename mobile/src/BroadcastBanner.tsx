import { Text, View } from "react-native";
import { colors } from "./theme";

export type BroadcastAlert = {
  id: string;
  title: string;
  body: string;
  created_at?: string;
};

export function BroadcastBanner({ alert }: { alert: BroadcastAlert | null }) {
  if (!alert) return null;
  return (
    <View
      accessibilityRole="alert"
      accessibilityLiveRegion="polite"
      accessibilityLabel={`${alert.title}. ${alert.body}`}
      style={{
        marginHorizontal: 12,
        marginBottom: 8,
        paddingHorizontal: 14,
        paddingVertical: 12,
        borderRadius: 12,
        backgroundColor: "#FFFFFF",
        minHeight: 48,
      }}
    >
      <Text style={{ color: "#33415C", fontWeight: "700", fontSize: 16 }}>{alert.title}</Text>
      <Text style={{ color: "#5C677D", marginTop: 4, fontSize: 14 }}>{alert.body}</Text>
    </View>
  );
}
