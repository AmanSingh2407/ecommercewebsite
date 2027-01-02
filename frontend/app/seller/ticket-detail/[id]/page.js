"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Send, Paperclip } from "lucide-react";
import { apiRequest, apiUpload } from "../../../../lib/api";
import {
  Card,
  EmptyState,
  ErrorAlert,
  Field,
  LoadingState,
  PageHeader,
  StatusBadge,
  ToastBanner,
  btnPrimary,
  btnSecondary,
  extractList,
  formatDate,
  formatError,
  inputClass,
  useToast,
} from "../../../../components/seller/SellerUI";

export default function SellerTicketDetailPage() {
  const params = useParams();
  const ticketId = params?.id ? String(params.id) : "";
  const { toast, showToast, clearToast } = useToast();

  const [ticket, setTicket] = useState(null);
  const [messages, setMessages] = useState([]);
  const [attachments, setAttachments] = useState([]);
  const [reply, setReply] = useState("");
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadData = useCallback(async () => {
    if (!ticketId) return;
    setLoading(true);
    setError("");
    try {
      const base = `vendor/support/tickets/${encodeURIComponent(ticketId)}`;
      const [ticketRes, msgRes, attRes] = await Promise.allSettled([
        apiRequest(`${base}/`, { method: "GET", authenticated: true }),
        apiRequest(`${base}/messages/`, { method: "GET", authenticated: true }),
        apiRequest(`${base}/attachments/`, { method: "GET", authenticated: true }),
      ]);

      if (ticketRes.status === "fulfilled") {
        setTicket(ticketRes.value);
      } else {
        setError(formatError(ticketRes.reason, "Unable to load ticket."));
      }
      if (msgRes.status === "fulfilled") setMessages(extractList(msgRes.value));
      if (attRes.status === "fulfilled") setAttachments(extractList(attRes.value));
    } finally {
      setLoading(false);
    }
  }, [ticketId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleReply = async (e) => {
    e.preventDefault();
    setError("");
    if (!reply.trim()) {
      setError("Please enter a reply message.");
      return;
    }
    setBusy(true);
    try {
      await apiRequest(
        `vendor/support/tickets/${encodeURIComponent(ticketId)}/messages/`,
        {
          method: "POST",
          authenticated: true,
          body: { body: reply.trim() },
        }
      );
      setReply("");
      await loadData();
      showToast("Reply sent successfully.");
    } catch (err) {
      const msg = formatError(err, "Unable to send reply.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  const handleUpload = async (e) => {
    e.preventDefault();
    if (!file) {
      setError("Please choose a file to attach.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const fd = new FormData();
      fd.append("file", file);
      await apiUpload(
        `vendor/support/tickets/${encodeURIComponent(ticketId)}/attachments/`,
        fd,
        "POST"
      );
      setFile(null);
      await loadData();
      showToast("Attachment uploaded.");
    } catch (err) {
      const msg = formatError(err, "Unable to upload attachment.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <PageHeader
        title={ticket?.subject || "Support Ticket"}
        subtitle={ticket ? `${ticket.category} · Updated ${formatDate(ticket.updated_at)}` : ticketId}
        onRefresh={loadData}
        refreshing={loading}
        actions={
          <Link href="/seller/tickets" className={btnSecondary}>
            ← Back to Tickets
          </Link>
        }
      />

      <ErrorAlert message={error} onRetry={loadData} />

      {loading ? (
        <LoadingState label="Loading ticket thread..." />
      ) : !ticket ? (
        <Card>
          <EmptyState title="Ticket not found" />
        </Card>
      ) : (
        <>
          <Card title="Conversation" actions={<StatusBadge value={ticket.status} />}>
            {messages.length === 0 ? (
              <EmptyState title="No messages yet" />
            ) : (
              <div className="space-y-3">
                {messages.map((m) => (
                  <div
                    key={m.id}
                    className={`rounded-xl border p-4 text-sm ${
                      m.admin_reply
                        ? "border-blue-100 bg-blue-50/70"
                        : "border-gray-100 bg-gray-50"
                    }`}
                  >
                    <div className="mb-1 flex items-center justify-between text-xs text-gray-500">
                      <span className="font-semibold">
                        {m.admin_reply ? "Styla Support" : "You (Seller)"}
                      </span>
                      <span>{formatDate(m.created_at)}</span>
                    </div>
                    <p className="whitespace-pre-wrap text-gray-800">{m.body}</p>
                  </div>
                ))}
              </div>
            )}

            <form onSubmit={handleReply} className="mt-5 space-y-3 border-t border-gray-100 pt-5">
              <Field label="Add a Reply" required>
                <textarea
                  required
                  rows={3}
                  maxLength={6000}
                  value={reply}
                  onChange={(e) => setReply(e.target.value)}
                  placeholder="Write your reply..."
                  className={inputClass}
                />
              </Field>
              <button type="submit" disabled={busy} className={btnPrimary}>
                <Send size={15} />
                {busy ? "Sending..." : "Send Reply"}
              </button>
            </form>
          </Card>

          <Card title="Attachments" subtitle={`${attachments.length} file(s)`}>
            {attachments.length > 0 && (
              <ul className="mb-4 divide-y divide-gray-100 text-sm">
                {attachments.map((a) => (
                  <li key={a.id} className="flex items-center justify-between py-2">
                    <span className="text-gray-700">{a.media_type}</span>
                    <span className="text-xs text-gray-400">
                      {Math.round(Number(a.byte_size || 0) / 1024)} KB · {formatDate(a.created_at)}
                    </span>
                  </li>
                ))}
              </ul>
            )}

            <form onSubmit={handleUpload} className="flex flex-wrap items-end gap-3">
              <div className="min-w-[240px] flex-1">
                <Field label="Upload Attachment">
                  <input
                    type="file"
                    onChange={(e) => setFile(e.target.files?.[0] || null)}
                    className={inputClass}
                  />
                </Field>
              </div>
              <button type="submit" disabled={busy || !file} className={btnSecondary}>
                <Paperclip size={15} />
                Attach File
              </button>
            </form>
          </Card>
        </>
      )}

      <ToastBanner toast={toast} onClose={clearToast} />
    </div>
  );
}
