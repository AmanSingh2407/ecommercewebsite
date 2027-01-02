"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { apiRequest } from "../../../lib/api";
import {
  Card,
  EmptyState,
  ErrorAlert,
  LoadingState,
  PageHeader,
  StatusBadge,
  btnPrimary,
  extractList,
  formatDate,
} from "../../../components/seller/SellerUI";

export default function KycStatusPage() {
  const [statusData, setStatusData] = useState(null);
  const [progress, setProgress] = useState(null);
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [statusRes, progressRes, historyRes] = await Promise.allSettled([
        apiRequest("vendors/kyc/status/", { method: "GET", authenticated: true }),
        apiRequest("vendors/onboarding-progress/", { method: "GET", authenticated: true }),
        apiRequest("vendors/kyc/history/", { method: "GET", authenticated: true }),
      ]);

      if (statusRes.status === "fulfilled") setStatusData(statusRes.value);
      if (progressRes.status === "fulfilled") setProgress(progressRes.value);
      if (historyRes.status === "fulfilled") setHistory(extractList(historyRes.value));

      if (
        statusRes.status === "rejected" &&
        statusRes.reason?.status !== 404 &&
        progressRes.status === "rejected"
      ) {
        setError("Unable to load KYC status.");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <PageHeader
        title="KYC Status"
        subtitle="Track your onboarding checklist and KYC review history."
        onRefresh={loadData}
        refreshing={loading}
        actions={
          <Link href="/seller/onboarding-kyc" className={btnPrimary}>
            Manage KYC
          </Link>
        }
      />

      <ErrorAlert message={error} onRetry={loadData} />

      {loading ? (
        <LoadingState label="Loading KYC status..." />
      ) : (
        <>
          <Card title="Current Status">
            {!statusData ? (
              <EmptyState
                title="No KYC record found"
                description="Save and submit your KYC draft to start verification."
              />
            ) : (
              <div className="grid gap-4 text-sm sm:grid-cols-4">
                <div>
                  <p className="text-xs text-gray-400">Revision</p>
                  <p className="mt-1 font-semibold">#{statusData.revision}</p>
                </div>
                <div>
                  <p className="text-xs text-gray-400">State</p>
                  <div className="mt-1">
                    <StatusBadge value={statusData.state} />
                  </div>
                </div>
                <div>
                  <p className="text-xs text-gray-400">Identity Check</p>
                  <div className="mt-1">
                    <StatusBadge value={statusData.identity_check} />
                  </div>
                </div>
                <div>
                  <p className="text-xs text-gray-400">Submitted</p>
                  <p className="mt-1 text-gray-700">{formatDate(statusData.submitted_at)}</p>
                </div>
              </div>
            )}
          </Card>

          {progress && (
            <Card
              title="Onboarding Progress"
              subtitle={`${progress.completed_steps}/${progress.total_steps} steps completed (${progress.percent_complete}%)`}
            >
              <div className="h-2.5 w-full overflow-hidden rounded-full bg-gray-100">
                <div
                  className="h-full rounded-full bg-red-500 transition-all"
                  style={{ width: `${Math.min(100, Number(progress.percent_complete || 0))}%` }}
                />
              </div>
              {Array.isArray(progress.missing_requirements) &&
                progress.missing_requirements.length > 0 && (
                  <ul className="mt-4 list-disc space-y-1 pl-5 text-xs text-gray-600">
                    {progress.missing_requirements.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                )}
            </Card>
          )}

          <Card title="Review History">
            {history.length === 0 ? (
              <EmptyState title="No history entries yet" />
            ) : (
              <div className="divide-y divide-gray-100 text-sm">
                {history.map((row, idx) => (
                  <div key={row.id || idx} className="flex flex-wrap items-center justify-between gap-2 py-3">
                    <div className="flex items-center gap-2">
                      <StatusBadge value={row.state || row.new_status} />
                      <span className="text-gray-600">
                        {row.reason || row.identity_check || `Revision #${row.revision ?? idx + 1}`}
                      </span>
                    </div>
                    <span className="text-xs text-gray-400">
                      {formatDate(row.created_at || row.submitted_at)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
