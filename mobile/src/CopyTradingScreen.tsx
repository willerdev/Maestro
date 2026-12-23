import { useEffect, useState } from "react";
import { Text } from "react-native";
import { apiJson } from "./api";
import { Button, Card, ErrorText, Field, Label, Muted, Notice, Screen, Title } from "./ui";
import { colors } from "./theme";

type Account = { id: string; display_name: string; connection_method: string; status: string };
type Link = { id: string; master_account_id: string; follower_account_id: string; volume_scale: string; enabled: boolean };

const MT5 = new Set(["metaapi", "local_mt5", "passprop"]);

export function CopyTradingScreen({ openTrades }: { openTrades?: () => void }) {
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [links, setLinks] = useState<Link[]>([]);
  const [master, setMaster] = useState("");
  const [follower, setFollower] = useState("");
  const [scale, setScale] = useState("1");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function load() {
    try {
      const [rows, copies] = await Promise.all([apiJson<Account[]>("/api/v1/accounts"), apiJson<Link[]>("/api/v1/copy-links")]);
      setAccounts(rows.filter((row) => MT5.has(row.connection_method)));
      setLinks(copies);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Copy trading could not be loaded");
    }
  }

  useEffect(() => {
    load();
  }, []);

  const names = Object.fromEntries(accounts.map((row) => [row.id, row.display_name]));

  return (
    <Screen>
      <Title title="Copy trading" detail="Choose a master MetaTrader 5 account and a follower. Volume scale multiplies copied size." />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>
      {openTrades ? <Button label="Current copied trades" tone="ghost" onPress={openTrades} /> : null}
      <Card>
        <Label>Master account id</Label>
        {accounts.map((row) => (
          <Button key={`m-${row.id}`} label={`${master === row.id ? "Master · " : ""}${row.display_name}`} tone={master === row.id ? "primary" : "ghost"} onPress={() => setMaster(row.id)} />
        ))}
        <Label>Follower account id</Label>
        {accounts.map((row) => (
          <Button key={`f-${row.id}`} label={`${follower === row.id ? "Follower · " : ""}${row.display_name}`} tone={follower === row.id ? "primary" : "ghost"} onPress={() => setFollower(row.id)} />
        ))}
        <Field label="Volume scale" value={scale} onChangeText={setScale} placeholder="1" keyboardType="decimal-pad" />
        <Button
          label="Save copy link"
          onPress={() =>
            apiJson("/api/v1/copy-links", {
              method: "POST",
              body: JSON.stringify({ master_account_id: master, follower_account_id: follower, volume_scale: scale || "1" }),
            })
              .then(() => {
                setMessage("Copy link saved.");
                return load();
              })
              .catch((err: Error) => setMessage(err.message))
          }
        />
      </Card>
      {links.map((row) => (
        <Card key={row.id}>
          <Text style={{ color: colors.text, fontWeight: "700" }}>
            {names[row.master_account_id] || "Master"} → {names[row.follower_account_id] || "Follower"}
          </Text>
          <Muted>
            Scale {row.volume_scale} · {row.enabled ? "On" : "Off"}
          </Muted>
          {row.enabled ? (
            <Button
              label="Turn copy off"
              tone="ghost"
              onPress={() =>
                apiJson(`/api/v1/copy-links/${row.id}`, { method: "DELETE" })
                  .then(() => load())
                  .catch((err: Error) => setMessage(err.message))
              }
            />
          ) : null}
        </Card>
      ))}
      {!accounts.length ? (
        <Card>
          <Label>No MetaTrader 5 account yet</Label>
          <Muted>Copy trading stays empty until a master account is connected. Open trades to connect MetaTrader or recover a login MetaAPI already has.</Muted>
          {openTrades ? <Button label="Connect or recover MetaTrader" onPress={openTrades} /> : null}
        </Card>
      ) : null}
    </Screen>
  );
}
