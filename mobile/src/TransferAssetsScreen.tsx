import { useEffect, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { apiJson } from "./api";
import { Button, Card, ErrorText, Field, Label, Muted, Notice, Screen, Title } from "./ui";
import { colors } from "./theme";

type TransferRow = {
  id: string;
  kind: string;
  amount: string;
  unit: string;
  status: string;
  direction: string;
  counterpart: string;
  seconds_remaining: number;
  progress: number;
  can_cancel: boolean;
};

type Overview = {
  delay_seconds: number;
  mining_available: string;
  investor_available: string;
  outgoing: TransferRow[];
  incoming: TransferRow[];
};

function timeLeft(seconds: number) {
  const safe = Math.max(0, seconds);
  const minutes = Math.floor(safe / 60);
  const rest = safe % 60;
  if (minutes >= 60) return `${Math.floor(minutes / 60)}h ${minutes % 60}m left`;
  return `${minutes}m ${rest}s left`;
}

export function TransferProgress({ row }: { row: TransferRow }) {
  const pct = Math.round(Math.max(0, Math.min(1, row.progress || 0)) * 100);
  const incoming = row.direction === "in";
  return (
    <Card>
      <Label>{incoming ? "Incoming" : "Outgoing"} · {row.kind === "mining" ? "Mining" : "Investor"}</Label>
      <Text style={{ color: colors.onSurface, fontSize: 20, fontWeight: "700" }}>
        {row.amount} {row.unit}
      </Text>
      <Muted>
        {incoming ? "From" : "To"} {row.counterpart}
      </Muted>
      {row.status === "pending" ? (
        <>
          <View style={{ height: 8, borderRadius: 8, backgroundColor: colors.surfaceContainer, overflow: "hidden", marginTop: 8 }}>
            <View style={{ width: `${pct}%`, height: 8, backgroundColor: colors.primary }} />
          </View>
          <Muted>
            {pct}% · {timeLeft(row.seconds_remaining)}
          </Muted>
        </>
      ) : (
        <Muted>{row.status === "completed" ? "Arrived" : row.status}</Muted>
      )}
    </Card>
  );
}

export function IncomingAssets({ kind }: { kind?: "mining" | "investor" }) {
  const [rows, setRows] = useState<TransferRow[]>([]);
  useEffect(() => {
    let alive = true;
    function load() {
      apiJson<Overview>("/api/v1/peer-transfers")
        .then((body) => {
          if (!alive) return;
          setRows((body.incoming || []).filter((row) => row.status === "pending" && (!kind || row.kind === kind)));
        })
        .catch(() => undefined);
    }
    load();
    const timer = setInterval(load, 5000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [kind]);
  if (!rows.length) return null;
  return (
    <>
      {rows.map((row) => (
        <TransferProgress key={row.id} row={row} />
      ))}
    </>
  );
}

export function TransferAssetsScreen() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [kind, setKind] = useState<"mining" | "investor">("mining");
  const [email, setEmail] = useState("");
  const [amount, setAmount] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      const body = await apiJson<Overview>("/api/v1/peer-transfers");
      setData(body);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Transfers could not be loaded");
    }
  }

  useEffect(() => {
    load();
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, []);

  const available = kind === "mining" ? data?.mining_available || "0" : data?.investor_available || "0";
  const unit = kind === "mining" ? "PCoin" : "USDT";

  return (
    <Screen>
      <Title title="Transfer assets" detail="Send mining or Investor assets by email. The other person is not shown a member list. Delivery waits 1 hour." />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>
      <Card>
        <Label>Asset</Label>
        <View style={{ flexDirection: "row", gap: 8 }}>
          {(["mining", "investor"] as const).map((item) => (
            <Pressable
              key={item}
              onPress={() => setKind(item)}
              accessibilityRole="button"
              accessibilityState={{ selected: kind === item }}
              style={{ flex: 1, minHeight: 48, justifyContent: "center" }}
            >
              <Card style={{ borderColor: kind === item ? colors.primary : colors.outlineVariant }}>
                <Text style={{ color: colors.onSurface, fontWeight: "700" }}>{item === "mining" ? "Mining" : "Investor"}</Text>
              </Card>
            </Pressable>
          ))}
        </View>
        <Muted>
          Available {available} {unit}
        </Muted>
        <Field label="Recipient email" value={email} onChangeText={setEmail} placeholder="Email" autoCapitalize="none" keyboardType="email-address" />
        <Field label="Amount" value={amount} onChangeText={setAmount} placeholder="Amount" keyboardType="decimal-pad" />
        <Button
          label={busy ? "Starting…" : "Start transfer"}
          disabled={busy || !email || !amount}
          onPress={() => {
            setBusy(true);
            setMessage("");
            apiJson("/api/v1/peer-transfers", { method: "POST", body: JSON.stringify({ kind, amount, email }) })
              .then(() => {
                setMessage("Transfer started. The assets arrive after 1 hour.");
                setAmount("");
                return load();
              })
              .catch((err: Error) => setMessage(err.message))
              .finally(() => setBusy(false));
          }}
        />
      </Card>
      <Label>Incoming</Label>
      {(data?.incoming || []).length ? (data?.incoming || []).map((row) => <TransferProgress key={row.id} row={row} />) : <Muted>No incoming assets.</Muted>}
      <Label>Outgoing</Label>
      {(data?.outgoing || []).length ? (
        (data?.outgoing || []).map((row) => (
          <View key={row.id}>
            <TransferProgress row={row} />
            {row.can_cancel ? (
              <Button
                label="Cancel transfer"
                tone="ghost"
                onPress={() =>
                  apiJson(`/api/v1/peer-transfers/${row.id}/cancel`, { method: "POST" })
                    .then(() => {
                      setMessage("Transfer cancelled. The assets are available again.");
                      return load();
                    })
                    .catch((err: Error) => setMessage(err.message))
                }
              />
            ) : null}
          </View>
        ))
      ) : (
        <Muted>No outgoing transfers.</Muted>
      )}
    </Screen>
  );
}
