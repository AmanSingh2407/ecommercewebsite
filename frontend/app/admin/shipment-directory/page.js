"use client";

import { useCallback, useEffect, useState } from "react";
import { apiRequest } from "@/lib/api";
import AdminDataTable, {
  AdminErrorBanner,
  AdminPageHeader,
  AdminStatusBadge,
  AdminToast,
  adminBtnDanger,
  adminBtnPrimary,
  adminBtnSecondary,
  adminBtnSuccess,
  adminInput,
  extractAdminCount,
  extractAdminList,
  formatAdminDate,
  formatAdminError,
  useAdminToast,
} from "@/components/admin/AdminDataTable";

export default function AdminShipmentsPage() {
  const { toast, showToast, clearToast } = useAdminToast();

  const [shipments, setShipments] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const [trackingId, setTrackingId] = useState("");
  const [carrierCode, setCarrierCode] = useState("");
  const [awbNumber, setAwbNumber] = useState("");

  const loadShipments = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ page: String(page), page_size: "20" });
      if (statusFilter) qs.set("status", statusFilter);
      if (search.trim()) qs.set("search", search.trim());

      const res = await apiRequest(`admin/shipments/?${qs.toString()}`, {
        method: "GET",
        authenticated: true,
      });
      setShipments(extractAdminList(res));
      setTotalCount(extractAdminCount(res));
    } catch (err) {
      setError(formatAdminError(err, "Unable to load shipments."));
    } finally {
      setLoading(false);
    }
  }, [page, statusFilter, search]);

  useEffect(() => {
    loadShipments();
  }, [loadShipments]);

  const runAction = async (id, action, body, successMsg) => {
    setBusy(true);
    try {
      await apiRequest(`admin/shipments/${encodeURIComponent(id)}/${action}/`, {
        method: "POST",
        authenticated: true,
        body,
      });
      showToast(successMsg);
      await loadShipments();
    } catch (err) {
      showToast(formatAdminError(err, "Shipment action failed."), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleAssignTracking = async (e) => {
    e.preventDefault();
    if (!trackingId || !carrierCode.trim() || !awbNumber.trim()) return;
    await runAction(
      trackingId,
      "assign-tracking",
      { carrier_code: carrierCode.trim(), awb_number: awbNumber.trim() },
      "Tracking assigned."
    );
    setTrackingId("");
    setCarrierCode("");
    setAwbNumber("");
  };

  const columns = [
    {
      key: "shipment_number",
      label: "Shipment #",
      render: (s) => <span className="font-semibold text-gray-900">{s.shipment_number || s.id}</span>,
    },
    { key: "order_number", label: "Order #" },
    {
      key: "tracking",
      label: "Carrier / AWB",
      render: (s) => (s.carrier_code ? `${s.carrier_code} · ${s.awb_number || "—"}` : "Unassigned"),
    },
    { key: "status", label: "Status", render: (s) => <AdminStatusBadge value={s.status} /> },
    { key: "created_at", label: "Created", render: (s) => formatAdminDate(s.created_at) },
    {
      key: "actions",
      label: "Actions",
      align: "right",
      render: (s) => (
        <div className="flex flex-wrap justify-end gap-2">
          <button
            type="button"
            onClick={() => {
              setTrackingId(s.id);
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
              runAction(s.id, "ready", { reason: "Ready for pickup" }, "Marked ready.")
            }
            className={adminBtnSuccess}
          >
            Ready
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              runAction(
                s.id,
                "transition",
                { target_status: "IN_TRANSIT", reason: "Dispatched by admin" },
                "Moved to IN_TRANSIT."
              )
            }
            className="text-xs font-semibold text-gray-700 hover:underline"
          >
            Transit
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              runAction(s.id, "cancel", { reason: "Cancelled by admin" }, "Shipment cancelled.")
            }
            className={adminBtnDanger}
          >
            Cancel
          </button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <AdminPageHeader
        title="Shipments"
        subtitle="Track marketplace shipments, assign courier AWB numbers, and update status."
        onRefresh={loadShipments}
        refreshing={loading}
      />

      <AdminErrorBanner message={error} onRetry={loadShipments} />

      {trackingId && (
        <form
          onSubmit={handleAssignTracking}
          className="flex flex-wrap items-end gap-3 rounded-2xl border border-gray-100 bg-white p-5 shadow-sm"
        >
          <div className="min-w-[180px] flex-1">
            <label className="mb-1 block text-xs font-semibold text-gray-600">Carrier Code</label>
            <input
              required
              value={carrierCode}
              onChange={(e) => setCarrierCode(e.target.value)}
              placeholder="DELHIVERY"
              className={adminInput}
            />
          </div>
          <div className="min-w-[200px] flex-1">
            <label className="mb-1 block text-xs font-semibold text-gray-600">AWB Number</label>
            <input
              required
              value={awbNumber}
              onChange={(e) => setAwbNumber(e.target.value)}
              placeholder="AWB123456789"
              className={adminInput}
            />
          </div>
          <button type="submit" disabled={busy} className={adminBtnPrimary}>
            Save Tracking
          </button>
          <button type="button" onClick={() => setTrackingId("")} className={adminBtnSecondary}>
            Cancel
          </button>
        </form>
      )}

      <AdminDataTable
        columns={columns}
        rows={shipments}
        loading={loading}
        emptyTitle="No shipments found"
        search={search}
        onSearchChange={(val) => {
          setPage(1);
          setSearch(val);
        }}
        searchPlaceholder="Search shipment or order number..."
        filters={
          <select
            value={statusFilter}
            onChange={(e) => {
              setPage(1);
              setStatusFilter(e.target.value);
            }}
            className={`${adminInput} w-auto py-2 text-xs`}
          >
            <option value="">All Statuses</option>
            <option value="CREATED">Created</option>
            <option value="READY">Ready</option>
            <option value="PICKED_UP">Picked Up</option>
            <option value="IN_TRANSIT">In Transit</option>
            <option value="OUT_FOR_DELIVERY">Out for Delivery</option>
            <option value="DELIVERED">Delivered</option>
            <option value="CANCELLED">Cancelled</option>
          </select>
        }
        page={page}
        pageSize={20}
        totalCount={totalCount}
        onPageChange={setPage}
      />

      <AdminToast toast={toast} onClose={clearToast} />
    </div>
  );
}
