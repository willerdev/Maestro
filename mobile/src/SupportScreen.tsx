import { useEffect, useMemo, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { apiJson } from "./api";
import { Button, Card, ErrorText, Field, Muted, Screen } from "./ui";
import { colors } from "./theme";

type Topic = { id: string; title: string; question: string };
type ThreadSummary = { id: string; topic: string; preview: string; updated_at: string };
type Message = { id: string; role: string; body: string };
type Home = { greeting: string; topics: Topic[]; threads: ThreadSummary[]; open_items?: string[] };
type Thread = { id: string; topic: string; messages: Message[] };

export function SupportScreen({ name }: { name: string }) {
  const [home, setHome] = useState<Home | null>(null);
  const [thread, setThread] = useState<Thread | null>(null);
  const [view, setView] = useState<"help" | "messages" | "chat">("help");
  const [query, setQuery] = useState("");
  const [draft, setDraft] = useState("");
  const [topic, setTopic] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function loadHome() {
    try {
      const body = await apiJson<Home>("/api/v1/support");
      setHome(body);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Support could not be loaded");
    }
  }

  useEffect(() => {
    let cancelled = false;
    apiJson<Home>("/api/v1/support")
      .then((body) => {
        if (cancelled) return;
        setHome(body);
        setError("");
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Support could not be loaded");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const topics = useMemo(() => {
    const rows = home?.topics || [];
    const needle = query.trim().toLowerCase();
    if (!needle) return rows;
    return rows.filter((row) => `${row.title} ${row.question}`.toLowerCase().includes(needle));
  }, [home, query]);

  async function openChat(nextTopic: string, question: string, threadId?: string) {
    setBusy(true);
    setError("");
    setTopic(nextTopic);
    setView("chat");
    try {
      if (question) {
        const body = await apiJson<Thread>("/api/v1/support/ask", {
          method: "POST",
          body: JSON.stringify({ message: question, topic: nextTopic, thread_id: threadId || null }),
        });
        setThread(body);
        setDraft("");
        loadHome();
      } else if (threadId) {
        const body = await apiJson<Thread>(`/api/v1/support/threads/${threadId}`);
        setThread(body);
      } else {
        setThread(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Support could not answer");
    } finally {
      setBusy(false);
    }
  }

  async function send() {
    const message = draft.trim();
    if (!message || busy) return;
    setBusy(true);
    setError("");
    try {
      const body = await apiJson<Thread>("/api/v1/support/ask", {
        method: "POST",
        body: JSON.stringify({ message, topic, thread_id: thread?.id || null }),
      });
      setThread(body);
      setDraft("");
      loadHome();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Support could not answer");
    } finally {
      setBusy(false);
    }
  }

  if (view === "chat") {
    const messages = thread?.messages || [{ id: "hello", role: "assistant", body: "Welcome to Maestro support. How may we help you today?" }];
    return (
      <Screen>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
          <Pressable
            onPress={() => {
              setView("help");
              setThread(null);
              loadHome();
            }}
            accessibilityRole="button"
            accessibilityLabel="Back to help"
            style={{ width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center", backgroundColor: colors.panel }}
          >
            <Ionicons name="arrow-back" size={20} color={colors.onSurface} />
          </Pressable>
          <View style={{ width: 40, height: 40, borderRadius: 12, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" }}>
            <Ionicons name="chatbubble-ellipses" size={20} color={colors.onPrimary} />
          </View>
          <View style={{ flex: 1 }}>
            <Text style={{ color: colors.onSurface, fontWeight: "800", fontSize: 18 }}>Maestro</Text>
            <Muted>Support can also help</Muted>
          </View>
        </View>
        <Text style={{ color: colors.onSurfaceVariant, textAlign: "center", marginTop: 4 }}>Ask about wallet, Investor, mining, and the rest of Maestro.</Text>
        <ErrorText>{error}</ErrorText>
        {messages.map((row) => (
          <View key={row.id} style={{ alignSelf: row.role === "user" ? "flex-end" : "flex-start", maxWidth: "88%", gap: 4 }}>
            <View
              style={{
                backgroundColor: row.role === "user" ? colors.primary : colors.panel,
                borderRadius: 18,
                paddingHorizontal: 14,
                paddingVertical: 12,
              }}
            >
              <Text style={{ color: row.role === "user" ? colors.onPrimary : colors.onSurface, fontSize: 15, lineHeight: 21 }}>{row.body}</Text>
            </View>
            {row.role !== "user" ? <Muted>Maestro · Just now</Muted> : null}
          </View>
        ))}
        {busy ? <Muted>Maestro is answering…</Muted> : null}
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 8 }}>
          {(home?.topics || []).map((row) => (
            <Pressable
              key={row.id}
              onPress={() => openChat(row.id, row.question, thread?.id)}
              accessibilityRole="button"
              accessibilityLabel={row.title}
              style={{ borderWidth: 1, borderColor: colors.line, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 8, backgroundColor: colors.surface }}
            >
              <Text style={{ color: colors.onSurface, fontWeight: "600" }}>{row.title}</Text>
            </Pressable>
          ))}
        </View>
        <Field label="Message" value={draft} onChangeText={setDraft} placeholder="Ask a question" />
        <Button label={busy ? "Sending…" : "Send"} onPress={send} disabled={busy || !draft.trim()} />
      </Screen>
    );
  }

  if (view === "messages") {
    return (
      <Screen>
        <Pressable onPress={() => setView("help")} accessibilityRole="button" accessibilityLabel="Back to help">
          <Muted>Back to help</Muted>
        </Pressable>
        <Text style={{ color: colors.onSurfaceVariant, fontSize: 22 }}>Messages</Text>
        <Text style={{ color: colors.onSurface, fontSize: 28, fontWeight: "800" }}>Your conversations</Text>
        <ErrorText>{error}</ErrorText>
        {(home?.threads || []).length ? (
          <Card>
            {(home?.threads || []).map((row, index) => (
              <Pressable
                key={row.id}
                onPress={() => openChat(row.topic, "", row.id)}
                accessibilityRole="button"
                style={{
                  minHeight: 52,
                  justifyContent: "center",
                  borderTopWidth: index ? 1 : 0,
                  borderTopColor: colors.line,
                  paddingVertical: 10,
                }}
              >
                <Text style={{ color: colors.onSurface, fontWeight: "700" }}>{row.preview || "Conversation"}</Text>
              </Pressable>
            ))}
          </Card>
        ) : (
          <Muted>No messages yet.</Muted>
        )}
        <Button label="Send us a message" onPress={() => openChat("", "")} />
      </Screen>
    );
  }

  const first = (name || home?.greeting || "").trim().split(/\s+/)[0];
  return (
    <Screen>
      <View style={{ gap: 2, marginBottom: 4 }}>
        <Text style={{ color: colors.onSurfaceVariant, fontSize: 26, fontWeight: "600" }}>{first ? `Hi ${first}` : "Hi"}</Text>
        <Text style={{ color: colors.onSurface, fontSize: 30, fontWeight: "800" }}>How can we help?</Text>
      </View>
      <ErrorText>{error}</ErrorText>
      {(home?.open_items || []).length ? (
        <Card>
          <Text style={{ color: colors.onSurface, fontWeight: "700" }}>On this login</Text>
          {(home?.open_items || []).map((item) => (
            <Muted key={item}>{item}</Muted>
          ))}
        </Card>
      ) : null}
      <Card>
        <Pressable onPress={() => setView("messages")} accessibilityRole="button" accessibilityLabel="Messages" style={{ minHeight: 52, flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 16 }}>Messages</Text>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
            {(home?.threads || []).length ? (
              <View style={{ minWidth: 22, height: 22, borderRadius: 11, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center", paddingHorizontal: 6 }}>
                <Text style={{ color: colors.onPrimary, fontWeight: "700", fontSize: 12 }}>{home?.threads.length}</Text>
              </View>
            ) : null}
            <Ionicons name="chevron-forward" size={18} color={colors.onSurfaceVariant} />
          </View>
        </Pressable>
        <View style={{ height: 1, backgroundColor: colors.line }} />
        <Pressable onPress={() => setQuery("")} accessibilityRole="button" accessibilityLabel="Help" style={{ minHeight: 52, flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 16 }}>Help</Text>
          <Ionicons name="help-circle" size={20} color={colors.primary} />
        </Pressable>
      </Card>
      <Pressable onPress={() => openChat("", "")} accessibilityRole="button" accessibilityLabel="Send us a message">
        <Card>
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
            <View style={{ flex: 1, paddingRight: 12 }}>
              <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 16 }}>Send us a message</Text>
              <Muted>Ask about a pending deposit, withdrawal, transfer, or account.</Muted>
            </View>
            <Ionicons name="send" size={18} color={colors.primary} />
          </View>
        </Card>
      </Pressable>
      <Card>
        <Field value={query} onChangeText={setQuery} placeholder="Search for help" />
        {topics.map((row, index) => (
          <Pressable
            key={row.id}
            onPress={() => openChat(row.id, row.question)}
            accessibilityRole="button"
            accessibilityLabel={row.question}
            style={{
              minHeight: 52,
              flexDirection: "row",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 12,
              borderTopWidth: 1,
              borderTopColor: colors.line,
              paddingVertical: 10,
            }}
          >
            <Text style={{ color: colors.onSurface, fontWeight: "600", flex: 1 }}>{row.question}</Text>
            <Ionicons name="chevron-forward" size={18} color={colors.onSurfaceVariant} />
          </Pressable>
        ))}
        {!topics.length ? <Muted>No help topics match that search.</Muted> : null}
      </Card>
    </Screen>
  );
}
