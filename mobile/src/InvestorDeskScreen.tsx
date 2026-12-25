import { useEffect, useState } from "react";
import { Linking, Pressable, Text, View } from "react-native";
import { apiJson } from "./api";
import { IncomingAssets } from "./TransferAssetsScreen";
import { Button, Card, ErrorText, Field, Label, Muted, Notice, Screen, SkeletonCard, Title } from "./ui";
import { colors } from "./theme";

type Linkable = { id: string; display_name: string; account_number: string; status: string };
type Result = { id: string; as_of: string; realized_pnl: string; status: string };
type Withdrawal = { id: string; cycle_date: string; gross: string; fee: string; net: string; status: string; destination: string };
type Overview = {
  opted_in: boolean;
  status: string;
  market_mode: string;
  funded_amount: string;
  funded_at?: string;
  earning_starts_at?: string;
  earning_active?: boolean;
  wallet_available?: string;
  settled_balance: string;
  today_pnl: string;
  today_status: string;
  withdrawable: string;
  fee_rate: string;
  cycle_open: boolean;
  next_cycle_at: string;
  results: Result[];
  withdrawals: Withdrawal[];
  linkable_accounts: Linkable[];
  onboarding: { verified: boolean; signup_url: string; collects: string; reason: string };
  settlement: { verified: boolean; reason: string };
  disclosure: string;
  sessions: { open: string[]; real_market_open: boolean };
};

