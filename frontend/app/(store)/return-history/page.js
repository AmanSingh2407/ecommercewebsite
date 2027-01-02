"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiRequest } from "../../../lib/api";
import StoreShell, {
  StoreEmpty,
  StoreError,
  StoreLoading,
  StoreStatusBadge,
  formatDate,
  formatStoreError,
  getStoreList,
  storeBtnPrimary,
  storeBtnSecondary,
  useStoreToast,
} from "../../../components/shared/StoreShell";

export default function ReturnHistoryPage() {
  const router = useRouter();
  const { toast, clearToast } = useStoreToast();
  const [returnsList, setReturnsList] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadReturns = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest("orders/marketplace/returns/?page=1&page_size=50", {
        method: "GET",
        authenticated: true,
      });
      setReturnsList(getStoreList(res));
    } catch (err) {
      if (err?.status === 401) {
        router.replace("/login?redirect=/return-history");
        return;
      }
      setError(formatStoreError(err, "Unable to load return history."));
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    loadReturns();
  }, [loadReturns]);

  return (
    <StoreShell
      title="Return History"
      subtitle="Track your return and replacement requests."
      onRefresh={loadReturns}
      refreshing={loading}
      toast={toast}
      onCloseToast={clearToast}
      actions={
        <Link href="/return-or-replacement-request" className={storeBtnPrimary}>
          New Return Request
        </Link>
      }
    >
      <StoreError message={error} onRetry={loadReturns} />

      {loading ? (
        <StoreLoading label="Loading returns..." />
      ) : returnsList.length === 0 ? (
        <StoreEmpty
          title="No return requests yet"
          description="You haven't submitted any return or replacement requests."
        />
      ) : (
        <div className="space-y-4">
          {returnsList.map((row) => (
            <article
              key={row.id}
              className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-gray-100 bg-white p-5 shadow-sm dark:border-gray-800 dark:bg-gray-900"
            >
              <div>
                <p className="text-sm font-bold">{row.reference || row.id}</p>
                <p className="mt-1 text-xs text-gray-500">
                  Requested {formatDate(row.requested_at || row.created_at)}
                </p>
              </div>
              <div className="flex items-center gap-3">
                <StoreStatusBadge value={row.status} />
                <Link
                  href={`/return-detail/${encodeURIComponent(row.id)}`}
                  className={storeBtnSecondary}
                >
                  View Details
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}
    </StoreShell>
  );
}
