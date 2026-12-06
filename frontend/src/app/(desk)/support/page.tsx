"use client";

import { FormEvent, useEffect, useState } from "react";
import { PageTitle } from "@/components/Shell";
import { apiJson, isSystemAdmin, type User } from "@/lib/api";

type Prefs = {
  phone: string;
  enabled: boolean;
  categories: Record<string, boolean>;
};

type Ticket = {
  id: string;
  subject: string;
  body: string;
  status: string;
  admin_reply: string;
  created_at: string;
  user_email?: string;
};

const CATEGORY_LABELS: Record<string, string> = {
  logins: "Logins",
  deposits: "Deposits",
  withdrawals: "Withdrawals",
  fees: "Fees deducted",
  contracts: "Contract revenue",
  mining: "Mining income",
  conversions: "Mining conversions",
  support: "Support replies",
};

export default function SupportPage() {
  const [me, setMe] = useState<User | null>(null);
  const [prefs, setPrefs] = useState<Prefs | null>(null);
  const [phone, setPhone] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [categories, setCategories] = useState<Record<string, boolean>>({});
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [message, setMessage] = useState("");
  const [replyDrafts, setReplyDrafts] = useState<Record<string, string>>({});
  const admin = isSystemAdmin(me?.roles);

  function load() {
    apiJson<Prefs>("/api/v1/whatsapp/notify")
      .then((body) => {
        setPrefs(body);
        setPhone(body.phone || "");
        setEnabled(body.enabled);
        setCategories(body.categories || {});
      })
      .catch(() => undefined);
    apiJson<Ticket[]>("/api/v1/support/tickets")
      .then(setTickets)
      .catch(() => undefined);
  }

  useEffect(() => {
    apiJson<User>("/api/v1/auth/me").then(setMe).catch(() => undefined);
    load();
  }, []);

  async function savePrefs(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      const body = await apiJson<Prefs>("/api/v1/whatsapp/notify", {
        method: "PUT",
        body: JSON.stringify({ phone, enabled, categories }),
      });
      setPrefs(body);
      setPhone(body.phone || "");
      setMessage("WhatsApp updates saved. Choose the categories you want below.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not save phone");
    }
  }

  async function sendTest() {
    try {
      await apiJson("/api/v1/whatsapp/notify/test", { method: "POST" });
      setMessage("Test sent to your WhatsApp number.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Test was not sent");
    }
  }

  async function createTicket(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      await apiJson("/api/v1/support/tickets", {
        method: "POST",
        body: JSON.stringify({
          subject: form.get("subject"),
          body: form.get("body"),
        }),
      });
      event.currentTarget.reset();
      setMessage("Support ticket submitted.");
      load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Ticket was not created");
    }
  }

  async function replyTicket(id: string) {
    const reply = (replyDrafts[id] || "").trim();
    if (!reply) return;
    try {
      await apiJson(`/api/v1/support/tickets/${id}/reply`, {
        method: "POST",
        body: JSON.stringify({ reply }),
      });
      setReplyDrafts((prev) => ({ ...prev, [id]: "" }));
      setMessage("Reply sent.");
      load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Reply failed");
    }
  }

  return (
    <div className="grid xl:grid-cols-2 gap-6">
      <section>
        <PageTitle
          title="WhatsApp updates"
          detail="Save your number to get account updates on WhatsApp. Pick only the categories you want."
        />
        <form className="flex flex-col gap-3 max-w-xl" autoComplete="off" onSubmit={savePrefs}>
          <input
            value={phone}
            onChange={(event) => setPhone(event.target.value)}
            placeholder="WhatsApp number, e.g. +256767532251"
            autoComplete="tel"
          />
          <label className="flex items-center gap-2 text-sm">
            <input className="w-auto" type="checkbox" checked={enabled} onChange={(event) => setEnabled(event.target.checked)} />
            Send WhatsApp updates to this number
          </label>
          <div className="grid sm:grid-cols-2 gap-2 text-sm">
            {Object.keys(CATEGORY_LABELS).map((key) => (
              <label key={key} className="flex items-center gap-2">
                <input
                  className="w-auto"
                  type="checkbox"
                  checked={Boolean(categories[key])}
                  onChange={(event) => setCategories((prev) => ({ ...prev, [key]: event.target.checked }))}
                />
                {CATEGORY_LABELS[key]}
              </label>
            ))}
          </div>
          <div className="flex gap-2">
            <button className="primary" type="submit">Save number</button>
            <button className="ghost" type="button" onClick={sendTest}>Send test</button>
          </div>
          {prefs?.enabled ? <p className="text-sm text-muted">Updates are on for {prefs.phone}.</p> : null}
        </form>
      </section>

      <section>
        <PageTitle title="Support" detail="Open a ticket for help. Admins can reply here; you can also get replies on WhatsApp if Support is enabled above." />
        <form className="flex flex-col gap-3 max-w-xl mb-6" onSubmit={createTicket}>
          <input name="subject" placeholder="Subject" required minLength={3} />
          <textarea name="body" placeholder="Describe the issue" required minLength={5} rows={4} />
          <button className="primary" type="submit">Submit ticket</button>
        </form>
        <div className="flex flex-col gap-3">
          {tickets.map((ticket) => (
            <article key={ticket.id} className="border border-line bg-panel rounded p-3">
              <div className="text-xs text-muted">
                {ticket.status}
                {ticket.user_email ? ` · ${ticket.user_email}` : ""}
                {ticket.created_at ? ` · ${new Date(ticket.created_at).toLocaleString()}` : ""}
              </div>
              <div className="font-medium">{ticket.subject}</div>
              <p className="text-sm text-muted whitespace-pre-wrap">{ticket.body}</p>
              {ticket.admin_reply ? <p className="text-sm mt-2 whitespace-pre-wrap">Reply: {ticket.admin_reply}</p> : null}
              {admin && ticket.status !== "closed" ? (
                <div className="flex flex-col gap-2 mt-3">
                  <textarea
                    value={replyDrafts[ticket.id] || ""}
                    onChange={(event) => setReplyDrafts((prev) => ({ ...prev, [ticket.id]: event.target.value }))}
                    placeholder="Admin reply"
                    rows={2}
                  />
                  <button className="ghost" type="button" onClick={() => replyTicket(ticket.id)}>Send reply</button>
                </div>
              ) : null}
            </article>
          ))}
        </div>
      </section>
      {message ? <p className="text-sm xl:col-span-2">{message}</p> : null}
    </div>
  );
}
