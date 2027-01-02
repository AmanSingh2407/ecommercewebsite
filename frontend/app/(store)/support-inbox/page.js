"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { MessageSquarePlus } from "lucide-react";
import { apiRequest } from "../../../lib/api";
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

export default function SupportInboxPage() {
  const router = useRouter();
  const { toast, clearToast } = useStoreToast();

  const [tickets, setTickets] = useState([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadTickets = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ page: "1", page_size: "50" });
      if (statusFilter) qs.set("status", statusFilter);
      if (categoryFilter) qs.set("category", categoryFilter);
      const res = await apiRequest(`support/tickets/?${qs.toString()}`, {
        method: "GET",
        authenticated: true,
      });
      setTickets(getStoreList(res));
    } catch (err) {
      if (err?.status === 401) {
        router.replace("/login?redirect=/support-inbox");
        return;
      }
      setError(formatStoreError(err, "Unable to load support tickets."));
    } finally {
      setLoading(false);
    }
  }, [statusFilter, categoryFilter, router]);

  useEffect(() => {
    loadTickets();
  }, [loadTickets]);

  return (
    <StoreShell
      title="Support Tickets"
      subtitle="View your open and resolved conversations with Styla Support."
      onRefresh={loadTickets}
      refreshing={loading}
      toast={toast}
      onCloseToast={clearToast}
      actions={
        <>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className={`${storeInput} w-auto py-2 text-xs`}
          >
            <option value="">All Statuses</option>
            <option value="OPEN">Open</option>
            <option value="IN_PROGRESS">In Progress</option>
            <option value="RESOLVED">Resolved</option>
            <option value="CLOSED">Closed</option>
          </select>
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className={`${storeInput} w-auto py-2 text-xs`}
          >
            <option value="">All Categories</option>
            <option value="ORDER">Order</option>
            <option value="PAYMENT">Payment</option>
            <option value="RETURN">Return</option>
            <option value="OTHER">Other</option>
          </select>
          <Link href="/create-support-ticket" className={storeBtnPrimary}>
            <MessageSquarePlus size={16} /> New Ticket
          </Link>
        </>
      }
    >
      <StoreError message={error} onRetry={loadTickets} />

      {loading ? (
        <StoreLoading label="Loading tickets..." />
      ) : tickets.length === 0 ? (
        <StoreEmpty
          title="No support tickets yet"
          description="Need help with an order or refund? Create a support ticket."
          action={
            <Link href="/create-support-ticket" className={storeBtnPrimary}>
              Create Support Ticket
            </Link>
          }
        />
      ) : (
        <div className="space-y-4">
          {tickets.map((t) => (
            <article
              key={t.id}
              className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-gray-100 bg-white p-5 shadow-sm dark:border-gray-800 dark:bg-gray-900"
            >
              <div>
                <p className="text-sm font-bold">{t.subject}</p>
                <p className="mt-1 text-xs text-gray-500">
                  {t.category} · Updated {formatDate(t.updated_at)}
                </p>
              </div>
              <div className="flex items-center gap-3">
                <StoreStatusBadge value={t.status} />
                <Link
                  href={`/support-chat?ticketId=${encodeURIComponent(t.id)}`}
                  className={storeBtnSecondary}
                >
                  Open Chat
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}
    </StoreShell>
  );
}
