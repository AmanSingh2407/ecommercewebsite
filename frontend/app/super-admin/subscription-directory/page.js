"use client";

import { useCallback, useEffect, useState } from "react";
import { fetchSubscriptionsStub } from "../../../lib/superAdminApi";
import {
  SaCard,
  SaEmpty,
  SaError,
  SaLoading,
  SaPageHeader,
  SaPendingNotice,
  SaStatusBadge,
  formatSaDate,
  formatSaError,
} from "../../../components/super-admin/SuperAdminUI";

export default function SubscriptionDirectoryPage() {
  const [state, setState] = useState({ pending: false, results: [], endpoint: "", note: "" });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadSubscriptions = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setState(await fetchSubscriptionsStub());
    } catch (err) {
      setError(formatSaError(err, "Unable to load subscriptions."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSubscriptions();
  }, [loadSubscriptions]);

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <SaPageHeader
        title="Subscriptions"
        subtitle="Track active tenant plans, renewals, and billing status."
        onRefresh={loadSubscriptions}
        refreshing={loading}
      />

      {state.pending && <SaPendingNotice note={state.note} endpoint={state.endpoint} />}
      <SaError message={error} onRetry={loadSubscriptions} />

      <SaCard title="Tenant Subscriptions">
        {loading ? (
          <SaLoading label="Loading subscriptions..." />
        ) : state.results.length === 0 ? (
          <SaEmpty
            title="No subscriptions available yet"
            description="Once /api/v1/platform/subscriptions/ is implemented on the backend, tenant subscriptions will display here."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-indigo-100 bg-indigo-50/50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Tenant</th>
                  <th className="px-4 py-3">Plan</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Renews At</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {state.results.map((sub, idx) => (
                  <tr key={sub.id || idx}>
                    <td className="px-4 py-3 font-semibold">{sub.tenant_name || sub.tenant_id}</td>
                    <td className="px-4 py-3">{sub.plan_name || sub.plan_code}</td>
                    <td className="px-4 py-3"><SaStatusBadge value={sub.status || "active"} /></td>
                    <td className="px-4 py-3 text-slate-500">{formatSaDate(sub.renews_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SaCard>
    </div>
  );
}
