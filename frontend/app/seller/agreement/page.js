"use client";

import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, FileText } from "lucide-react";
import { apiRequest } from "../../../lib/api";
import {
  Card,
  EmptyState,
  ErrorAlert,
  LoadingState,
  PageHeader,
  StatusBadge,
  ToastBanner,
  btnPrimary,
  formatDate,
  formatError,
  useToast,
} from "../../../components/seller/SellerUI";

export default function SellerAgreementPage() {
  const { toast, showToast, clearToast } = useToast();

  const [agreement, setAgreement] = useState(null);
  const [status, setStatus] = useState(null);
  const [acceptedBox, setAcceptedBox] = useState(false);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [currentRes, statusRes] = await Promise.allSettled([
        apiRequest("vendors/agreements/current/", { method: "GET", authenticated: true }),
        apiRequest("vendors/agreements/status/", { method: "GET", authenticated: true }),
      ]);

      if (currentRes.status === "fulfilled") {
        setAgreement(currentRes.value);
      } else if (currentRes.reason?.status === 404) {
        setAgreement(null);
      } else {
        setError(formatError(currentRes.reason, "Unable to load current agreement."));
      }

      if (statusRes.status === "fulfilled") {
        setStatus(statusRes.value);
      } else if (statusRes.reason?.status !== 404) {
        setError((prev) => prev || formatError(statusRes.reason, "Unable to load agreement status."));
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleAccept = async (e) => {
    e.preventDefault();
    setError("");

    if (!agreement) {
      setError("No active agreement is available to accept.");
      return;
    }
    if (!acceptedBox) {
      setError("Please confirm that you have read and accept the seller agreement.");
      return;
    }

    setSubmitting(true);
    try {
      await apiRequest("vendors/agreements/accept/", {
        method: "POST",
        authenticated: true,
        body: {
          agreement_id: agreement.id,
          agreement_version: agreement.version,
        },
      });
      setAcceptedBox(false);
      await loadData();
      showToast("Seller agreement accepted successfully!");
    } catch (err) {
      const msg = formatError(err, "Unable to accept seller agreement.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setSubmitting(false);
    }
  };

  const isAccepted = Boolean(status?.accepted);

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <PageHeader
        title="Seller Agreement"
        subtitle="Review and accept the current Styla marketplace seller agreement."
        onRefresh={loadData}
        refreshing={loading}
      />

      <ErrorAlert message={error} onRetry={loadData} />

      {loading ? (
        <LoadingState label="Loading seller agreement..." />
      ) : !agreement ? (
        <Card>
          <EmptyState
            title="No active seller agreement published"
            description="Once the platform publishes an agreement version, it will appear here for acceptance."
          />
        </Card>
      ) : (
        <Card
          title={`Agreement Version ${agreement.version}`}
          subtitle={`Effective from ${formatDate(agreement.effective_at)}`}
          actions={<StatusBadge value={isAccepted ? "VERIFIED" : "PENDING"} />}
        >
          <div className="space-y-4 text-sm">
            <div className="flex items-start gap-3 rounded-lg bg-gray-50 p-4">
              <FileText size={20} className="mt-0.5 shrink-0 text-gray-500" />
              <div className="min-w-0 space-y-1">
                <p className="font-semibold text-gray-900">Agreement ID: {agreement.id}</p>
                <p className="break-all font-mono text-xs text-gray-500">
                  SHA Digest: {agreement.digest}
                </p>
              </div>
            </div>

            {isAccepted ? (
              <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-emerald-800">
                <CheckCircle2 size={18} />
                <span>
                  You have accepted version <strong>{status?.current_version || agreement.version}</strong>.
                </span>
              </div>
            ) : (
              <form onSubmit={handleAccept} className="space-y-4 pt-2">
                <label className="flex cursor-pointer items-start gap-2.5 text-sm text-gray-700">
                  <input
                    type="checkbox"
                    checked={acceptedBox}
                    onChange={(e) => setAcceptedBox(e.target.checked)}
                    className="mt-1 h-4 w-4 accent-red-500"
                  />
                  <span>
                    I confirm that I have reviewed Seller Agreement version{" "}
                    <strong>{agreement.version}</strong> and accept its terms and conditions.
                  </span>
                </label>

                <button type="submit" disabled={submitting} className={btnPrimary}>
                  {submitting ? "Submitting..." : "Accept Agreement"}
                </button>
              </form>
            )}
          </div>
        </Card>
      )}

      <ToastBanner toast={toast} onClose={clearToast} />
    </div>
  );
}
