import { useEffect, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { apiJson } from "./api";
import { Badge, Button, Card, ErrorText, Label, Muted, Screen, SkeletonCard, Title } from "./ui";
import { colors } from "./theme";

type Delivery = {
  channel?: string;
  provider?: string;
  status?: string;
  error_code?: string;
};

type Notice = {
  id: string;
  channel: string;
  title: string;
  body: string;
  status: string;
  read_at: string | null;
  created_at?: string | null;
  deliveries?: Delivery[];
};

function channelLabel(channel: string) {
  const value = channel.toLowerCase();
  if (value === "whatsapp") return "WhatsApp";
  if (value === "telegram") return "Telegram";
  if (value === "email") return "Email";
  if (value === "in_app") return "In app";
  if (value === "push") return "Phone";
  if (value === "sms") return "SMS";
  if (value === "webhook") return "Webhook";
  return channel || "Notice";
}

function statusLabel(status: string) {
  const value = (status || "").toLowerCase();
  if (value === "sent") return "Sent";
  if (value === "failed") return "Failed";
  if (value === "pending") return "Pending";
  if (value === "circuit_open") return "Paused";
  return status || "Unknown";
}

function whenLabel(value?: string | null) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

export function NotificationsScreen({ openSetup }: { openSetup: () => void }) {
  const [rows, setRows] = useState<Notice[] | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  async function load() {
    setLoading(true);
    try {
      const body = await apiJson<Notice[]>("/api/v1/notifications");
      setRows(Array.isArray(body) ? body : []);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Notifications could not be loaded");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function markRead(row: Notice) {
    if (row.read_at) return;
    try {
      await apiJson(`/api/v1/notifications/${row.id}/read`, { method: "POST" });
      setRows((current) =>
        (current || []).map((item) => (item.id === row.id ? { ...item, read_at: new Date().toISOString() } : item)),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "That notice could not be marked read");
    }
  }

  const unread = (rows || []).filter((row) => !row.read_at).length;

  return (
    <Screen>
      <Title
        title="Notifications"
        detail="Every notice for this login, including WhatsApp and Telegram sends."
      />
      <ErrorText>{error}</ErrorText>
      <Button label="Channel setup" tone="ghost" onPress={openSetup} />
      <Button label="Refresh" tone="ghost" onPress={() => load()} />
      {unread ? <Muted>{unread} unread</Muted> : null}
      {loading && rows == null ? <SkeletonCard lines={5} /> : null}
      {!loading && rows && rows.length === 0 ? (
        <Card>
          <Text style={{ color: colors.text, fontWeight: "700", fontSize: 18 }}>No notifications yet</Text>
          <Muted>Deposit, trade, WhatsApp, Telegram, and email notices will show here after they are sent.</Muted>
        </Card>
      ) : null}
      {(rows || []).map((row) => {
        const delivery = (row.deliveries || [])[0];
        return (
          <Pressable
            key={row.id}
            onPress={() => markRead(row)}
            accessibilityRole="button"
            accessibilityLabel={`${row.title}. ${channelLabel(row.channel)}. ${row.read_at ? "Read" : "Unread"}`}
            android_ripple={{ color: "#979DAC33" }}
          >
            <Card style={{ borderColor: row.read_at ? colors.line : colors.accent }}>
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <Label>{channelLabel(row.channel)}</Label>
                {!row.read_at ? <Badge label="New" /> : null}
              </View>
              <Text style={{ color: colors.text, fontWeight: "700", fontSize: 18 }}>{row.title || "Maestro"}</Text>
              <Muted>{row.body}</Muted>
              <Muted>
                {statusLabel(row.status)}
                {whenLabel(row.created_at) ? ` · ${whenLabel(row.created_at)}` : ""}
                {delivery?.provider ? ` · ${delivery.provider}` : ""}
              </Muted>
              {delivery?.error_code ? <Muted>{delivery.error_code}</Muted> : null}
            </Card>
          </Pressable>
        );
      })}
    </Screen>
  );
}
