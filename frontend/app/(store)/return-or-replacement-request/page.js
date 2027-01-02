"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Upload } from "lucide-react";
import { apiRequest, apiUpload } from "../../../lib/api";
import StoreShell, {
  StoreEmpty,
  StoreError,
  StoreLoading,
  formatStoreError,
  getStoreList,
  storeBtnPrimary,
  storeBtnSecondary,
  storeInput,
  useStoreToast,
} from "../../../components/shared/StoreShell";

const EVIDENCE_CATEGORIES = ["PRODUCT", "DAMAGE", "INCORRECT_PRODUCT", "MISSING_COMPONENT"];

export default function ReturnOrReplacementRequestPage() {
  const router = useRouter();
  const { toast, showToast, clearToast } = useStoreToast();

  const [orders, setOrders] = useState([]);
  const [selectedOrderId, setSelectedOrderId] = useState("");
  const [suborders, setSuborders] = useState([]);
  const [selectedSuborderId, setSelectedSuborderId] = useState("");
  const [returnableItems, setReturnableItems] = useState([]);
  const [selectedItemId, setSelectedItemId] = useState("");
  const [quantity, setQuantity] = useState(1);
  const [reasons, setReasons] = useState([]);
  const [reasonId, setReasonId] = useState("");
  const [explanation, setExplanation] = useState("");
  const [evidenceCategory, setEvidenceCategory] = useState("PRODUCT");
  const [evidenceFile, setEvidenceFile] = useState(null);

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const loadOrders = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest("orders/marketplace/?page=1&page_size=50", {
        method: "GET",
        authenticated: true,
      });
      setOrders(getStoreList(res));
    } catch (err) {
      if (err?.status === 401) {
        router.replace("/login?redirect=/return-or-replacement-request");
        return;
      }
      setError(formatStoreError(err, "Unable to load your orders."));
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    loadOrders();
  }, [loadOrders]);

  useEffect(() => {
    setSuborders([]);
    setSelectedSuborderId("");
    setReturnableItems([]);
    setSelectedItemId("");
    setReasons([]);
    setReasonId("");
    if (!selectedOrderId) return;
    apiRequest(`orders/marketplace/${encodeURIComponent(selectedOrderId)}/suborders/`, {
      method: "GET",
      authenticated: true,
    })
      .then((res) => setSuborders(getStoreList(res)))
      .catch((err) => setError(formatStoreError(err, "Unable to load suborders.")));
  }, [selectedOrderId]);

  useEffect(() => {
    setReturnableItems([]);
    setSelectedItemId("");
    setReasons([]);
    setReasonId("");
    if (!selectedSuborderId) return;
    apiRequest(
      `orders/marketplace/returns/returnable-items/?suborder_id=${encodeURIComponent(selectedSuborderId)}`,
      { method: "GET", authenticated: true }
    )
      .then((res) => setReturnableItems(getStoreList(res)))
      .catch((err) => setError(formatStoreError(err, "Unable to load returnable items.")));
  }, [selectedSuborderId]);

  useEffect(() => {
    setReasons([]);
    setReasonId("");
    if (!selectedSuborderId || !selectedItemId) return;
    const qs = new URLSearchParams({
      suborder_id: selectedSuborderId,
      order_item_id: selectedItemId,
    });
    apiRequest(`orders/marketplace/returns/reasons/?${qs.toString()}`, {
      method: "GET",
      authenticated: true,
    })
      .then((res) => {
        const list = getStoreList(res);
        setReasons(list);
        if (list[0]?.id) setReasonId(list[0].id);
      })
      .catch((err) => setError(formatStoreError(err, "Unable to load return reasons.")));
  }, [selectedSuborderId, selectedItemId]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    if (!selectedSuborderId || !selectedItemId || !reasonId) {
      setError("Please select an order, suborder, item, and return reason.");
      return;
    }

    setSubmitting(true);
    try {
      const created = await apiRequest("orders/marketplace/returns/", {
        method: "POST",
        authenticated: true,
        body: {
          suborder_id: selectedSuborderId,
          reason_id: reasonId,
          items: [{ order_item_id: selectedItemId, quantity: Number(quantity) }],
          explanation: explanation.trim(),
        },
      });

      const returnId = created?.id;
      const returnItemId = created?.items?.[0]?.id;

      if (evidenceFile && returnId && returnItemId) {
        const fd = new FormData();
        fd.append("item_id", returnItemId);
        fd.append("category", evidenceCategory);
        fd.append("file", evidenceFile);
        await apiUpload(
          `orders/marketplace/returns/${encodeURIComponent(returnId)}/evidence/`,
          fd,
          "POST"
        );
      }

      showToast("Return request submitted successfully!");
      if (returnId) {
        router.push(`/return-detail/${encodeURIComponent(returnId)}`);
      } else {
        router.push("/return-history");
      }
    } catch (err) {
      const msg = formatStoreError(err, "Unable to submit return request.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <StoreShell
      title="Return or Replacement Request"
      subtitle="Submit a return request for an eligible delivered item and attach optional photo evidence."
      maxWidth="max-w-3xl"
      toast={toast}
      onCloseToast={clearToast}
      actions={
        <Link href="/return-history" className={storeBtnSecondary}>
          Return History
        </Link>
      }
    >
      <StoreError message={error} onRetry={loadOrders} />

      {loading ? (
        <StoreLoading label="Loading your orders..." />
      ) : orders.length === 0 ? (
        <StoreEmpty
          title="No orders available for return"
          description="Delivered orders eligible for return will appear here."
          action={
            <Link href="/products" className={storeBtnPrimary}>
              Continue Shopping
            </Link>
          }
        />
      ) : (
        <form
          onSubmit={handleSubmit}
          className="space-y-5 rounded-2xl border border-gray-100 bg-white p-6 shadow-sm dark:border-gray-800 dark:bg-gray-900"
        >
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-gray-500">Order</label>
            <select
              value={selectedOrderId}
              onChange={(e) => setSelectedOrderId(e.target.value)}
              className={storeInput}
            >
              <option value="">Select an order...</option>
              {orders.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.order_number || o.id} — {o.status}
                </option>
              ))}
            </select>
          </div>

          {suborders.length > 0 && (
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-gray-500">Shipment / Seller</label>
              <select
                value={selectedSuborderId}
                onChange={(e) => setSelectedSuborderId(e.target.value)}
                className={storeInput}
              >
                <option value="">Select a seller suborder...</option>
                {suborders.map((so) => (
                  <option key={so.id} value={so.id}>
                    {so.suborder_number} ({so.vendor_store_name || "Seller"}) — {so.status}
                  </option>
                ))}
              </select>
            </div>
          )}

          {returnableItems.length > 0 && (
            <div className="grid gap-4 sm:grid-cols-[1fr_120px]">
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-gray-500">Item</label>
                <select
                  value={selectedItemId}
                  onChange={(e) => setSelectedItemId(e.target.value)}
                  className={storeInput}
                >
                  <option value="">Select returnable item...</option>
                  {returnableItems.map((item) => (
                    <option key={item.order_item_id || item.id} value={item.order_item_id || item.id}>
                      {item.product_name || item.seller_sku || item.order_item_id}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-gray-500">Quantity</label>
                <input
                  type="number"
                  min={1}
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  className={storeInput}
                />
              </div>
            </div>
          )}

          {reasons.length > 0 && (
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-gray-500">Reason</label>
              <select
                value={reasonId}
                onChange={(e) => setReasonId(e.target.value)}
                className={storeInput}
              >
                {reasons.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.label || r.name || r.code}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div>
            <label className="mb-1.5 block text-xs font-semibold text-gray-500">
              Additional Explanation (optional)
            </label>
            <textarea
              rows={3}
              maxLength={4000}
              value={explanation}
              onChange={(e) => setExplanation(e.target.value)}
              placeholder="Tell us what went wrong with your item..."
              className={storeInput}
            />
          </div>

          <div className="rounded-xl border border-dashed border-gray-200 p-4 dark:border-gray-700">
            <p className="mb-3 flex items-center gap-2 text-xs font-semibold text-gray-600 dark:text-gray-300">
              <Upload size={15} /> Evidence Photo (optional)
            </p>
            <div className="grid gap-3 sm:grid-cols-2">
              <select
                value={evidenceCategory}
                onChange={(e) => setEvidenceCategory(e.target.value)}
                className={storeInput}
              >
                {EVIDENCE_CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c.replace(/_/g, " ")}
                  </option>
                ))}
              </select>
              <input
                type="file"
                accept="image/*,.pdf"
                onChange={(e) => setEvidenceFile(e.target.files?.[0] || null)}
                className={storeInput}
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting || !selectedSuborderId || !selectedItemId || !reasonId}
            className={storeBtnPrimary}
          >
            {submitting ? "Submitting..." : "Submit Return Request"}
          </button>
        </form>
      )}
    </StoreShell>
  );
}
