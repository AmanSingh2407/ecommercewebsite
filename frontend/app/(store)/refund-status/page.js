"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiRequest } from "../../../lib/api";
import StoreShell, {
  StoreEmpty,
  StoreError,
  StoreLoading,
  StoreStatusBadge,
  formatDate,
  formatMoney,
  formatStoreError,
  getStoreList,
  storeInput,
  useStoreToast,
} from "../../../components/shared/StoreShell";

export default function RefundStatusPage() {
  const router = useRouter();
  const { toast, clearToast } = useStoreToast();

  const [refunds, setRefunds] = useState([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadRefunds = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ page: "1", page_size: "50" });
      if (statusFilter) qs.set("status", statusFilter);
      const res = await apiRequest(`payments/refunds/?${qs.toString()}`, {
        method: "GET",
        authenticated: true,
      });
      setRefunds(getStoreList(res));
    } catch (err) {
      if (err?.status === 401) {
        router.replace("/login?redirect=/refund-status");
        return;
      }
      setError(formatStoreError(err, "Unable to load refund status."));
    } finally {
      setLoading(false);
    }
  }, [statusFilter, router]);

  useEffect(() => {
    loadRefunds();
  }, [loadRefunds]);

  return (
    <StoreShell
      title="Refund Status"
      subtitle="Track refunds requested or processed for your orders."
      onRefresh={loadRefunds}
      refreshing={loading}
      toast={toast}
      onCloseToast={clearToast}
      actions={
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className={`${storeInput} w-auto py-2 text-xs`}
        >
          <option value="">All Statuses</option>
          <option value="REQUESTED">Requested</option>
          <option value="APPROVED">Approved</option>
          <option value="PENDING">Pending</option>
          <option value="PROCESSED">Processed</option>
          <option value="REJECTED">Rejected</option>
          <option value="FAILED">Failed</option>
        </select>
      }
    >
      <StoreError message={error} onRetry={loadRefunds} />

      {loading ? (
        <StoreLoading label="Loading refunds..." />
      ) : refunds.length === 0 ? (
        <StoreEmpty
          title="No refunds found"
          description="Any refund initiated for your cancelled or returned orders will appear here."
        />
      ) : (
        <div className="space-y-4">
          {refunds.map((r) => (
            <article
              key={r.id}
              className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-gray-100 bg-white p-5 shadow-sm dark:border-gray-800 dark:bg-gray-900"
            >
              <div>
                <p className="text-base font-bold">{formatMoney(r.amount, r.currency)}</p>
                <p className="mt-1 text-xs text-gray-500">{r.reason || "Order refund"}</p>
                <p className="mt-1 text-xs text-gray-400">
                  Requested: {formatDate(r.created_at)}
                  {r.processed_at ? ` · Processed: ${formatDate(r.processed_at)}` : ""}
                </p>
              </div>
              <StoreStatusBadge value={r.status} />
            </article>
          ))}
        </div>
      )}
    </StoreShell>
  );
}
