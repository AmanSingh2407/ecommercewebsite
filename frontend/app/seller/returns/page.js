"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { apiRequest } from "../../../lib/api";
import {
  Card,
  EmptyState,
  ErrorAlert,
  LoadingState,
  PageHeader,
  StatusBadge,
  ToastBanner,
  btnSecondary,
  extractList,
  formatDate,
  formatError,
  inputClass,
  useToast,
} from "../../../components/seller/SellerUI";

export default function SellerReturnsPage() {
  const { toast, showToast, clearToast } = useToast();

  const [returnsList, setReturnsList] = useState([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadReturns = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ page: "1", page_size: "50" });
      if (statusFilter) qs.set("status", statusFilter);
      const res = await apiRequest(`vendor/returns/?${qs.toString()}`, {
        method: "GET",
        authenticated: true,
      });
      setReturnsList(extractList(res));
    } catch (err) {
      const msg = formatError(err, "Unable to load seller returns.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, showToast]);

  useEffect(() => {
    loadReturns();
  }, [loadReturns]);

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHeader
        title="Returns"
        subtitle="View customer return requests associated with your suborders."
        onRefresh={loadReturns}
        refreshing={loading}
        actions={
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter return status"
            className={`${inputClass} w-auto min-w-[160px]`}
          >
            <option value="">All Statuses</option>
            <option value="REQUESTED">Requested</option>
            <option value="APPROVED">Approved</option>
            <option value="REJECTED">Rejected</option>
            <option value="PICKUP_SCHEDULED">Pickup Scheduled</option>
            <option value="RECEIVED">Received</option>
            <option value="INSPECTED">Inspected</option>
            <option value="COMPLETED">Completed</option>
            <option value="CANCELLED">Cancelled</option>
          </select>
        }
      />

      <ErrorAlert message={error} onRetry={loadReturns} />

      <Card title="Return Requests" subtitle={`${returnsList.length} return(s)`}>
        {loading ? (
          <LoadingState label="Loading returns..." />
        ) : returnsList.length === 0 ? (
          <EmptyState
            title="No returns found"
            description="Customer return requests for your suborders will appear here."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[700px] text-left text-sm">
              <thead className="border-b border-gray-100 bg-gray-50 text-xs uppercase text-gray-500">
                <tr>
                  <th className="px-4 py-3">Reference</th>
                  <th className="px-4 py-3">Suborder</th>
                  <th className="px-4 py-3">Reason</th>
                  <th className="px-4 py-3">Requested</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {returnsList.map((row) => (
                  <tr key={row.id} className="hover:bg-gray-50/70">
                    <td className="px-4 py-3 font-semibold text-gray-900">
                      {row.reference || row.id}
                    </td>
                    <td className="px-4 py-3 text-gray-600">{row.suborder_number || "—"}</td>
                    <td className="px-4 py-3 text-gray-600">
                      {String(row.reason_code || "—").replace(/_/g, " ")}
                    </td>
                    <td className="px-4 py-3 text-gray-600">
                      {formatDate(row.requested_at)}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge value={row.status} />
                    </td>
                    <td className="px-4 py-3 text-right">
                      <Link
                        href={`/seller/return-detail/${encodeURIComponent(row.id)}`}
                        className={`${btnSecondary} px-3 py-1.5 text-xs`}
                      >
                        View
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
