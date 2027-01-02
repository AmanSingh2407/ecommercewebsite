"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { apiRequest } from "../../../../lib/api";
import {
  Card,
  EmptyState,
  ErrorAlert,
  LoadingState,
  PageHeader,
  StatusBadge,
  btnSecondary,
  formatDate,
  formatError,
  formatMoney,
} from "../../../../components/seller/SellerUI";

export default function SellerPayoutDetailPage() {
  const params = useParams();
  const recordId = params?.id ? String(params.id) : "";

  const [payout, setPayout] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadData = useCallback(async () => {
    if (!recordId) return;
    setLoading(true);
    setError("");
    try {
      const data = await apiRequest(
        `vendor/finance/payouts/${encodeURIComponent(recordId)}/`,
        { method: "GET", authenticated: true }
      );
      setPayout(data);
    } catch (err) {
      setError(formatError(err, "Unable to load payout record."));
    } finally {
      setLoading(false);
    }
  }, [recordId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <PageHeader
        title="Payout Details (Read-Only)"
        subtitle={recordId}
        onRefresh={loadData}
        refreshing={loading}
        actions={
          <Link href="/seller/payouts" className={btnSecondary}>
            ← Back to Payouts
          </Link>
        }
      />

      <ErrorAlert message={error} onRetry={loadData} />

      {loading ? (
        <LoadingState label="Loading payout details..." />
      ) : !payout ? (
        <Card>
          <EmptyState title="Payout record not found" />
        </Card>
      ) : (
        <Card title="Payout Summary" actions={<StatusBadge value={payout.status} />}>
          <div className="grid gap-4 text-sm sm:grid-cols-2">
            <div>
              <p className="text-xs text-gray-400">Amount</p>
              <p className="mt-1 text-xl font-bold text-gray-900">
                {formatMoney(payout.amount, payout.currency)}
              </p>
            </div>
            <div>
              <p className="text-xs text-gray-400">Entity Code</p>
              <p className="mt-1 font-semibold">{payout.entity_code || "—"}</p>
            </div>
            <div>
              <p className="text-xs text-gray-400">Attempt Prepared</p>
              <p className="mt-1">{payout.attempt_prepared ? "Yes" : "No"}</p>
            </div>
            <div>
              <p className="text-xs text-gray-400">UTR Evidence Recorded</p>
              <p className="mt-1">{payout.utr_evidence_recorded ? "Yes" : "No"}</p>
            </div>
            <div>
              <p className="text-xs text-gray-400">Recorded At</p>
              <p className="mt-1">{formatDate(payout.recorded_at)}</p>
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}
