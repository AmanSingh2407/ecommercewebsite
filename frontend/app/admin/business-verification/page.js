"use client";

import { useCallback, useEffect, useState } from "react";
import { X } from "lucide-react";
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

export default function KycReviewPage() {
  const { toast, showToast, clearToast } = useAdminToast();

  const [vendors, setVendors] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [kycFilter, setKycFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [selected, setSelected] = useState(null);
  const [kycDetail, setKycDetail] = useState(null);
  const [docs, setDocs] = useState([]);
  const [bank, setBank] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [reasonCode, setReasonCode] = useState("INVALID_DOCUMENT");
  const [docReason, setDocReason] = useState("Document is unreadable or expired");

  const loadVendors = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({
        page: String(page),
        page_size: "20",
        ordering: "-created_at",
      });
      if (search.trim()) qs.set("search", search.trim());
      if (kycFilter) qs.set("kyc_status", kycFilter);
      if (statusFilter) qs.set("status", statusFilter);

      const res = await apiRequest(`admin/vendors/?${qs.toString()}`, {
        method: "GET",
        authenticated: true,
      });
      setVendors(extractAdminList(res));
      setTotalCount(extractAdminCount(res));
    } catch (err) {
      setError(formatAdminError(err, "Unable to load KYC review queue."));
    } finally {
      setLoading(false);
    }
  }, [page, search, kycFilter, statusFilter]);

  useEffect(() => {
    loadVendors();
  }, [loadVendors]);

  const openVendorReview = async (vendor) => {
    setSelected(vendor);
    setDetailLoading(true);
    setKycDetail(null);
    setDocs([]);
    setBank(null);
    try {
      const base = `admin/vendors/${encodeURIComponent(vendor.id)}`;
      const [kycRes, docsRes, bankRes] = await Promise.allSettled([
        apiRequest(`${base}/kyc/`, { method: "GET", authenticated: true }),
        apiRequest(`${base}/documents/`, { method: "GET", authenticated: true }),
        apiRequest(`${base}/bank-account/`, { method: "GET", authenticated: true }),
      ]);
      if (kycRes.status === "fulfilled") setKycDetail(kycRes.value);
      if (docsRes.status === "fulfilled") setDocs(extractAdminList(docsRes.value));
      if (bankRes.status === "fulfilled") setBank(bankRes.value);
    } finally {
      setDetailLoading(false);
    }
  };

  const runKycAction = async (action, body, successMsg) => {
    if (!selected || !kycDetail?.id) return;
    setBusy(true);
    try {
      await apiRequest(
        `admin/vendors/${encodeURIComponent(selected.id)}/kyc/${encodeURIComponent(kycDetail.id)}/${action}/`,
        { method: "POST", authenticated: true, body }
      );
      showToast(successMsg);
      await Promise.all([loadVendors(), openVendorReview(selected)]);
    } catch (err) {
      showToast(formatAdminError(err, "KYC action failed."), "error");
    } finally {
      setBusy(false);
    }
  };

  const runDocAction = async (docId, action, body, successMsg) => {
    if (!selected) return;
    setBusy(true);
    try {
      await apiRequest(
        `admin/vendors/${encodeURIComponent(selected.id)}/documents/${encodeURIComponent(docId)}/${action}/`,
        { method: "POST", authenticated: true, body }
      );
      showToast(successMsg);
      await openVendorReview(selected);
    } catch (err) {
      showToast(formatAdminError(err, "Document action failed."), "error");
    } finally {
      setBusy(false);
    }
  };

  const rejectBank = async () => {
    if (!selected) return;
    setBusy(true);
    try {
      await apiRequest(
        `admin/vendors/${encodeURIComponent(selected.id)}/bank-account/reject/`,
        {
          method: "POST",
          authenticated: true,
          body: { reason_code: reasonCode.trim().toUpperCase() || "BANK_MISMATCH" },
        }
      );
      showToast("Bank account rejected.");
      await openVendorReview(selected);
    } catch (err) {
      showToast(formatAdminError(err, "Unable to reject bank account."), "error");
    } finally {
      setBusy(false);
    }
  };

  const columns = [
    {
      key: "store_name",
      label: "Store",
      render: (v) => (
        <div>
          <p className="font-semibold text-gray-900">{v.store_name || "Unnamed Store"}</p>
          <p className="text-xs text-gray-400">{v.slug || v.id}</p>
        </div>
      ),
    },
    { key: "status", label: "Vendor Status", render: (v) => <AdminStatusBadge value={v.status} /> },
    { key: "kyc_status", label: "KYC Status", render: (v) => <AdminStatusBadge value={v.kyc_status || "NOT_SUBMITTED"} /> },
    { key: "created_at", label: "Registered", render: (v) => formatAdminDate(v.created_at) },
    {
      key: "actions",
      label: "Review",
      align: "right",
      render: (v) => (
        <button
          type="button"
          onClick={() => openVendorReview(v)}
          className={`${adminBtnSecondary} px-3 py-1.5 text-xs`}
        >
          Review KYC
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <AdminPageHeader
        title="KYC Review Queue"
        subtitle="Review vendor KYC submissions, verify documents, and approve or reject accounts."
        onRefresh={loadVendors}
        refreshing={loading}
      />

      <AdminErrorBanner message={error} onRetry={loadVendors} />

      <AdminDataTable
        columns={columns}
        rows={vendors}
        loading={loading}
        emptyTitle="No vendors match your filters"
        search={search}
        onSearchChange={(val) => {
          setPage(1);
          setSearch(val);
        }}
        searchPlaceholder="Search store name or slug..."
        filters={
          <>
            <select
              value={kycFilter}
              onChange={(e) => {
                setPage(1);
                setKycFilter(e.target.value);
              }}
              aria-label="Filter KYC status"
              className={`${adminInput} w-auto py-2 text-xs`}
            >
              <option value="">All KYC Status</option>
              <option value="DRAFT">Draft</option>
              <option value="SUBMITTED">Submitted</option>
              <option value="UNDER_REVIEW">Under Review</option>
              <option value="CHANGES_REQUESTED">Changes Requested</option>
              <option value="APPROVED">Approved</option>
              <option value="REJECTED">Rejected</option>
            </select>
            <select
              value={statusFilter}
              onChange={(e) => {
                setPage(1);
                setStatusFilter(e.target.value);
              }}
              aria-label="Filter vendor status"
              className={`${adminInput} w-auto py-2 text-xs`}
            >
              <option value="">All Vendor Status</option>
              <option value="PENDING">Pending</option>
              <option value="ACTIVE">Active</option>
              <option value="SUSPENDED">Suspended</option>
            </select>
          </>
        }
        page={page}
        pageSize={20}
        totalCount={totalCount}
        onPageChange={setPage}
      />

      {selected && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl bg-white p-6 shadow-xl">
            <div className="mb-5 flex items-start justify-between gap-3 border-b border-gray-100 pb-4">
              <div>
                <h2 className="text-lg font-bold text-gray-900">
                  {selected.store_name || "Vendor"} — KYC Review
                </h2>
                <p className="text-xs text-gray-400">{selected.id}</p>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                aria-label="Close modal"
                className="rounded-lg p-1.5 text-gray-400 hover:bg-gray-100"
              >
                <X size={18} />
              </button>
            </div>

            {detailLoading ? (
              <p className="py-8 text-center text-sm text-gray-500">Loading KYC details...</p>
            ) : (
              <div className="space-y-5 text-sm">
                <div className="rounded-xl border border-gray-100 p-4">
                  <div className="mb-3 flex items-center justify-between">
                    <h3 className="font-bold text-gray-900">KYC Application</h3>
                    <AdminStatusBadge value={kycDetail?.state || "NOT_SUBMITTED"} />
                  </div>
                  {kycDetail ? (
                    <>
                      <div className="grid gap-3 sm:grid-cols-3">
                        <div>
                          <p className="text-xs text-gray-400">Revision</p>
                          <p className="font-semibold">#{kycDetail.revision}</p>
                        </div>
                        <div>
                          <p className="text-xs text-gray-400">Identity Check</p>
                          <AdminStatusBadge value={kycDetail.identity_check} />
                        </div>
                        <div>
                          <p className="text-xs text-gray-400">Submitted</p>
                          <p>{formatAdminDate(kycDetail.submitted_at)}</p>
                        </div>
                      </div>

                      <div className="mt-4 space-y-3 border-t border-gray-100 pt-4">
                        <input
                          type="text"
                          value={reasonCode}
                          onChange={(e) => setReasonCode(e.target.value.toUpperCase())}
                          placeholder="REASON_CODE (uppercase, e.g. INVALID_DOCUMENT)"
                          className={`${adminInput} text-xs uppercase`}
                        />
                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => runKycAction("start-review", {}, "KYC review started.")}
                            className={adminBtnSecondary}
                          >
                            Start Review
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => runKycAction("approve", {}, "KYC approved!")}
                            className={adminBtnPrimary}
                          >
                            Approve KYC
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              runKycAction(
                                "request-changes",
                                { reason_code: reasonCode.trim() || "CHANGES_REQUIRED" },
                                "Changes requested from seller."
                              )
                            }
                            className={adminBtnSecondary}
                          >
                            Request Changes
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              runKycAction(
                                "reject",
                                { reason_code: reasonCode.trim() || "KYC_REJECTED" },
                                "KYC rejected."
                              )
                            }
                            className={adminBtnDanger}
                          >
                            Reject KYC
                          </button>
                        </div>
                      </div>
                    </>
                  ) : (
                    <p className="text-xs text-gray-500">No KYC record submitted yet.</p>
                  )}
                </div>

                <div className="rounded-xl border border-gray-100 p-4">
                  <h3 className="mb-3 font-bold text-gray-900">Uploaded Documents ({docs.length})</h3>
                  {docs.length === 0 ? (
                    <p className="text-xs text-gray-500">No documents uploaded.</p>
                  ) : (
                    <div className="space-y-3">
                      <input
                        type="text"
                        value={docReason}
                        onChange={(e) => setDocReason(e.target.value)}
                        placeholder="Rejection reason for documents"
                        className={`${adminInput} text-xs`}
                      />
                      {docs.map((doc) => (
                        <div
                          key={doc.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-gray-50 p-3"
                        >
                          <div>
                            <p className="font-semibold text-gray-800">
                              {String(doc.kind || "").replace(/_/g, " ")}
                            </p>
                            <p className="text-xs text-gray-500">
                              {doc.media_type} · {Math.round(Number(doc.byte_size || 0) / 1024)} KB
                            </p>
                          </div>
                          <div className="flex flex-wrap items-center gap-2">
                            <AdminStatusBadge value={doc.state} />
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                runDocAction(doc.id, "verify", {}, "Document verified.")
                              }
                              className={adminBtnSuccess}
                            >
                              Verify
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                runDocAction(
                                  doc.id,
                                  "reject",
                                  { rejection_reason: docReason.trim() || "Invalid document" },
                                  "Document rejected."
                                )
                              }
                              className={adminBtnDanger}
                            >
                              Reject
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {bank && (
                  <div className="rounded-xl border border-gray-100 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h3 className="font-bold text-gray-900">Bank Account</h3>
                        <p className="mt-1 text-xs text-gray-500">
                          {bank.masked?.holder_masked} · {bank.masked?.account_number_masked} ·{" "}
                          {bank.masked?.ifsc_masked}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <AdminStatusBadge value={bank.state} />
                        <button
                          type="button"
                          disabled={busy}
                          onClick={rejectBank}
                          className={adminBtnDanger}
                        >
                          Reject Bank
                        </button>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      <AdminToast toast={toast} onClose={clearToast} />
    </div>
  );
}
