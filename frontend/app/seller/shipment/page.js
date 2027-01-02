"use client";

import { useCallback, useEffect, useState } from "react";
import { Truck, Plus } from "lucide-react";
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
  btnDanger,
  btnPrimary,
  btnSecondary,
  extractList,
  formatDate,
  formatError,
  inputClass,
  useToast,
} from "../../../components/seller/SellerUI";

export default function SellerShipmentPage() {
  const { toast, showToast, clearToast } = useToast();

  const [shipments, setShipments] = useState([]);
  const [suborders, setSuborders] = useState([]);
  const [selectedSuborderId, setSelectedSuborderId] = useState("");
  const [orderItems, setOrderItems] = useState([]);
  const [quantities, setQuantities] = useState({});

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [showCreate, setShowCreate] = useState(false);

  const [trackingTarget, setTrackingTarget] = useState("");
  const [carrierCode, setCarrierCode] = useState("");
  const [awbNumber, setAwbNumber] = useState("");

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [shipRes, ordersRes] = await Promise.allSettled([
        apiRequest("vendor/shipments/?page=1&page_size=50", {
          method: "GET",
          authenticated: true,
        }),
        apiRequest("vendor/orders/?page=1&page_size=50", {
          method: "GET",
          authenticated: true,
        }),
      ]);

      if (shipRes.status === "fulfilled") {
        setShipments(extractList(shipRes.value));
      } else {
        setError(formatError(shipRes.reason, "Unable to load shipments."));
      }

      if (ordersRes.status === "fulfilled") {
        setSuborders(extractList(ordersRes.value));
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  useEffect(() => {
    if (!selectedSuborderId) {
      setOrderItems([]);
      setQuantities({});
      return;
    }
    let active = true;
    apiRequest(`vendor/orders/${encodeURIComponent(selectedSuborderId)}/items/`, {
      method: "GET",
      authenticated: true,
    })
      .then((res) => {
        if (!active) return;
        const list = extractList(res);
        setOrderItems(list);
        const initial = {};
        list.forEach((item) => {
          initial[item.id] = item.quantity || 1;
        });
        setQuantities(initial);
      })
      .catch((err) => {
        if (active) showToast(formatError(err, "Unable to load suborder items."), "error");
      });
    return () => {
      active = false;
    };
  }, [selectedSuborderId, showToast]);

  const handleCreateShipment = async (e) => {
    e.preventDefault();
    setError("");

    if (!selectedSuborderId) {
      setError("Please select a suborder.");
      return;
    }

    const items = orderItems
      .map((item) => ({
        order_item_id: item.id,
        quantity: Number(quantities[item.id] || 0),
      }))
      .filter((i) => i.quantity > 0);

    if (!items.length) {
      setError("Specify quantity ≥ 1 for at least one item.");
      return;
    }

    setBusy(true);
    try {
      await apiRequest("vendor/shipments/", {
        method: "POST",
        authenticated: true,
        body: {
          suborder_id: selectedSuborderId,
          idempotency_key: crypto.randomUUID(),
          items,
        },
      });
      setSelectedSuborderId("");
      setOrderItems([]);
      setQuantities({});
      setShowCreate(false);
      await loadData();
      showToast("Shipment created successfully!");
    } catch (err) {
      const msg = formatError(err, "Unable to create shipment.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  const handleAssignTracking = async (e) => {
    e.preventDefault();
    if (!trackingTarget || !carrierCode.trim() || !awbNumber.trim()) {
      setError("Carrier code and AWB number are required.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await apiRequest(
        `vendor/shipments/${encodeURIComponent(trackingTarget)}/assign-tracking/`,
        {
          method: "POST",
          authenticated: true,
          body: {
            carrier_code: carrierCode.trim(),
            awb_number: awbNumber.trim(),
          },
        }
      );
      setTrackingTarget("");
      setCarrierCode("");
      setAwbNumber("");
      await loadData();
      showToast("Tracking details assigned.");
    } catch (err) {
      const msg = formatError(err, "Unable to assign tracking.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  const runShipmentAction = async (id, action, body, successMsg) => {
    setBusy(true);
    setError("");
    try {
      await apiRequest(`vendor/shipments/${encodeURIComponent(id)}/${action}/`, {
        method: "POST",
        authenticated: true,
        body,
      });
      await loadData();
      showToast(successMsg);
    } catch (err) {
      const msg = formatError(err, "Shipment action failed.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHeader
        title="Shipments"
        subtitle="Create shipments from your suborders, assign tracking, and mark ready for pickup."
        onRefresh={loadData}
        refreshing={loading}
        actions={
          <button
            type="button"
            onClick={() => setShowCreate((prev) => !prev)}
            className={btnPrimary}
          >
            <Plus size={16} />
            {showCreate ? "Close Form" : "Create Shipment"}
          </button>
        }
      />

      <ErrorAlert message={error} onRetry={loadData} />

      {showCreate && (
        <Card title="Create New Shipment" subtitle="Select a suborder and confirm item quantities to pack.">
          <form onSubmit={handleCreateShipment} className="space-y-4">
            <Field label="Suborder" required>
              <select
                value={selectedSuborderId}
                onChange={(e) => setSelectedSuborderId(e.target.value)}
                className={inputClass}
              >
                <option value="">Select a suborder...</option>
                {suborders.map((so) => (
                  <option key={so.id} value={so.id}>
                    {so.suborder_number} — {so.status} ({so.total_quantity ?? so.item_count} qty)
                  </option>
                ))}
              </select>
            </Field>

            {orderItems.length > 0 && (
              <div className="overflow-x-auto rounded-lg border border-gray-100">
                <table className="w-full text-left text-sm">
                  <thead className="bg-gray-50 text-xs uppercase text-gray-500">
                    <tr>
                      <th className="px-4 py-2.5">Product</th>
                      <th className="px-4 py-2.5">SKU</th>
                      <th className="px-4 py-2.5">Ordered</th>
                      <th className="px-4 py-2.5">Ship Qty</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {orderItems.map((item) => (
                      <tr key={item.id}>
                        <td className="px-4 py-2.5 font-medium">{item.product_name}</td>
                        <td className="px-4 py-2.5 text-gray-500">{item.seller_sku}</td>
                        <td className="px-4 py-2.5">{item.quantity}</td>
                        <td className="px-4 py-2.5 w-28">
                          <input
                            type="number"
                            min={0}
                            max={item.quantity}
                            value={quantities[item.id] ?? 0}
                            onChange={(e) =>
                              setQuantities((prev) => ({
                                ...prev,
                                [item.id]: Number(e.target.value),
                              }))
                            }
                            className={inputClass}
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <button type="submit" disabled={busy || !selectedSuborderId} className={btnPrimary}>
              <Truck size={16} />
              {busy ? "Creating..." : "Create Shipment"}
            </button>
          </form>
        </Card>
      )}

      {trackingTarget && (
        <Card title="Assign Courier Tracking">
          <form onSubmit={handleAssignTracking} className="grid gap-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
            <Field label="Carrier Code" required>
              <input
                required
                maxLength={64}
                value={carrierCode}
                onChange={(e) => setCarrierCode(e.target.value)}
                placeholder="e.g. DELHIVERY"
                className={inputClass}
              />
            </Field>
            <Field label="AWB Number" required>
              <input
                required
                minLength={3}
                maxLength={100}
                value={awbNumber}
                onChange={(e) => setAwbNumber(e.target.value)}
                placeholder="Tracking / AWB number"
                className={inputClass}
              />
            </Field>
            <div className="flex gap-2">
              <button type="submit" disabled={busy} className={btnPrimary}>
                Save
              </button>
              <button
                type="button"
                onClick={() => setTrackingTarget("")}
                className={btnSecondary}
              >
                Cancel
              </button>
            </div>
          </form>
        </Card>
      )}

      <Card title="Shipments List" subtitle={`${shipments.length} shipment(s)`}>
        {loading ? (
          <LoadingState label="Loading shipments..." />
        ) : shipments.length === 0 ? (
          <EmptyState
            title="No shipments created yet"
            description="Create a shipment above once a customer order is assigned to your store."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="border-b border-gray-100 bg-gray-50 text-xs uppercase text-gray-500">
                <tr>
                  <th className="px-4 py-3">Shipment #</th>
                  <th className="px-4 py-3">Order #</th>
                  <th className="px-4 py-3">Carrier / AWB</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Created</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {shipments.map((s) => (
                  <tr key={s.id} className="hover:bg-gray-50/70">
                    <td className="px-4 py-3 font-semibold text-gray-900">
                      {s.shipment_number || s.id}
                    </td>
                    <td className="px-4 py-3 text-gray-600">{s.order_number || "—"}</td>
                    <td className="px-4 py-3 text-gray-600">
                      {s.carrier_code ? `${s.carrier_code} · ${s.awb_number || "—"}` : "Unassigned"}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge value={s.status} />
                    </td>
                    <td className="px-4 py-3 text-gray-600">{formatDate(s.created_at)}</td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap justify-end gap-2">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => {
                            setTrackingTarget(s.id);
                            setCarrierCode(s.carrier_code || "");
                            setAwbNumber(s.awb_number || "");
                          }}
                          className="text-xs font-semibold text-blue-600 hover:underline"
                        >
                          Tracking
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() =>
                            runShipmentAction(
                              s.id,
                              "ready",
                              { reason: "Packed and ready to ship" },
                              "Shipment marked ready for pickup."
                            )
                          }
                          className="text-xs font-semibold text-emerald-600 hover:underline"
                        >
                          Mark Ready
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() =>
                            runShipmentAction(
                              s.id,
                              "cancel",
                              { reason: "Cancelled by seller" },
                              "Shipment cancelled."
                            )
                          }
                          className={btnDanger}
                        >
                          Cancel
                        </button>
                      </div>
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
