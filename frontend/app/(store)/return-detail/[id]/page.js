"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { apiRequest, apiUpload } from "../../../../lib/api";
import StoreShell, {
  StoreEmpty,
  StoreError,
  StoreLoading,
  StoreStatusBadge,
  formatDate,
  formatMoney,
  formatStoreError,
  getStoreList,
  storeBtnSecondary,
  storeInput,
  useStoreToast,
} from "../../../../components/shared/StoreShell";

export default function ReturnDetailPage() {
  const params = useParams();
  const router = useRouter();
  const returnId = params?.id ? String(params.id) : "";
  const { toast, showToast, clearToast } = useStoreToast();

  const [detail, setDetail] = useState(null);
  const [history, setHistory] = useState([]);
  const [tracking, setTracking] = useState([]);
  const [refunds, setRefunds] = useState([]);
  const [evidenceFile, setEvidenceFile] = useState(null);
  const [category, setCategory] = useState("PRODUCT");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadData = useCallback(async () => {
    if (!returnId) return;
    setLoading(true);
    setError("");
    try {
      const base = `orders/marketplace/returns/${encodeURIComponent(returnId)}`;
      const [detailRes, histRes, trackRes, refundRes] = await Promise.allSettled([
        apiRequest(`${base}/`, { method: "GET", authenticated: true }),
        apiRequest(`${base}/history/`, { method: "GET", authenticated: true }),
        apiRequest(`${base}/tracking/`, { method: "GET", authenticated: true }),
        apiRequest(`${base}/refunds/`, { method: "GET", authenticated: true }),
      ]);

      if (detailRes.status === "fulfilled") {
        setDetail(detailRes.value);
      } else if (detailRes.reason?.status === 401) {
        router.replace(`/login?redirect=/return-detail/${encodeURIComponent(returnId)}`);
        return;
      } else {
        setError(formatStoreError(detailRes.reason, "Unable to load return details."));
      }

      if (histRes.status === "fulfilled") setHistory(getStoreList(histRes.value));
      if (trackRes.status === "fulfilled") setTracking(getStoreList(trackRes.value));
      if (refundRes.status === "fulfilled") setRefunds(getStoreList(refundRes.value));
    } finally {
      setLoading(false);
    }
  }, [returnId, router]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleCancel = async () => {
    setBusy(true);
    try {
      await apiRequest(`orders/marketplace/returns/${encodeURIComponent(returnId)}/cancel/`, {
        method: "POST",
        authenticated: true,
        body: {},
      });
      showToast("Return request cancelled.");
      await loadData();
    } catch (err) {
      showToast(formatStoreError(err, "Unable to cancel return."), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleUploadEvidence = async (e) => {
    e.preventDefault();
    const firstItemId = detail?.items?.[0]?.id;
    if (!evidenceFile || !firstItemId) {
      showToast("Select a file first.", "error");
      return;
    }
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("item_id", firstItemId);
      fd.append("category", category);
      fd.append("file", evidenceFile);
      await apiUpload(
        `orders/marketplace/returns/${encodeURIComponent(returnId)}/evidence/`,
        fd,
        "POST"
      );
      setEvidenceFile(null);
      showToast("Evidence uploaded successfully.");
      await loadData();
    } catch (err) {
      showToast(formatStoreError(err, "Unable to upload evidence."), "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <StoreShell
      title={detail ? `Return ${detail.reference || returnId}` : "Return Details"}
      subtitle="View status, pickup tracking, refunds, and evidence."
      onRefresh={loadData}
      refreshing={loading}
      toast={toast}
      onCloseToast={clearToast}
      actions={
        <Link href="/return-history" className={storeBtnSecondary}>
          ← Back
        </Link>
      }
    >
      <StoreError message={error} onRetry={loadData} />

      {loading ? (
        <StoreLoading label="Loading return details..." />
      ) : !detail ? (
        <StoreEmpty title="Return not found" />
      ) : (
        <div className="space-y-5">
          <section className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm dark:border-gray-800 dark:bg-gray-900">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <StoreStatusBadge value={detail.status} />
              {detail.status === "REQUESTED" && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleCancel}
                  className="text-xs font-bold text-red-600 hover:underline disabled:opacity-50"
                >
                  Cancel Return Request
                </button>
              )}
            </div>
            {detail.explanation && (
              <p className="mt-4 text-sm text-gray-600 dark:text-gray-300">{detail.explanation}</p>
            )}
            {detail.rejection_reason && (
              <p className="mt-2 text-xs text-red-600">Rejection reason: {detail.rejection_reason}</p>
            )}
          </section>

          <section className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm dark:border-gray-800 dark:bg-gray-900">
            <h2 className="mb-3 font-bold">Upload Evidence</h2>
            <form onSubmit={handleUploadEvidence} className="grid gap-3 sm:grid-cols-[1fr_1fr_auto]">
              <select value={category} onChange={(e) => setCategory(e.target.value)} className={storeInput}>
                <option value="PRODUCT">Product</option>
                <option value="DAMAGE">Damage</option>
                <option value="INCORRECT_PRODUCT">Incorrect Product</option>
                <option value="MISSING_COMPONENT">Missing Component</option>
              </select>
              <input
                type="file"
                accept="image/*,.pdf"
                onChange={(e) => setEvidenceFile(e.target.files?.[0] || null)}
                className={storeInput}
              />
              <button type="submit" disabled={busy || !evidenceFile} className={storeBtnSecondary}>
                Upload
              </button>
            </form>
          </section>

          <div className="grid gap-5 md:grid-cols-2">
            <section className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm dark:border-gray-800 dark:bg-gray-900">
              <h2 className="mb-3 font-bold">Pickup Tracking</h2>
              {tracking.length === 0 ? (
                <p className="text-xs text-gray-500">No pickup scheduled yet.</p>
              ) : (
                tracking.map((t) => (
                  <div key={t.id} className="rounded-lg bg-gray-50 p-3 text-sm dark:bg-gray-800">
                    <div className="flex justify-between">
                      <span className="font-semibold">{t.carrier_code || "Carrier"}</span>
                      <StoreStatusBadge value={t.status} />
                    </div>
                    <p className="mt-1 text-xs text-gray-500">AWB: {t.tracking_number || "—"}</p>
                  </div>
                ))
              )}
            </section>

            <section className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm dark:border-gray-800 dark:bg-gray-900">
              <h2 className="mb-3 font-bold">Refunds & History</h2>
              {refunds.length > 0 && (
                <div className="mb-4 space-y-2 text-sm">
                  {refunds.map((r) => (
                    <div key={r.id} className="flex justify-between">
                      <span>{formatMoney(r.amount, r.currency)}</span>
                      <StoreStatusBadge value={r.status} />
                    </div>
                  ))}
                </div>
              )}
              {history.length === 0 ? (
                <p className="text-xs text-gray-500">No history events yet.</p>
              ) : (
                <div className="divide-y divide-gray-100 text-xs dark:divide-gray-800">
                  {history.map((h, i) => (
                    <div key={i} className="flex items-center justify-between py-2">
                      <StoreStatusBadge value={h.new_status} />
                      <span className="text-gray-400">{formatDate(h.created_at)}</span>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        </div>
      )}
    </StoreShell>
  );
}
