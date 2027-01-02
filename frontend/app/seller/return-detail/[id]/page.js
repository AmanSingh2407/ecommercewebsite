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
  extractList,
  formatDate,
  formatError,
} from "../../../../components/seller/SellerUI";

export default function SellerReturnDetailPage() {
  const params = useParams();
  const returnId = params?.id ? String(params.id) : "";

  const [detail, setDetail] = useState(null);
  const [items, setItems] = useState([]);
  const [history, setHistory] = useState([]);
  const [tracking, setTracking] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadData = useCallback(async () => {
    if (!returnId) return;
    setLoading(true);
    setError("");
    try {
      const base = `vendor/returns/${encodeURIComponent(returnId)}`;
      const [detailRes, itemsRes, historyRes, trackingRes] = await Promise.allSettled([
        apiRequest(`${base}/`, { method: "GET", authenticated: true }),
        apiRequest(`${base}/items/`, { method: "GET", authenticated: true }),
        apiRequest(`${base}/history/`, { method: "GET", authenticated: true }),
        apiRequest(`${base}/tracking/`, { method: "GET", authenticated: true }),
      ]);

      if (detailRes.status === "fulfilled") {
        setDetail(detailRes.value);
      } else {
        setError(formatError(detailRes.reason, "Unable to load return details."));
      }
      if (itemsRes.status === "fulfilled") setItems(extractList(itemsRes.value));
      if (historyRes.status === "fulfilled") setHistory(extractList(historyRes.value));
      if (trackingRes.status === "fulfilled") setTracking(extractList(trackingRes.value));
    } finally {
      setLoading(false);
    }
  }, [returnId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <PageHeader
        title="Return Details"
        subtitle={detail ? `Reference: ${detail.reference}` : `Return ID: ${returnId}`}
        onRefresh={loadData}
        refreshing={loading}
        actions={
          <Link href="/seller/returns" className={btnSecondary}>
            ← Back to Returns
          </Link>
        }
      />

      <ErrorAlert message={error} onRetry={loadData} />

      {loading ? (
        <LoadingState label="Loading return details..." />
      ) : !detail ? (
        <Card>
          <EmptyState title="Return not found" />
        </Card>
      ) : (
        <>
          <Card title="Summary" actions={<StatusBadge value={detail.status} />}>
            <div className="grid gap-4 text-sm sm:grid-cols-3">
              <div>
                <p className="text-xs text-gray-400">Reference</p>
                <p className="mt-1 font-semibold">{detail.reference || "—"}</p>
              </div>
              <div>
                <p className="text-xs text-gray-400">Suborder</p>
                <p className="mt-1 font-semibold">{detail.suborder_number || "—"}</p>
              </div>
              <div>
                <p className="text-xs text-gray-400">Reason</p>
                <p className="mt-1">{String(detail.reason_code || "—").replace(/_/g, " ")}</p>
              </div>
              <div>
                <p className="text-xs text-gray-400">Requested At</p>
                <p className="mt-1">{formatDate(detail.requested_at)}</p>
              </div>
            </div>
          </Card>

          <Card title="Return Items">
            {items.length === 0 ? (
              <EmptyState title="No items listed" />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-gray-100 bg-gray-50 text-xs uppercase text-gray-500">
                    <tr>
                      <th className="px-4 py-3">Product</th>
                      <th className="px-4 py-3">Seller SKU</th>
                      <th className="px-4 py-3">Reason</th>
                      <th className="px-4 py-3">Requested Qty</th>
                      <th className="px-4 py-3">Approved Qty</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {items.map((item) => (
                      <tr key={item.id}>
                        <td className="px-4 py-3 font-medium">{item.product_name || "—"}</td>
                        <td className="px-4 py-3 text-gray-600">{item.seller_sku || "—"}</td>
                        <td className="px-4 py-3 text-gray-600">
                          {String(item.reason_code || "—").replace(/_/g, " ")}
                        </td>
                        <td className="px-4 py-3">{item.requested_quantity}</td>
                        <td className="px-4 py-3">{item.approved_quantity ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <div className="grid gap-6 md:grid-cols-2">
            <Card title="Pickup Tracking">
              {tracking.length === 0 ? (
                <EmptyState title="No pickup tracking yet" />
              ) : (
                <div className="space-y-3 text-sm">
                  {tracking.map((t) => (
                    <div key={t.id} className="rounded-lg border border-gray-100 p-3">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold">{t.carrier_code || "Carrier"}</span>
                        <StatusBadge value={t.status} />
                      </div>
                      <p className="mt-1 text-xs text-gray-500">
                        AWB: {t.tracking_number || "—"}
                      </p>
                      <p className="mt-1 text-xs text-gray-400">
                        Scheduled: {formatDate(t.scheduled_at)}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card title="Status History">
              {history.length === 0 ? (
                <EmptyState title="No status history yet" />
              ) : (
                <div className="divide-y divide-gray-100 text-sm">
                  {history.map((h, idx) => (
                    <div key={h.id || idx} className="flex items-center justify-between gap-2 py-2.5">
                      <div className="flex items-center gap-2">
                        <StatusBadge value={h.new_status} />
                      </div>
                      <span className="text-xs text-gray-400">{formatDate(h.created_at)}</span>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
