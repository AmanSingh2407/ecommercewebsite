"use client";

import { useCallback, useEffect, useState } from "react";
import { Send, X } from "lucide-react";
import { apiRequest } from "@/lib/api";
import AdminDataTable, {
  AdminErrorBanner,
  AdminPageHeader,
  AdminStatusBadge,
  AdminToast,
  adminBtnPrimary,
  adminBtnSecondary,
  adminInput,
  extractAdminCount,
  extractAdminList,
  formatAdminDate,
  formatAdminError,
  useAdminToast,
} from "@/components/admin/AdminDataTable";

const CATEGORIES = ["ORDER", "PAYMENT", "RETURN", "PAYOUT", "LISTING", "OTHER"];
const STATUSES = ["OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"];

export default function AdminSupportTicketsPage() {
  const { toast, showToast, clearToast } = useAdminToast();

  const [tickets, setTickets] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [selected, setSelected] = useState(null);
  const [messages, setMessages] = useState([]);
  const [reply, setReply] = useState("");
  const [targetStatus, setTargetStatus] = useState("IN_PROGRESS");
  const [busy, setBusy] = useState(false);

  const loadTickets = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ page: String(page), page_size: "20" });
      if (statusFilter) qs.set("status", statusFilter);
      if (categoryFilter) qs.set("category", categoryFilter);
      const res = await apiRequest(`admin/support/tickets/?${qs.toString()}`, {
        method: "GET",
        authenticated: true,
      });
      setTickets(extractAdminList(res));
      setTotalCount(extractAdminCount(res));
    } catch (err) {
      setError(formatAdminError(err, "Unable to load support tickets."));
    } finally {
      setLoading(false);
    }
  }, [page, statusFilter, categoryFilter]);

  useEffect(() => {
    loadTickets();
  }, [loadTickets]);

  const openTicket = async (ticket) => {
    setSelected(ticket);
    setTargetStatus(ticket.status || "IN_PROGRESS");
    setMessages([]);
    try {
      const res = await apiRequest(
        `admin/support/tickets/${encodeURIComponent(ticket.id)}/messages/`,
        { method: "GET", authenticated: true }
      );
      setMessages(extractAdminList(res));
    } catch (err) {
      showToast(formatAdminError(err, "Unable to load messages."), "error");
    }
  };

  const sendReply = async (e) => {
    e.preventDefault();
    if (!selected || !reply.trim()) return;
    setBusy(true);
    try {
      await apiRequest(
        `admin/support/tickets/${encodeURIComponent(selected.id)}/messages/`,
        { method: "POST", authenticated: true, body: { body: reply.trim() } }
      );
      setReply("");
      showToast("Reply sent.");
      await openTicket(selected);
    } catch (err) {
      showToast(formatAdminError(err, "Unable to send reply."), "error");
    } finally {
      setBusy(false);
    }
  };

  const updateStatus = async () => {
    if (!selected) return;
    setBusy(true);
    try {
      await apiRequest(
        `admin/support/tickets/${encodeURIComponent(selected.id)}/status/`,
        { method: "POST", authenticated: true, body: { target: targetStatus } }
      );
      showToast(`Ticket moved to ${targetStatus}.`);
      setSelected({ ...selected, status: targetStatus });
      await loadTickets();
    } catch (err) {
      showToast(formatAdminError(err, "Unable to update status."), "error");
    } finally {
      setBusy(false);
    }
  };

  const columns = [
    { key: "subject", label: "Subject", render: (t) => <span className="font-semibold text-gray-900">{t.subject}</span> },
    { key: "category", label: "Category" },
    {
      key: "owner",
      label: "Requester",
      render: (t) => (t.vendor_id ? `Vendor ${String(t.vendor_id).slice(0, 8)}…` : `Customer #${t.customer_id ?? "—"}`),
    },
    { key: "status", label: "Status", render: (t) => <AdminStatusBadge value={t.status} /> },
    { key: "updated_at", label: "Updated", render: (t) => formatAdminDate(t.updated_at) },
    {
      key: "actions",
      label: "Open",
      align: "right",
      render: (t) => (
        <button
          type="button"
          onClick={() => openTicket(t)}
          className={`${adminBtnSecondary} px-3 py-1.5 text-xs`}
        >
          Manage
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <AdminPageHeader
        title="Support Tickets"
        subtitle="Manage customer and seller support tickets, post replies, and update statuses."
        onRefresh={loadTickets}
        refreshing={loading}
      />

      <AdminErrorBanner message={error} onRetry={loadTickets} />

      <AdminDataTable
        columns={columns}
        rows={tickets}
        loading={loading}
        emptyTitle="No support tickets found"
        filters={
          <>
            <select
              value={statusFilter}
              onChange={(e) => {
                setPage(1);
                setStatusFilter(e.target.value);
              }}
              className={`${adminInput} w-auto py-2 text-xs`}
            >
              <option value="">All Statuses</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>{s.replace(/_/g, " ")}</option>
              ))}
            </select>
            <select
              value={categoryFilter}
              onChange={(e) => {
                setPage(1);
                setCategoryFilter(e.target.value);
              }}
              className={`${adminInput} w-auto py-2 text-xs`}
            >
              <option value="">All Categories</option>
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </>
        }
        page={page}
        pageSize={20}
        totalCount={totalCount}
        onPageChange={setPage}
      />

      {selected && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-6 shadow-xl">
            <div className="mb-4 flex items-start justify-between border-b border-gray-100 pb-4">
              <div>
                <h2 className="text-lg font-bold text-gray-900">{selected.subject}</h2>
                <div className="mt-1 flex items-center gap-2">
                  <AdminStatusBadge value={selected.status} />
                  <span className="text-xs text-gray-500">{selected.category}</span>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                aria-label="Close modal"
                className="rounded-lg p-1.5 text-gray-400 hover:bg-gray-100"
              >
                <X size={18} />
              </button>
            </div>

            <div className="mb-4 flex flex-wrap items-center gap-2 rounded-xl bg-gray-50 p-3">
              <select
                value={targetStatus}
                onChange={(e) => setTargetStatus(e.target.value)}
                className={`${adminInput} w-auto py-1.5 text-xs`}
              >
                {STATUSES.map((s) => (
                  <option key={s} value={s}>{s.replace(/_/g, " ")}</option>
                ))}
              </select>
              <button type="button" disabled={busy} onClick={updateStatus} className={adminBtnSecondary}>
                Update Status
              </button>
            </div>

            <div className="space-y-3">
              {messages.map((m) => (
                <div
                  key={m.id}
                  className={`rounded-xl border p-3 text-sm ${
                    m.admin_reply ? "border-blue-100 bg-blue-50/70" : "border-gray-100 bg-gray-50"
                  }`}
                >
                  <div className="mb-1 flex justify-between text-xs text-gray-500">
                    <span className="font-semibold">{m.admin_reply ? "Admin" : "Requester"}</span>
                    <span>{formatAdminDate(m.created_at)}</span>
                  </div>
                  <p className="whitespace-pre-wrap text-gray-800">{m.body}</p>
                </div>
              ))}
            </div>

            <form onSubmit={sendReply} className="mt-4 space-y-3 border-t border-gray-100 pt-4">
              <textarea
                required
                rows={3}
                value={reply}
                onChange={(e) => setReply(e.target.value)}
                placeholder="Write admin reply..."
                className={adminInput}
              />
              <button type="submit" disabled={busy} className={adminBtnPrimary}>
                <Send size={15} /> Send Reply
              </button>
            </form>
          </div>
        </div>
      )}

      <AdminToast toast={toast} onClose={clearToast} />
    </div>
  );
}
