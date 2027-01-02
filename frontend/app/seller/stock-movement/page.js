"use client";

import { useCallback, useEffect, useState } from "react";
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
  extractList,
  formatDate,
  formatError,
  inputClass,
  useToast,
} from "../../../components/seller/SellerUI";

export default function SellerStockMovementPage() {
  const { toast, showToast, clearToast } = useToast();

  const [inventoryList, setInventoryList] = useState([]);
  const [selectedId, setSelectedId] = useState("");
  const [movements, setMovements] = useState([]);
  const [loading, setLoading] = useState(true);
  const [movLoading, setMovLoading] = useState(false);
  const [error, setError] = useState("");

  const loadInventory = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest("vendor/inventory/?page=1&page_size=50", {
        method: "GET",
        authenticated: true,
      });
      const list = extractList(res);
      setInventoryList(list);
      if (!selectedId && list[0]?.id) {
        setSelectedId(list[0].id);
      }
    } catch (err) {
      const msg = formatError(err, "Unable to load inventory records.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setLoading(false);
    }
  }, [selectedId, showToast]);

  useEffect(() => {
    loadInventory();
  }, [loadInventory]);

  const loadMovements = useCallback(async () => {
    if (!selectedId) {
      setMovements([]);
      return;
    }
    setMovLoading(true);
    setError("");
    try {
      const res = await apiRequest(
        `vendor/inventory/${encodeURIComponent(selectedId)}/movements/`,
        { method: "GET", authenticated: true }
      );
      setMovements(extractList(res));
    } catch (err) {
      const msg = formatError(err, "Unable to load stock movement history.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setMovLoading(false);
    }
  }, [selectedId, showToast]);

  useEffect(() => {
    loadMovements();
  }, [loadMovements]);

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHeader
        title="Stock Movement History"
        subtitle="Audit every stock-in, stock-out, adjustment, and damage event per inventory record."
        onRefresh={() => {
          loadInventory();
          loadMovements();
        }}
        refreshing={loading || movLoading}
      />

      <ErrorAlert message={error} onRetry={loadMovements} />

      {loading ? (
        <LoadingState label="Loading inventory records..." />
      ) : inventoryList.length === 0 ? (
        <Card>
          <EmptyState
            title="No inventory records found"
            description="Create stock records under Inventory first to view their movement audit log."
          />
        </Card>
      ) : (
        <>
          <Card title="Select Inventory Record">
            <Field label="Offer Inventory">
              <select
                value={selectedId}
                onChange={(e) => setSelectedId(e.target.value)}
                className={inputClass}
              >
                {inventoryList.map((inv) => (
                  <option key={inv.id} value={inv.id}>
                    Offer {String(inv.offer_id || "").slice(0, 8)}… — Qty: {inv.quantity} (Avail:{" "}
                    {inv.available_quantity}) · {inv.stock_status}
                  </option>
                ))}
              </select>
            </Field>
          </Card>

          <Card title="Movements" subtitle={`${movements.length} event(s)`}>
            {movLoading ? (
              <LoadingState label="Loading movements..." />
            ) : movements.length === 0 ? (
              <EmptyState title="No stock movements recorded for this inventory item" />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] text-left text-sm">
                  <thead className="border-b border-gray-100 bg-gray-50 text-xs uppercase text-gray-500">
                    <tr>
                      <th className="px-4 py-3">Type</th>
                      <th className="px-4 py-3">Delta</th>
                      <th className="px-4 py-3">Previous</th>
                      <th className="px-4 py-3">New</th>
                      <th className="px-4 py-3">Reason</th>
                      <th className="px-4 py-3">Reference</th>
                      <th className="px-4 py-3">Date</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {movements.map((m) => (
                      <tr key={m.id} className="hover:bg-gray-50/70">
                        <td className="px-4 py-3">
                          <StatusBadge value={m.movement_type} />
                        </td>
                        <td className="px-4 py-3 font-semibold text-gray-900">{m.quantity}</td>
                        <td className="px-4 py-3 text-gray-600">{m.previous_quantity}</td>
                        <td className="px-4 py-3 font-semibold text-gray-900">
                          {m.new_quantity}
                        </td>
                        <td className="px-4 py-3 text-gray-600">{m.reason || "—"}</td>
                        <td className="px-4 py-3 font-mono text-xs text-gray-500">
                          {m.reference_type
                            ? `${m.reference_type}:${m.reference_id || ""}`
                            : "—"}
                        </td>
                        <td className="px-4 py-3 text-gray-600">{formatDate(m.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}

      <ToastBanner toast={toast} onClose={clearToast} />
    </div>
  );
}
