import { useEffect, useMemo, useState } from "react";
import { Pressable, Text } from "react-native";
import { apiJson, type User } from "./api";
import { Button, Card, ErrorText, Field, Muted, Notice, Screen, Title } from "./ui";
import { colors } from "./theme";

export const OWNER_EMAIL = "willeratmit12@gmail.com";

type AppUser = {
  id: string;
  email: string;
  name: string;
  version: string;
  version_code: number;
  status: "latest" | "older" | "unknown";
  push_ready: boolean;
  reported_at: string;
};

type AppUsers = {
  latest_version: string;
  latest_version_code: number;
  latest_count: number;
  older_count: number;
  unknown_count: number;
  users: AppUser[];
};

export function isOwnerAdmin(user: User | null) {
  return Boolean(user && user.email.trim().toLowerCase() === OWNER_EMAIL);
}

export function AdminPushScreen({ user }: { user: User }) {
  const [rows, setRows] = useState<AppUsers | null>(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<"all" | "latest" | "older" | "unknown">("all");
  const [selected, setSelected] = useState<AppUser | null>(null);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [message, setMessage] = useState("");
  useEffect(() => {
    let cancelled = false;
    function load() {
      apiJson<AppUsers>("/api/v1/admin/app-users")
        .then((body) => {
          if (cancelled) return;
          setRows(body);
          setError("");
        })
        .catch((err: Error) => {
          if (!cancelled) setError(err.message);
        });
    }
    load();
    const timer = setInterval(load, 15000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);
  const people = useMemo(() => {
    const list = rows?.users || [];
    if (filter === "all") return list;
    return list.filter((row) => row.status === filter);
  }, [rows, filter]);

  if (!isOwnerAdmin(user)) {
    return (
      <Screen>
        <Title title="Phone notices" detail="Only the Maestro owner can open this screen." />
      </Screen>
    );
  }

  return (
    <Screen>
      <Title title="Phone notices" detail="See who installed the latest Maestro, and send one person a phone notice." />
      <ErrorText>{error}</ErrorText>
      <Notice>{message}</Notice>
      <Card>
        <Muted>
          Latest published app: {rows?.latest_version || "—"} ({rows?.latest_version_code || "—"})
        </Muted>
        <Muted>
          On the latest app: {rows?.latest_count ?? 0}. Older app: {rows?.older_count ?? 0}. Version not reported yet: {rows?.unknown_count ?? 0}.
        </Muted>
      </Card>
      <Button label="Everyone" tone={filter === "all" ? "primary" : "ghost"} onPress={() => setFilter("all")} />
      <Button label="Latest app" tone={filter === "latest" ? "primary" : "ghost"} onPress={() => setFilter("latest")} />
      <Button label="Older app" tone={filter === "older" ? "primary" : "ghost"} onPress={() => setFilter("older")} />
      <Button label="Not reported" tone={filter === "unknown" ? "primary" : "ghost"} onPress={() => setFilter("unknown")} />
      {people.map((person) => (
        <Pressable key={person.id} onPress={() => setSelected(person)}>
          <Card>
            <Text style={{ color: colors.text, fontWeight: "700" }}>{person.name || person.email}</Text>
            <Muted>{person.email}</Muted>
            <Muted>
              {person.status === "latest"
                ? `Latest app ${person.version}`
                : person.status === "older"
                  ? `Older app ${person.version}`
                  : "Version not reported yet"}
              {person.push_ready ? " · phone notices on" : " · phone notices off"}
            </Muted>
            {selected?.id === person.id ? <Muted>Selected for a phone notice</Muted> : null}
          </Card>
        </Pressable>
      ))}
      <Field label="Title" value={title} onChangeText={setTitle} placeholder="Notice title" />
      <Field label="Message" value={body} onChangeText={setBody} placeholder="What this person should see" />
      <Button
        label={selected ? `Send to ${selected.email}` : "Choose a person first"}
        onPress={() => {
          if (!selected) {
            setMessage("Choose a person first.");
            return;
          }
          apiJson("/api/v1/admin/push", {
            method: "POST",
            body: JSON.stringify({ user_id: selected.id, title, body }),
          })
            .then(() => {
              setMessage(`Phone notice sent to ${selected.email}.`);
              setTitle("");
              setBody("");
            })
            .catch((err: Error) => setMessage(err.message));
        }}
      />
    </Screen>
  );
}
