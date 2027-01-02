"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Paperclip, Send } from "lucide-react";
import { apiRequest, apiUpload } from "../../../lib/api";
import StoreShell, {
  StoreEmpty,
  StoreError,
  StoreLoading,
  StoreStatusBadge,
  formatDate,
  formatStoreError,
  getStoreList,
  storeBtnPrimary,
  storeBtnSecondary,
  storeInput,
  useStoreToast,
} from "../../../components/shared/StoreShell";

function SupportChatContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialTicketId = searchParams.get("ticketId") || "";
  const { toast, showToast, clearToast } = useStoreToast();

  const [tickets, setTickets] = useState([]);
  const [ticketId, setTicketId] = useState(initialTicketId);
  const [messages, setMessages] = useState([]);
  const [attachments, setAttachments] = useState([]);
  const [reply, setReply] = useState("");
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadTickets = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest("support/tickets/?page=1&page_size=50", {
        method: "GET",
        authenticated: true,
      });
      const list = getStoreList(res);
      setTickets(list);
      if (!ticketId && list[0]?.id) {
        setTicketId(list[0].id);
      }
    } catch (err) {
      if (err?.status === 401) {
        router.replace("/login?redirect=/support-chat");
        return;
      }
      setError(formatStoreError(err, "Unable to load tickets."));
    } finally {
      setLoading(false);
    }
  }, [ticketId, router]);

  useEffect(() => {
    loadTickets();
  }, [loadTickets]);

  const loadThread = useCallback(async () => {
    if (!ticketId) return;
    try {
      const base = `support/tickets/${encodeURIComponent(ticketId)}`;
      const [msgRes, attRes] = await Promise.allSettled([
        apiRequest(`${base}/messages/`, { method: "GET", authenticated: true }),
        apiRequest(`${base}/attachments/`, { method: "GET", authenticated: true }),
      ]);
      if (msgRes.status === "fulfilled") setMessages(getStoreList(msgRes.value));
      if (attRes.status === "fulfilled") setAttachments(getStoreList(attRes.value));
    } catch (err) {
      setError(formatStoreError(err, "Unable to load messages."));
    }
  }, [ticketId]);

  useEffect(() => {
    loadThread();
  }, [loadThread]);

  const handleSend = async (e) => {
    e.preventDefault();
    if (!ticketId || !reply.trim()) return;
    setBusy(true);
    try {
      await apiRequest(`support/tickets/${encodeURIComponent(ticketId)}/messages/`, {
        method: "POST",
        authenticated: true,
        body: { body: reply.trim() },
      });
      setReply("");
      await loadThread();
      showToast("Message sent.");
    } catch (err) {
      showToast(formatStoreError(err, "Unable to send message."), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleUpload = async (e) => {
    e.preventDefault();
    if (!ticketId || !file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      await apiUpload(
        `support/tickets/${encodeURIComponent(ticketId)}/attachments/`,
        fd,
        "POST"
      );
      setFile(null);
      await loadThread();
      showToast("Attachment uploaded.");
    } catch (err) {
      showToast(formatStoreError(err, "Unable to upload attachment."), "error");
    } finally {
      setBusy(false);
    }
  };

  const activeTicket = tickets.find((t) => t.id === ticketId);

  return (
    <StoreShell
      title="Support Chat"
      subtitle="Exchange messages and attachments with Styla Support."
      onRefresh={() => {
        loadTickets();
        loadThread();
      }}
      refreshing={loading}
      toast={toast}
      onCloseToast={clearToast}
      actions={
        <Link href="/support-inbox" className={storeBtnSecondary}>
          All Tickets
        </Link>
      }
    >
      <StoreError message={error} onRetry={loadTickets} />

      {loading ? (
        <StoreLoading label="Loading support chat..." />
      ) : tickets.length === 0 ? (
        <StoreEmpty
          title="No support conversations yet"
          action={
            <Link href="/create-support-ticket" className={storeBtnPrimary}>
              Create Support Ticket
            </Link>
          }
        />
      ) : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-gray-100 bg-white p-4 shadow-sm dark:border-gray-800 dark:bg-gray-900">
            <select
              value={ticketId}
              onChange={(e) => setTicketId(e.target.value)}
              className={`${storeInput} max-w-md`}
            >
              {tickets.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.subject} ({t.status})
                </option>
              ))}
            </select>
            {activeTicket && <StoreStatusBadge value={activeTicket.status} />}
          </div>

          <section className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm dark:border-gray-800 dark:bg-gray-900">
            {messages.length === 0 ? (
              <p className="py-8 text-center text-sm text-gray-500">No messages in this thread yet.</p>
            ) : (
              <div className="space-y-3">
                {messages.map((m) => (
                  <div
                    key={m.id}
                    className={`rounded-xl border p-4 text-sm ${
                      m.admin_reply
                        ? "border-blue-100 bg-blue-50/70 dark:border-blue-900 dark:bg-blue-950/30"
                        : "border-gray-100 bg-gray-50 dark:border-gray-800 dark:bg-gray-800"
                    }`}
                  >
                    <div className="mb-1 flex justify-between text-xs text-gray-500">
                      <span className="font-semibold">{m.admin_reply ? "Styla Support" : "You"}</span>
                      <span>{formatDate(m.created_at)}</span>
                    </div>
                    <p className="whitespace-pre-wrap">{m.body}</p>
                  </div>
                ))}
              </div>
            )}

            <form onSubmit={handleSend} className="mt-5 space-y-3 border-t border-gray-100 pt-5 dark:border-gray-800">
              <textarea
                required
                rows={3}
                value={reply}
                onChange={(e) => setReply(e.target.value)}
                placeholder="Type your reply..."
                className={storeInput}
              />
              <button type="submit" disabled={busy} className={storeBtnPrimary}>
                <Send size={15} /> Send Reply
              </button>
            </form>
          </section>

          <section className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm dark:border-gray-800 dark:bg-gray-900">
            <h2 className="mb-3 text-sm font-bold">Attachments ({attachments.length})</h2>
            {attachments.length > 0 && (
              <ul className="mb-4 divide-y divide-gray-100 text-xs dark:divide-gray-800">
                {attachments.map((a) => (
                  <li key={a.id} className="flex justify-between py-2">
                    <span>{a.media_type}</span>
                    <span className="text-gray-400">
                      {Math.round(Number(a.byte_size || 0) / 1024)} KB · {formatDate(a.created_at)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <form onSubmit={handleUpload} className="flex flex-wrap items-center gap-3">
              <input
                type="file"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
                className={`${storeInput} max-w-sm`}
              />
              <button type="submit" disabled={busy || !file} className={storeBtnSecondary}>
                <Paperclip size={15} /> Attach
              </button>
            </form>
          </section>
        </div>
      )}
    </StoreShell>
  );
}

export default function SupportChatPage() {
  return (
    <Suspense fallback={<div className="p-10 text-center text-sm text-gray-500">Loading chat...</div>}>
      <SupportChatContent />
    </Suspense>
  );
}
