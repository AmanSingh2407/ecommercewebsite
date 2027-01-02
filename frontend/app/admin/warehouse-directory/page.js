"use client";

import { useCallback, useEffect, useState } from "react";
import { apiRequest } from "@/lib/api";
import AdminDataTable, {
  AdminErrorBanner,
  AdminPageHeader,
  AdminStatusBadge,
  AdminToast,
  adminBtnDanger,
  adminBtnSuccess,
  adminInput,
  extractAdminList,
  formatAdminError,
  useAdminToast,
} from "@/components/admin/AdminDataTable";

export default function AdminWarehouseDirectoryPage() {
  const { toast, showToast, clearToast } = useAdminToast();

  const [vendors, setVendors] = useState([]);
  const [vendorId, setVendorId] = useState("");
  const [warehouses, setWarehouses] = useState([]);
  const [stateFilter, setStateFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reasonCode, setReasonCode] = useState("POLICY_VIOLATION");

  const loadVendors = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest("admin/vendors/?page=1&page_size=100", {
        method: "GET",
        authenticated: true,
      });
      const list = extractAdminList(res);
      setVendors(list);
      if (!vendorId && list[0]?.id) {
        setVendorId(list[0].id);
      }
    } catch (err) {
      setError(formatAdminError(err, "Unable to load vendors."));
      setLoading(false);
    }
  }, [vendorId]);

  useEffect(() => {
    loadVendors();
  }, [loadVendors]);

  const loadWarehouses = useCallback(async () => {
    if (!vendorId) {
      setWarehouses([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ page: "1", page_size: "50" });
      if (stateFilter) qs.set("state", stateFilter);
      const res = await apiRequest(
        `admin/vendors/${encodeURIComponent(vendorId)}/warehouses/?${qs.toString()}`,
        { method: "GET", authenticated: true }
      );
      setWarehouses(extractAdminList(res));
    } catch (err) {
      setError(formatAdminError(err, "Unable to load vendor warehouses."));
    } finally {
      setLoading(false);
    }
  }, [vendorId, stateFilter]);

  useEffect(() => {
    loadWarehouses();
  }, [loadWarehouses]);

  const runAction = async (warehouseId, action, body, successMsg) => {
    setBusy(true);
    try {
      await apiRequest(
        `admin/vendors/${encodeURIComponent(vendorId)}/warehouses/${encodeURIComponent(warehouseId)}/${action}/`,
        { method: "POST", authenticated: true, body }
      );
      showToast(successMsg);
      await loadWarehouses();
    } catch (err) {
      showToast(formatAdminError(err, "Warehouse action failed."), "error");
    } finally {
      setBusy(false);
    }
  };

  const columns = [
    { key: "label", label: "Warehouse", render: (w) => <span className="font-semibold text-gray-900">{w.label}</span> },
    {
      key: "location",
      label: "Location",
      render: (w) => `${w.city}, ${w.region} ${w.postal_code} (${w.country})`,
    },
    {
      key: "flags",
      label: "Capabilities",
      render: (w) => (
        <span className="text-xs text-gray-600">
          {[w.pickup && "Pickup", w.returns && "Returns"].filter(Boolean).join(" / ") || "—"}
        </span>
      ),
    },
    { key: "state", label: "Status", render: (w) => <AdminStatusBadge value={w.state} /> },
    {
      key: "actions",
      label: "Actions",
      align: "right",
      render: (w) => (
        <div className="flex flex-wrap justify-end gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => runAction(w.id, "activate", {}, "Warehouse activated.")}
            className={adminBtnSuccess}
          >
            Activate
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              runAction(
                w.id,
                "reject",
                { reason_code: reasonCode.trim().toUpperCase() || "INVALID_ADDRESS" },
                "Warehouse rejected."
              )
            }
            className={adminBtnDanger}
          >
            Reject
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              runAction(
                w.id,
                "deactivate",
                { reason_code: reasonCode.trim().toUpperCase() || "ADMIN_DEACTIVATED" },
                "Warehouse deactivated."
              )
            }
            className={adminBtnDanger}
          >
            Deactivate
          </button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <AdminPageHeader
        title="Warehouses"
        subtitle="Inspect and moderate seller pickup and return warehouses."
        onRefresh={loadWarehouses}
        refreshing={loading}
      />

      <AdminErrorBanner message={error} onRetry={loadWarehouses} />

      <AdminDataTable
        columns={columns}
        rows={warehouses}
        loading={loading}
        emptyTitle="No warehouses found for this vendor"
        filters={
          <>
            <select
              value={vendorId}
              onChange={(e) => setVendorId(e.target.value)}
              aria-label="Select vendor"
              className={`${adminInput} w-auto min-w-[200px] py-2 text-xs`}
            >
              <option value="">Select vendor...</option>
              {vendors.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.store_name || v.slug || v.id}
                </option>
              ))}
            </select>
            <select
              value={stateFilter}
              onChange={(e) => setStateFilter(e.target.value)}
              aria-label="Filter warehouse state"
              className={`${adminInput} w-auto py-2 text-xs`}
            >
              <option value="">All States</option>
              <option value="PENDING">Pending</option>
              <option value="ACTIVE">Active</option>
              <option value="INACTIVE">Inactive</option>
              <option value="REJECTED">Rejected</option>
            </select>
            <input
              type="text"
              value={reasonCode}
              onChange={(e) => setReasonCode(e.target.value.toUpperCase())}
              placeholder="REASON_CODE"
              className={`${adminInput} w-44 py-2 text-xs uppercase`}
            />
          </>
        }
      />

      <AdminToast toast={toast} onClose={clearToast} />
    </div>
  );
}
