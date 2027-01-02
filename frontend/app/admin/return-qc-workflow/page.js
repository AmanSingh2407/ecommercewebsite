"use client";

import { useCallback, useEffect, useState } from "react";
import { apiRequest } from "@/lib/api";
import {
  AdminErrorBanner,
  AdminPageHeader,
  AdminStatusBadge,
  AdminToast,
  adminBtnPrimary,
  adminBtnSecondary,
  adminBtnSuccess,
  adminInput,
  extractAdminList,
  formatAdminError,
  useAdminToast,
} from "@/components/admin/AdminDataTable";

export default function ReturnQcWorkflowPage() {
  const { toast, showToast, clearToast } = useAdminToast();

  const [returnsList, setReturnsList] = useState([]);
  const [selectedReturnId, setSelectedReturnId] = useState("");
  const [items, setItems] = useState([]);
  const [inspection, setInspection] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const [qcForm, setQcForm] = useState({
    item_id: "",
    received_quantity: 1,
    accepted_quantity: 1,
    rejected_quantity: 0,
    condition: "GOOD",
    disposition: "RESTOCK",
    remarks: "",
    reason: "",
  });

  const loadReturns = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest("admin/returns/?page=1&page_size=50", {
        method: "GET",
        authenticated: true,
      });
      const list = extractAdminList(res);
      setReturnsList(list);
      if (!selectedReturnId && list[0]?.id) {
        setSelectedReturnId(list[0].id);
      }
    } catch (err) {
      setError(formatAdminError(err, "Unable to load returns for QC."));
    } finally {
      setLoading(false);
    }
  }, [selectedReturnId]);

  useEffect(() => {
    loadReturns();
  }, [loadReturns]);

  const loadInspection = useCallback(async () => {
    if (!selectedReturnId) return;
    try {
      const base = `admin/returns/${encodeURIComponent(selectedReturnId)}`;
      const [itemsRes, inspRes] = await Promise.allSettled([
        apiRequest(`${base}/items/`, { method: "GET", authenticated: true }),
        apiRequest(`${base}/inspection/`, { method: "GET", authenticated: true }),
      ]);
      if (itemsRes.status === "fulfilled") {
        const list = extractAdminList(itemsRes.value);
        setItems(list);
        if (list[0]?.id) {
          setQcForm((prev) => ({ ...prev, item_id: list[0].id }));
        }
      }
      if (inspRes.status === "fulfilled") setInspection(inspRes.value);
      else setInspection(null);
    } catch (err) {
      showToast(formatAdminError(err, "Unable to load inspection."), "error");
    }
  }, [selectedReturnId, showToast]);

  useEffect(() => {
    loadInspection();
  }, [loadInspection]);

  const runAction = async (suffix, body, successMsg) => {
    if (!selectedReturnId) return;
    setBusy(true);
    try {
      await apiRequest(`admin/returns/${encodeURIComponent(selectedReturnId)}/${suffix}`, {
        method: "POST",
        authenticated: true,
        body,
      });
      showToast(successMsg);
      await loadInspection();
    } catch (err) {
      showToast(formatAdminError(err, "QC action failed."), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleRecordItem = (e) => {
    e.preventDefault();
    const payload = {
      item_id: qcForm.item_id,
      received_quantity: Number(qcForm.received_quantity),
      accepted_quantity: Number(qcForm.accepted_quantity),
      rejected_quantity: Number(qcForm.rejected_quantity),
      condition: qcForm.condition.trim(),
      disposition: qcForm.disposition,
      remarks: qcForm.remarks.trim(),
    };
    if (payload.rejected_quantity > 0) {
      if (!qcForm.reason.trim()) {
        showToast("Provide a reason for rejected units.", "error");
        return;
      }
      payload.reason = qcForm.reason.trim();
    }
    runAction("inspection/items/", payload, "QC item inspection recorded.");
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <AdminPageHeader
        title="Return QC Workflow"
        subtitle="Start inspections, record accepted/rejected quantities, finalize QC, and restock items."
        onRefresh={() => {
          loadReturns();
          loadInspection();
        }}
        refreshing={loading}
      />

      <AdminErrorBanner message={error} onRetry={loadReturns} />

      <div className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm">
        <label className="mb-1.5 block text-xs font-semibold text-gray-600">Select Return</label>
        <select
          value={selectedReturnId}
          onChange={(e) => setSelectedReturnId(e.target.value)}
          className={adminInput}
        >
          <option value="">Select a return request...</option>
          {returnsList.map((r) => (
            <option key={r.id} value={r.id}>
              {r.reference || r.id} — {r.status}
            </option>
          ))}
        </select>

        {selectedReturnId && (
          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => runAction("inspection/start/", {}, "QC inspection started.")}
              className={adminBtnSecondary}
            >
              Start Inspection
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => runAction("inspection/finalize/", {}, "QC inspection finalized.")}
              className={adminBtnPrimary}
            >
              Finalize Inspection
            </button>
          </div>
        )}
      </div>

      {inspection && (
        <div className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-bold text-gray-900">Inspection Summary</h2>
            <AdminStatusBadge value={inspection.outcome || "IN_PROGRESS"} />
          </div>
          <div className="grid gap-3 text-sm sm:grid-cols-5">
            <div><p className="text-xs text-gray-400">Required</p><p className="font-bold">{inspection.required ?? "—"}</p></div>
            <div><p className="text-xs text-gray-400">Inspected</p><p className="font-bold">{inspection.inspected ?? "—"}</p></div>
            <div><p className="text-xs text-gray-400">Received</p><p className="font-bold">{inspection.received ?? "—"}</p></div>
            <div><p className="text-xs text-gray-400">Accepted</p><p className="font-bold text-emerald-600">{inspection.accepted ?? "—"}</p></div>
            <div><p className="text-xs text-gray-400">Rejected</p><p className="font-bold text-red-600">{inspection.rejected ?? "—"}</p></div>
          </div>
        </div>
      )}

      {items.length > 0 && (
        <div className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm">
          <h2 className="mb-4 font-bold text-gray-900">Record Item QC Result</h2>
          <form onSubmit={handleRecordItem} className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-semibold text-gray-600">Return Item</label>
              <select
                value={qcForm.item_id}
                onChange={(e) => setQcForm({ ...qcForm, item_id: e.target.value })}
                className={adminInput}
              >
                {items.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.id} (Requested: {item.requested_quantity})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-gray-600">Disposition</label>
              <select
                value={qcForm.disposition}
                onChange={(e) => setQcForm({ ...qcForm, disposition: e.target.value })}
                className={adminInput}
              >
                <option value="RESTOCK">RESTOCK</option>
                <option value="DAMAGED">DAMAGED</option>
                <option value="RETURN_TO_VENDOR">RETURN_TO_VENDOR</option>
                <option value="DISCARD">DISCARD</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-gray-600">Received Qty</label>
              <input
                type="number"
                min={0}
                value={qcForm.received_quantity}
                onChange={(e) => setQcForm({ ...qcForm, received_quantity: e.target.value })}
                className={adminInput}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-gray-600">Accepted Qty</label>
              <input
                type="number"
                min={0}
                value={qcForm.accepted_quantity}
                onChange={(e) => setQcForm({ ...qcForm, accepted_quantity: e.target.value })}
                className={adminInput}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-gray-600">Rejected Qty</label>
              <input
                type="number"
                min={0}
                value={qcForm.rejected_quantity}
                onChange={(e) => setQcForm({ ...qcForm, rejected_quantity: e.target.value })}
                className={adminInput}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-gray-600">Condition</label>
              <input
                required
                value={qcForm.condition}
                onChange={(e) => setQcForm({ ...qcForm, condition: e.target.value })}
                placeholder="GOOD / OPENED / DAMAGED"
                className={adminInput}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-gray-600">Remarks</label>
              <input
                value={qcForm.remarks}
                onChange={(e) => setQcForm({ ...qcForm, remarks: e.target.value })}
                className={adminInput}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-gray-600">Rejection Reason (if rejected &gt; 0)</label>
              <input
                value={qcForm.reason}
                onChange={(e) => setQcForm({ ...qcForm, reason: e.target.value })}
                className={adminInput}
              />
            </div>
            <div className="flex flex-wrap gap-2 sm:col-span-2">
              <button type="submit" disabled={busy} className={adminBtnPrimary}>
                Save QC Result
              </button>
              <button
                type="button"
                disabled={busy || !qcForm.item_id}
                onClick={() =>
                  runAction("inspection/restock/", { item_id: qcForm.item_id }, "Item restocked!")
                }
                className={adminBtnSuccess}
              >
                Restock Item
              </button>
            </div>
          </form>
        </div>
      )}

      <AdminToast toast={toast} onClose={clearToast} />
    </div>
  );
}
