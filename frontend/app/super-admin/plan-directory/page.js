"use client";

import { useCallback, useEffect, useState } from "react";
import { fetchPlansStub } from "../../../lib/superAdminApi";
import {
  SaCard,
  SaEmpty,
  SaError,
  SaLoading,
  SaPageHeader,
  SaPendingNotice,
  SaStatusBadge,
  formatSaError,
} from "../../../components/super-admin/SuperAdminUI";

export default function PlanDirectoryPage() {
  const [state, setState] = useState({ pending: false, results: [], endpoint: "", note: "" });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadPlans = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setState(await fetchPlansStub());
    } catch (err) {
      setError(formatSaError(err, "Unable to load plans."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadPlans();
  }, [loadPlans]);

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <SaPageHeader
        title="SaaS Plans"
        subtitle="Manage platform pricing tiers and tenant feature quotas."
        onRefresh={loadPlans}
        refreshing={loading}
      />

      {state.pending && <SaPendingNotice note={state.note} endpoint={state.endpoint} />}
      <SaError message={error} onRetry={loadPlans} />

      <SaCard title="Plans Directory">
        {loading ? (
          <SaLoading label="Loading plans..." />
        ) : state.results.length === 0 ? (
          <SaEmpty
            title="No SaaS plans available yet"
            description="Once /api/v1/platform/plans/ is implemented on the backend, plans will render here automatically."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-indigo-100 bg-indigo-50/50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Plan</th>
                  <th className="px-4 py-3">Price</th>
                  <th className="px-4 py-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {state.results.map((plan, idx) => (
                  <tr key={plan.id || idx}>
                    <td className="px-4 py-3 font-semibold">{plan.name || plan.code}</td>
                    <td className="px-4 py-3">{plan.price ?? "—"}</td>
                    <td className="px-4 py-3"><SaStatusBadge value={plan.status || "active"} /></td>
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
