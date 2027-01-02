"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { apiRequest } from "@/lib/api";
import {
  AdminErrorBanner,
  AdminPageHeader,
  AdminStatusBadge,
  AdminToast,
  adminBtnDanger,
  adminBtnPrimary,
  adminBtnSecondary,
  adminInput,
  extractAdminList,
  formatAdminDate,
  formatAdminError,
  useAdminToast,
} from "@/components/admin/AdminDataTable";

export default function AdminReturnDetailPage() {
  const params = useParams();
  const returnId = params?.id ? String(params.id) : "";
  const { toast, showToast, clearToast } = useAdminToast();

  const [detail, setDetail] = useState(null);
  const [items, setItems] = useState([]);
  const [history, setHistory] = useState([]);
  const [quantities, setQuantities] = useState({});
  const [rejectionReason, setRejectionReason] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadData = useCallback(async () => {
    if (!returnId) return;
    setLoading(true);
    setError("");
    try {
      const base = `admin/returns/${encodeURIComponent(returnId)}`;
      const [detailRes, itemsRes, historyRes] = await Promise.allSettled([
        apiRequest(`${base}/`, { method: "GET", authenticated: true }),
        apiRequest(`${base}/items/`, { method: "GET", authenticated: true }),
        apiRequest(`${base}/history/`, { method: "GET", authenticated: true }),
      ]);

      if (detailRes.status === "fulfilled") {
        setDetail(detailRes.value);
      } else {
        setError(formatAdminError(detailRes.reason, "Unable to load return details."));
      }

      if (itemsRes.status === "fulfilled") {
        const list = extractAdminList(itemsRes.value);
        setItems(list);
        const init = {};
        list.forEach((item) => {
          init[item.id] = item.approved_quantity ?? item.requested_quantity ?? 1;
        });
        setQuantities(init);
      }

      if (historyRes.status === "fulfilled") {
        setHistory(extractAdminList(historyRes.value));
      }
    } finally {
      setLoading(false);
    }
  }, [returnId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const runAction = async (action, body, successMsg) => {
    setBusy(true);
    try {
      await apiRequest(`admin/returns/${encodeURIComponent(returnId)}/${action}/`, {
        method: "POST",
        authenticated: true,
        body,
      });
      showToast(successMsg);
      await loadData();
    } catch (err) {
      showToast(formatAdminError(err, "Return action failed."), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = () => {
    const payload = {
      quantities: items.map((item) => ({
        item_id: item.id,
        approved_quantity: Number(quantities[item.id] ?? item.requested_quantity ?? 0),
      })),
    };
    runAction("approve", payload, "Return approved!");
  };

  const handleReject = () => {
    if (!rejectionReason.trim()) {
      showToast("Provide a rejection reason first.", "error");
      return;
    }
    runAction("reject", { rejection_reason: rejectionReason.trim() }, "Return rejected.");
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <AdminPageHeader
        title="Return Request Detail"
        subtitle={detail ? `Reference: ${detail.reference}` : returnId}
        onRefresh={loadData}
        refreshing={loading}
        actions={
          <Link href="/admin/return-requests" className={adminBtnSecondary}>
            ← Back to Returns
          </Link>
        }
      />

      <AdminErrorBanner message={error} onRetry={loadData} />

      {loading ? (
        <div className="rounded-2xl border border-gray-100 bg-white p-12 text-center text-sm text-gray-500">
          Loading return details...
        </div>
      ) : detail ? (
        <>
          <div className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="font-bold text-gray-900">Summary</h2>
              <AdminStatusBadge value={detail.status} />
            </div>
            <p className="text-sm text-gray-600">{detail.explanation || "No customer explanation provided."}</p>
            {detail.rejection_reason && (
              <p className="mt-2 text-xs text-red-600">Rejection reason: {detail.rejection_reason}</p>
            )}
            <div className="mt-5 flex flex-wrap gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => runAction("start-review", {}, "Return review started.")}
                className={adminBtnSecondary}
              >
                Start Review
              </button>
              <button type="button" disabled={busy} onClick={handleApprove} className={adminBtnPrimary}>
                Approve Return
              </button>
              <Link href="/admin/return-qc-workflow" className={adminBtnSecondary}>
                Go to QC Workflow
              </Link>
            </div>
          </div>

          <div className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm">
            <h2 className="mb-4 font-bold text-gray-900">Return Items</h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-gray-100 bg-gray-50 text-xs uppercase text-gray-500">
                  <tr>
                    <th className="px-4 py-3">Order Item</th>
                    <th className="px-4 py-3">Requested Qty</th>
                    <th className="px-4 py-3">Approve Qty</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {items.map((item) => (
                    <tr key={item.id}>
                      <td className="px-4 py-3 font-mono text-xs">{item.order_item_id || item.id}</td>
                      <td className="px-4 py-3">{item.requested_quantity}</td>
                      <td className="w-32 px-4 py-3">
                        <input
                          type="number"
                          min={0}
                          max={item.requested_quantity}
                          value={quantities[item.id] ?? 0}
                          onChange={(e) =>
                            setQuantities((prev) => ({
                              ...prev,
                              [item.id]: Number(e.target.value),
                            }))
                          }
                          className={adminInput}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="mt-5 flex flex-wrap items-end gap-3 border-t border-gray-100 pt-4">
              <div className="min-w-[240px] flex-1">
                <label className="mb-1 block text-xs font-semibold text-gray-600">
                  Rejection Reason
                </label>
                <input
                  type="text"
                  value={rejectionReason}
                  onChange={(e) => setRejectionReason(e.target.value)}
                  placeholder="Enter reason to reject this return..."
                  className={adminInput}
                />
              </div>
              <button type="button" disabled={busy} onClick={handleReject} className={adminBtnDanger}>
                Reject Return
              </button>
            </div>
          </div>

          <div className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm">
            <h2 className="mb-4 font-bold text-gray-900">History</h2>
            {history.length === 0 ? (
              <p className="text-xs text-gray-500">No history events yet.</p>
            ) : (
              <div className="divide-y divide-gray-100 text-sm">
                {history.map((h, i) => (
                  <div key={h.id || i} className="flex items-center justify-between py-2.5">
                    <AdminStatusBadge value={h.new_status} />
                    <span className="text-xs text-gray-400">{formatAdminDate(h.created_at)}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      ) : null}

      <AdminToast toast={toast} onClose={clearToast} />
    </div>
  );
}
