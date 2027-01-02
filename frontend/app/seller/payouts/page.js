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
  formatMoney,
  useToast,
} from "../../../components/seller/SellerUI";

export default function SellerPayoutsPage() {
  const { toast, showToast, clearToast } = useToast();

  const [payouts, setPayouts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadPayouts = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest("vendor/finance/payouts/?page=1&page_size=50", {
        method: "GET",
        authenticated: true,
      });
      setPayouts(extractList(res));
    } catch (err) {
      const msg = formatError(err, "Unable to load payouts.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setLoading(false);
    }
  }, [showToast]);

  useEffect(() => {
    loadPayouts();
  }, [loadPayouts]);

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHeader
        title="Payouts (Read-Only)"
        subtitle="Track recorded seller payout instructions and bank UTR evidence."
        onRefresh={loadPayouts}
        refreshing={loading}
      />

      <ErrorAlert message={error} onRetry={loadPayouts} />

      <Card title="Payout Records" subtitle={`${payouts.length} record(s)`}>
        {loading ? (
          <LoadingState label="Loading payouts..." />
        ) : payouts.length === 0 ? (
          <EmptyState
            title="No payouts recorded yet"
            description="Completed settlement payouts and UTR evidence will appear here once payout execution is enabled."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[740px] text-left text-sm">
              <thead className="border-b border-gray-100 bg-gray-50 text-xs uppercase text-gray-500">
                <tr>
                  <th className="px-4 py-3">Payout ID</th>
                  <th className="px-4 py-3">Entity</th>
                  <th className="px-4 py-3">Amount</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">UTR Recorded</th>
                  <th className="px-4 py-3">Recorded At</th>
                  <th className="px-4 py-3 text-right">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {payouts.map((p) => (
                  <tr key={p.id} className="hover:bg-gray-50/70">
                    <td className="px-4 py-3 font-mono text-xs text-gray-700">{p.id}</td>
                    <td className="px-4 py-3 text-gray-600">{p.entity_code || "—"}</td>
                    <td className="px-4 py-3 font-semibold text-gray-900">
                      {formatMoney(p.amount, p.currency)}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge value={p.status} />
                    </td>
                    <td className="px-4 py-3 text-gray-600">
                      {p.utr_evidence_recorded ? "Yes" : "No"}
                    </td>
                    <td className="px-4 py-3 text-gray-600">{formatDate(p.recorded_at)}</td>
                    <td className="px-4 py-3 text-right">
                      <Link
                        href={`/seller/payout-detail/${encodeURIComponent(p.id)}`}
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
