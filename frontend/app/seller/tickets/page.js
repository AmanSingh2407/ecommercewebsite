"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { MessageSquarePlus } from "lucide-react";
import { apiRequest } from "../../../lib/api";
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
} from "../../../components/seller/SellerUI";

const CATEGORIES = ["ORDER", "PAYMENT", "RETURN", "PAYOUT", "LISTING", "OTHER"];
const STATUSES = ["OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"];

export default function SellerTicketsPage() {
  const { toast, showToast, clearToast } = useToast();

  const [tickets, setTickets] = useState([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [showForm, setShowForm] = useState(false);

  const [category, setCategory] = useState("ORDER");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");

  const loadTickets = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ page: "1", page_size: "50" });
      if (statusFilter) qs.set("status", statusFilter);
      if (categoryFilter) qs.set("category", categoryFilter);
      const res = await apiRequest(`vendor/support/tickets/?${qs.toString()}`, {
        method: "GET",
        authenticated: true,
      });
      setTickets(extractList(res));
    } catch (err) {
      const msg = formatError(err, "Unable to load support tickets.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, categoryFilter, showToast]);

  useEffect(() => {
    loadTickets();
  }, [loadTickets]);

  const handleCreate = async (e) => {
    e.preventDefault();
    setError("");
    if (!subject.trim() || !body.trim()) {
      setError("Subject and message body are required.");
      return;
    }

    setBusy(true);
    try {
      await apiRequest("vendor/support/tickets/", {
        method: "POST",
        authenticated: true,
        body: {
          category,
          subject: subject.trim(),
          body: body.trim(),
        },
      });
      setSubject("");
      setBody("");
      setShowForm(false);
      await loadTickets();
      showToast("Support ticket created successfully!");
    } catch (err) {
      const msg = formatError(err, "Unable to create support ticket.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHeader
        title="Support Tickets"
        subtitle="Contact platform support regarding orders, payouts, listings, or returns."
        onRefresh={loadTickets}
        refreshing={loading}
        actions={
          <button
            type="button"
            onClick={() => setShowForm((prev) => !prev)}
            className={btnPrimary}
          >
            <MessageSquarePlus size={16} />
            {showForm ? "Close Form" : "New Ticket"}
          </button>
        }
      />

      <ErrorAlert message={error} onRetry={loadTickets} />

      {showForm && (
        <Card title="Create Support Ticket">
          <form onSubmit={handleCreate} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Category" required>
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className={inputClass}
                >
                  {CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Subject" required>
                <input
                  required
                  maxLength={160}
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  placeholder="Brief summary of the issue"
                  className={inputClass}
                />
              </Field>
            </div>
            <Field label="Description" required>
              <textarea
                required
                rows={4}
                maxLength={6000}
                value={body}
                onChange={(e) => setBody(e.target.value)}
                placeholder="Describe your issue in detail..."
                className={inputClass}
              />
            </Field>
            <button type="submit" disabled={busy} className={btnPrimary}>
              {busy ? "Submitting..." : "Submit Ticket"}
            </button>
          </form>
        </Card>
      )}

      <Card
        title="Your Tickets"
        subtitle={`${tickets.length} ticket(s)`}
        actions={
          <div className="flex flex-wrap gap-2">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter by status"
              className={`${inputClass} w-auto py-1.5 text-xs`}
            >
              <option value="">All Statuses</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s.replace(/_/g, " ")}
                </option>
              ))}
            </select>
            <select
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              aria-label="Filter by category"
              className={`${inputClass} w-auto py-1.5 text-xs`}
            >
              <option value="">All Categories</option>
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        }
      >
        {loading ? (
          <LoadingState label="Loading tickets..." />
        ) : tickets.length === 0 ? (
          <EmptyState
            title="No support tickets found"
            description="Raise a ticket above if you need assistance from the Styla team."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[700px] text-left text-sm">
              <thead className="border-b border-gray-100 bg-gray-50 text-xs uppercase text-gray-500">
                <tr>
                  <th className="px-4 py-3">Subject</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Updated</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {tickets.map((t) => (
                  <tr key={t.id} className="hover:bg-gray-50/70">
                    <td className="px-4 py-3 font-semibold text-gray-900">{t.subject}</td>
                    <td className="px-4 py-3 text-gray-600">{t.category}</td>
                    <td className="px-4 py-3">
                      <StatusBadge value={t.status} />
                    </td>
                    <td className="px-4 py-3 text-gray-600">{formatDate(t.updated_at)}</td>
                    <td className="px-4 py-3 text-right">
                      <Link
                        href={`/seller/ticket-detail/${encodeURIComponent(t.id)}`}
                        className={`${btnSecondary} px-3 py-1.5 text-xs`}
                      >
                        Open
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <ToastBanner toast={toast} onClose={clearToast} />
    </div>
  );
}