export function InvestorDeskScreen() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [mode, setMode] = useState("real");
  const [amount, setAmount] = useState("");
  const [quote, setQuote] = useState<{ gross: string; fee: string; net: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      const body = await apiJson<Overview>("/api/v1/investor-desk");
      setData(body);
      setMode(body.market_mode || "real");
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Investor could not be loaded");
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try {
      await work();
      await load();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Investor could not be updated");
    } finally {
      setBusy(false);
    }
  }

  if (!data && !error) {
    return (
      <Screen>
        <Title title="Investor" />
        <SkeletonCard lines={5} />
      </Screen>
    );
  }

  return (
    <Screen>
      <Title title="Investor" detail="Earning starts 24 hours after funding. The system creates the Qamar account. Withdrawals open at midnight UTC." />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>
      <IncomingAssets kind="investor" />

      <Card>
        <Label>How Investor works</Label>
        <Muted>{data?.disclosure}</Muted>
        <Muted>{data?.onboarding.collects}</Muted>
      </Card>

      {!data?.opted_in ? (
        <Card>
          <Label>Opt in</Label>
          <Muted>Choose how authorized trading should run after the broker account is linked.</Muted>
          <View style={{ flexDirection: "row", gap: 8 }}>
            {(["real", "synthetic"] as const).map((item) => (
              <Pressable
                key={item}
                onPress={() => setMode(item)}
                accessibilityRole="button"
                accessibilityState={{ selected: mode === item }}
                style={{ flex: 1, minHeight: 48, justifyContent: "center" }}
              >
                <Card style={{ borderColor: mode === item ? colors.primary : colors.outlineVariant }}>
                  <Text style={{ color: colors.text, fontWeight: "700" }}>{item === "real" ? "Real markets" : "Synthetic"}</Text>
                  <Muted>{item === "real" ? "Asian, London, New York" : "24/7 only if the broker confirms it"}</Muted>
                </Card>
              </Pressable>
            ))}
          </View>
          <Button
            label={busy ? "Saving…" : "Opt in to Investor"}
            disabled={busy}
            onPress={() =>
              run(async () => {
                await apiJson("/api/v1/investor-desk/consent", {
                  method: "POST",
                  body: JSON.stringify({ accepted: true, market_mode: mode }),
                });
                setMessage("Investor is on for this login.");
              })
            }
          />
        </Card>
      ) : null}

      {data?.opted_in ? (
        <>
          <Card>
            <Label>Account</Label>
            <Text style={{ color: colors.text, fontSize: 20, fontWeight: "700" }}>{statusLabel(data.status)}</Text>
            <Muted>Mode {data.market_mode === "synthetic" ? "Synthetic" : "Real markets"}</Muted>
            <Muted>
              Sessions {data.sessions.real_market_open ? data.sessions.open.join(", ") : "closed for new real-market orders"}
            </Muted>
          </Card>
          <Card>
            <Label>Balances</Label>
            <Text style={{ color: colors.text, fontSize: 20, fontWeight: "700" }}>{data.settled_balance} USDT settled</Text>
            <Muted>Funded {data.funded_amount} USDT</Muted>
            <Muted>Wallet {data.wallet_available || "0"} USDT</Muted>
            <Muted>
              Today {data.today_status === "confirmed" ? data.today_pnl || "0" : data.earning_active ? "pending" : "starts after 24 hours"}
            </Muted>
            {data.earning_starts_at ? (
              <Muted>
                {data.earning_active ? "Earning is active" : `Earning starts ${new Date(data.earning_starts_at).toUTCString()}`}
              </Muted>
            ) : null}
            <Muted>Withdrawable {data.withdrawable} USDT</Muted>
            <Button
              label="Refresh broker balance"
              tone="ghost"
              onPress={() =>
                run(async () => {
                  await apiJson("/api/v1/investor-desk/funded", { method: "POST", body: JSON.stringify({ amount: data.funded_amount || "0" }) });
                  setMessage("Funded amount refreshed from the broker-confirmed balance.");
                })
              }
            />
          </Card>
        </>
      ) : null}

      {data?.opted_in ? (
        <Card>
          <Label>Move wallet funds to Investor</Label>
          <Muted>This keeps the original wallet deposit in history and moves the amount into Investor.</Muted>
          <Field label="Amount from wallet" value={amount} onChangeText={setAmount} placeholder={data.wallet_available || "50"} keyboardType="decimal-pad" />
          <Button
            label={busy ? "Moving…" : "Transfer to Investor"}
            disabled={busy}
            onPress={() =>
              run(async () => {
                await apiJson("/api/v1/investor-desk/fund", { method: "POST", body: JSON.stringify({ amount }) });
                setMessage("Wallet funds moved to Investor. The deposit remains in wallet history.");
              })
            }
          />
        </Card>
      ) : null}

      {data?.opted_in && data.status !== "linked" ? (
        <Card>
          <Label>Broker signup</Label>
          {data.onboarding.verified && data.onboarding.signup_url ? (
            <>
              <Muted>Qamar collects identity checks on its own pages. Maestro does not send your Maestro password in the redirect.</Muted>
              <Button
                label="Open Qamar signup"
                onPress={() =>
                  run(async () => {
                    const body = await apiJson<{ signup_url: string }>("/api/v1/investor-desk/signup", { method: "POST" });
                    await Linking.openURL(body.signup_url);
                  })
                }
              />
            </>
          ) : (
            <Muted>{data.onboarding.reason}</Muted>
          )}
          <Label>Link a MetaTrader 5 account</Label>
          {(data.linkable_accounts || []).length ? (
            data.linkable_accounts.map((row) => (
              <Button
                key={row.id}
                label={`Link ${row.display_name}`}
                tone="ghost"
                onPress={() =>
                  run(async () => {
                    await apiJson("/api/v1/investor-desk/link", { method: "POST", body: JSON.stringify({ account_id: row.id }) });
                    setMessage("Link requested. Ownership stays pending until the broker confirms it.");
                  })
                }
              />
            ))
          ) : (
            <Muted>Connect a MetaTrader 5 account first, then return here to link it.</Muted>
          )}
        </Card>
      ) : null}

      {data?.opted_in && (data.status === "linked" || data.status === "funded") ? (
        <Card>
          <Label>Withdraw to Maestro wallet</Label>
          <Muted>Requests open at 00:00 UTC. Commission is {data.fee_rate}. Example: 100 gross, 8 fee, 92 net.</Muted>
          {!data.settlement.verified ? <Muted>{data.settlement.reason}</Muted> : null}
          <Field label="Gross amount" value={amount} onChangeText={setAmount} placeholder="100" keyboardType="decimal-pad" />
          <Button
            label="Preview fee"
            tone="ghost"
            onPress={() =>
              apiJson<{ gross: string; fee: string; net: string }>(`/api/v1/investor-desk/withdrawals/quote?amount=${encodeURIComponent(amount || "0")}`)
                .then(setQuote)
                .catch((err: Error) => setMessage(err.message))
            }
          />
          {quote ? (
            <Muted>
              Gross {quote.gross} · fee {quote.fee} · net {quote.net} to Maestro wallet
            </Muted>
          ) : null}
          <Button
            label={busy ? "Sending…" : "Request withdrawal"}
            disabled={busy || !data.cycle_open}
            onPress={() =>
              run(async () => {
                await apiJson("/api/v1/investor-desk/withdrawals", { method: "POST", body: JSON.stringify({ amount }) });
                setMessage("Withdrawal requested. The wallet is credited after settlement is confirmed.");
                setAmount("");
              })
            }
          />
          <Muted>Next cycle {data.next_cycle_at ? new Date(data.next_cycle_at).toUTCString() : "00:00 UTC"}</Muted>
        </Card>
      ) : null}

      {(data?.results || []).length ? (
        <Card>
          <Label>Daily results</Label>
          {data?.results.map((row) => (
            <Muted key={row.id}>
              {row.as_of} · {row.status === "confirmed" ? row.realized_pnl : "pending"} USDT
            </Muted>
          ))}
        </Card>
      ) : null}

      {(data?.withdrawals || []).length ? (
        <Card>
          <Label>Withdrawals</Label>
          {data?.withdrawals.map((row) => (
            <Muted key={row.id}>
              {row.cycle_date} · {row.status} · gross {row.gross} · fee {row.fee} · net {row.net}
            </Muted>
          ))}
        </Card>
      ) : null}
    </Screen>
  );
}

function statusLabel(status: string) {
  if (status === "linked") return "Broker account linked";
  if (status === "funded") return "Investor funded";
  if (status === "pending_broker") return "Waiting for broker confirmation";
  if (status === "consent") return "Opted in";
  return status || "Not started";
}
