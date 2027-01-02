"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Upload, Send, RotateCcw } from "lucide-react";
import { apiRequest, apiUpload } from "../../../lib/api";
import {
  Card,
  EmptyState,
  ErrorAlert,
  Field,
  LoadingState,
  PageHeader,
  StatusBadge,
  ToastBanner,
  btnPrimary,
  btnSecondary,
  extractList,
  formatDate,
  formatError,
  inputClass,
  useToast,
} from "../../../components/seller/SellerUI";

const TAX_PATHS = ["GSTIN", "ENROLMENT", "EXEMPT"];
const DOC_KINDS = [
  { value: "BUSINESS_PROOF", label: "Business Proof" },
  { value: "PAN_PROOF", label: "PAN Proof" },
  { value: "TAX_PROOF", label: "Tax Proof (GSTIN / Enrolment)" },
  { value: "CANCELLED_CHEQUE", label: "Cancelled Cheque" },
];

const emptyForm = {
  legal_name: "",
  trade_name: "",
  constitution: "",
  pan: "",
  tax_path: "GSTIN",
  tax_identifier: "",
};

export default function OnboardingKYCPage() {
  const { toast, showToast, clearToast } = useToast();

  const [current, setCurrent] = useState(null);
  const [documents, setDocuments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const [form, setForm] = useState(emptyForm);
  const [docKind, setDocKind] = useState("BUSINESS_PROOF");
  const [docFile, setDocFile] = useState(null);
  const [replaceId, setReplaceId] = useState("");

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [currentRes, docsRes] = await Promise.allSettled([
        apiRequest("vendors/kyc/current/", { method: "GET", authenticated: true }),
        apiRequest("vendors/kyc/documents/", { method: "GET", authenticated: true }),
      ]);

      if (currentRes.status === "fulfilled") {
        setCurrent(currentRes.value);
        if (currentRes.value?.tax_path) {
          setForm((prev) => ({ ...prev, tax_path: currentRes.value.tax_path }));
        }
      } else if (currentRes.reason?.status === 404) {
        setCurrent(null);
      } else {
        setError(formatError(currentRes.reason, "Unable to load KYC details."));
      }

      if (docsRes.status === "fulfilled") {
        setDocuments(extractList(docsRes.value));
      } else if (docsRes.reason?.status === 404) {
        setDocuments([]);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const buildPayload = (requireAll = false) => {
    const payload = {};
    const fields = ["legal_name", "trade_name", "constitution", "pan", "tax_path"];
    fields.forEach((key) => {
      const val = form[key]?.trim();
      if (val) payload[key] = key === "pan" ? val.toUpperCase() : val;
    });

    if (form.tax_path === "GSTIN" || form.tax_path === "ENROLMENT") {
      const id = form.tax_identifier.trim().toUpperCase();
      if (id) payload.tax_identifier = id;
      else if (requireAll) throw new Error(`Please provide a ${form.tax_path} identifier.`);
    }

    if (requireAll) {
      for (const req of ["legal_name", "constitution", "pan", "tax_path"]) {
        if (!payload[req]) throw new Error(`Please fill in ${req.replace(/_/g, " ")}.`);
      }
    }
    return payload;
  };

  const handleSaveDraft = async (e) => {
    e.preventDefault();
    setError("");
    try {
      const payload = buildPayload(false);
      if (!Object.keys(payload).length) {
        setError("Enter at least one KYC field to save.");
        return;
      }
      setBusy(true);
      const method = current?.kyc_id ? "PATCH" : "POST";
      await apiRequest("vendors/kyc/draft/", {
        method,
        authenticated: true,
        body: payload,
      });
      await loadData();
      showToast("KYC draft saved successfully.");
    } catch (err) {
      const msg = formatError(err, "Unable to save KYC draft.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  const handleSubmitKyc = async () => {
    setError("");
    setBusy(true);
    try {
      await apiRequest("vendors/kyc/submit/", {
        method: "POST",
        authenticated: true,
        body: {},
      });
      await loadData();
      showToast("KYC submitted for review!");
    } catch (err) {
      const msg = formatError(err, "Unable to submit KYC.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  const handleResubmitKyc = async () => {
    setError("");
    try {
      const payload = buildPayload(true);
      setBusy(true);
      await apiRequest("vendors/kyc/resubmit/", {
        method: "POST",
        authenticated: true,
        body: payload,
      });
      await loadData();
      showToast("KYC resubmitted for review!");
    } catch (err) {
      const msg = formatError(err, "Unable to resubmit KYC.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  const handleWithdrawKyc = async () => {
    setError("");
    setBusy(true);
    try {
      await apiRequest("vendors/kyc/withdraw/", {
        method: "POST",
        authenticated: true,
        body: {},
      });
      await loadData();
      showToast("KYC submission withdrawn.");
    } catch (err) {
      const msg = formatError(err, "Unable to withdraw KYC.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  const handleUploadDocument = async (e) => {
    e.preventDefault();
    setError("");

    if (!docFile) {
      setError("Please select a file to upload.");
      return;
    }

    const fd = new FormData();
    if (replaceId) {
      fd.append("file", docFile);
    } else {
      fd.append("kind", docKind);
      fd.append("file", docFile);
    }

    setBusy(true);
    try {
      const url = replaceId
        ? `vendors/kyc/documents/${encodeURIComponent(replaceId)}/replace/`
        : "vendors/kyc/documents/";
      await apiUpload(url, fd, "POST");
      setDocFile(null);
      setReplaceId("");
      await loadData();
      showToast(replaceId ? "Document replaced successfully." : "Document uploaded successfully.");
    } catch (err) {
      const msg = formatError(err, "Unable to upload document.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  const needsTaxId = form.tax_path === "GSTIN" || form.tax_path === "ENROLMENT";

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <PageHeader
        title="Onboarding & KYC"
        subtitle="Submit your business identity details and upload verification documents."
        onRefresh={loadData}
        refreshing={loading}
        actions={
          <Link href="/seller/kyc-status" className={btnSecondary}>
            View KYC Status
          </Link>
        }
      />

      <ErrorAlert message={error} onRetry={loadData} />

      {loading ? (
        <LoadingState label="Loading KYC details..." />
      ) : (
        <>
          {current && (
            <Card title="Current KYC Snapshot" subtitle={`Revision #${current.revision ?? 1}`}>
              <div className="grid gap-4 text-sm sm:grid-cols-4">
                <div>
                  <p className="text-xs text-gray-400">State</p>
                  <div className="mt-1">
                    <StatusBadge value={current.state} />
                  </div>
                </div>
                <div>
                  <p className="text-xs text-gray-400">Identity Check</p>
                  <div className="mt-1">
                    <StatusBadge value={current.identity_check} />
                  </div>
                </div>
                <div>
                  <p className="text-xs text-gray-400">PAN (Masked)</p>
                  <p className="mt-1 font-mono text-gray-800">
                    {current.masked?.pan_masked || "—"}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-gray-400">Submitted At</p>
                  <p className="mt-1 text-gray-700">{formatDate(current.submitted_at)}</p>
                </div>
              </div>
              <div className="mt-5 flex flex-wrap gap-2">
                <button type="button" disabled={busy} onClick={handleSubmitKyc} className={btnPrimary}>
                  <Send size={15} />
                  Submit KYC
                </button>
                <button type="button" disabled={busy} onClick={handleResubmitKyc} className={btnSecondary}>
                  <RotateCcw size={15} />
                  Resubmit KYC
                </button>
                <button type="button" disabled={busy} onClick={handleWithdrawKyc} className={btnSecondary}>
                  Withdraw
                </button>
              </div>
            </Card>
          )}

          <Card
            title={current?.kyc_id ? "Update KYC Details" : "Create KYC Draft"}
            subtitle="PAN and tax identifiers are encrypted and masked in responses."
          >
            <form onSubmit={handleSaveDraft} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Legal Name" required>
                  <input
                    type="text"
                    maxLength={200}
                    value={form.legal_name}
                    onChange={(e) => setForm({ ...form, legal_name: e.target.value })}
                    placeholder="Registered business legal name"
                    className={inputClass}
                  />
                </Field>

                <Field label="Trade Name">
                  <input
                    type="text"
                    maxLength={150}
                    value={form.trade_name}
                    onChange={(e) => setForm({ ...form, trade_name: e.target.value })}
                    placeholder="DBA / Trade name (optional)"
                    className={inputClass}
                  />
                </Field>

                <Field label="Constitution" required>
                  <input
                    type="text"
                    maxLength={40}
                    value={form.constitution}
                    onChange={(e) => setForm({ ...form, constitution: e.target.value })}
                    placeholder="e.g. PROPRIETORSHIP, PVT_LTD, LLP"
                    className={inputClass}
                  />
                </Field>

                <Field label="PAN" required>
                  <input
                    type="text"
                    maxLength={10}
                    value={form.pan}
                    onChange={(e) => setForm({ ...form, pan: e.target.value.toUpperCase() })}
                    placeholder="ABCDE1234F"
                    className={`${inputClass} uppercase`}
                  />
                </Field>

                <Field label="Tax Path" required>
                  <select
                    value={form.tax_path}
                    onChange={(e) =>
                      setForm({ ...form, tax_path: e.target.value, tax_identifier: "" })
                    }
                    className={inputClass}
                  >
                    {TAX_PATHS.map((p) => (
                      <option key={p} value={p}>
                        {p}
                      </option>
                    ))}
                  </select>
                </Field>

                {needsTaxId && (
                  <Field label={form.tax_path === "GSTIN" ? "GSTIN" : "Enrolment ID"} required>
                    <input
                      type="text"
                      maxLength={32}
                      value={form.tax_identifier}
                      onChange={(e) =>
                        setForm({ ...form, tax_identifier: e.target.value.toUpperCase() })
                      }
                      placeholder={
                        form.tax_path === "GSTIN" ? "15-character GSTIN" : "Enrolment ID"
                      }
                      className={`${inputClass} uppercase`}
                    />
                  </Field>
                )}
              </div>

              <div className="flex flex-wrap gap-3">
                <button type="submit" disabled={busy} className={btnPrimary}>
                  {busy ? "Saving..." : "Save KYC Draft"}
                </button>
                {!current && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleSubmitKyc}
                    className={btnSecondary}
                  >
                    <Send size={15} />
                    Submit KYC
                  </button>
                )}
              </div>
            </form>
          </Card>

          <Card
            title={replaceId ? "Replace KYC Document" : "Upload KYC Document"}
            subtitle="Accepted files are validated and quarantined by the backend."
          >
            <form onSubmit={handleUploadDocument} className="grid gap-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
              {!replaceId && (
                <Field label="Document Type" required>
                  <select
                    value={docKind}
                    onChange={(e) => setDocKind(e.target.value)}
                    className={inputClass}
                  >
                    {DOC_KINDS.map((k) => (
                      <option key={k.value} value={k.value}>
                        {k.label}
                      </option>
                    ))}
                  </select>
                </Field>
              )}

              <Field label={replaceId ? "New Replacement File" : "Document File"} required>
                <input
                  type="file"
                  accept="image/*,.pdf"
                  onChange={(e) => setDocFile(e.target.files?.[0] || null)}
                  className={inputClass}
                />
              </Field>

              <div className="flex gap-2">
                <button type="submit" disabled={busy} className={btnPrimary}>
                  <Upload size={15} />
                  {replaceId ? "Replace" : "Upload"}
                </button>
                {replaceId && (
                  <button
                    type="button"
                    onClick={() => setReplaceId("")}
                    className={btnSecondary}
                  >
                    Cancel
                  </button>
                )}
              </div>
            </form>
          </Card>

          <Card title="Uploaded Documents" subtitle={`${documents.length} document(s)`}>
            {documents.length === 0 ? (
              <EmptyState
                title="No KYC documents uploaded yet"
                description="Upload your business proof, PAN proof, tax proof, or cancelled cheque above."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[600px] text-left text-sm">
                  <thead className="border-b border-gray-100 bg-gray-50 text-xs uppercase text-gray-500">
                    <tr>
                      <th className="px-4 py-3">Kind</th>
                      <th className="px-4 py-3">State</th>
                      <th className="px-4 py-3">Type</th>
                      <th className="px-4 py-3">Size</th>
                      <th className="px-4 py-3">Reviewed At</th>
                      <th className="px-4 py-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {documents.map((doc) => (
                      <tr key={doc.id} className="hover:bg-gray-50/70">
                        <td className="px-4 py-3 font-medium text-gray-900">
                          {String(doc.kind || "").replace(/_/g, " ")}
                        </td>
                        <td className="px-4 py-3">
                          <StatusBadge value={doc.state} />
                        </td>
                        <td className="px-4 py-3 text-gray-600">{doc.media_type}</td>
                        <td className="px-4 py-3 text-gray-600">
                          {Math.round(Number(doc.byte_size || 0) / 1024)} KB
                        </td>
                        <td className="px-4 py-3 text-gray-600">
                          {formatDate(doc.reviewed_at)}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <button
                            type="button"
                            onClick={() => setReplaceId(doc.id)}
                            className="text-xs font-semibold text-red-500 hover:underline"
                          >
                            Replace
                          </button>
                        </td>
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
