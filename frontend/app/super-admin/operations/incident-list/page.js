"use client";

import { useCallback, useEffect, useState } from "react";
import { fetchIncidentsStub } from "../../../../lib/superAdminApi";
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
  saInput,
} from "../../../../components/super-admin/SuperAdminUI";

export default function PlatformIncidentsPage() {
  const [statusFilter, setStatusFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [state, setState] = useState({ pending: false, results: [], endpoint: "", note: "" });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadIncidents = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setState(await fetchIncidentsStub({ status: statusFilter, severity: severityFilter }));
    } catch (err) {
      setError(formatSaError(err, "Unable to load incidents."));
    } finally {
      setLoading(false);
    }
  }, [statusFilter, severityFilter]);

  useEffect(() => {
    loadIncidents();
  }, [loadIncidents]);

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <SaPageHeader
        title="Platform Incidents"
        subtitle="Monitor platform outages, degraded services, and incident resolution timelines."
        onRefresh={loadIncidents}
        refreshing={loading}
        actions={
          <>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className={`${saInput} w-auto py-2 text-xs`}
            >
              <option value="">All Status</option>
              <option value="investigating">Investigating</option>
              <option value="resolved">Resolved</option>
            </select>
            <select
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value)}
              className={`${saInput} w-auto py-2 text-xs`}
            >
              <option value="">All Severity</option>
              <option value="critical">Critical</option>
              <option value="major">Major</option>
              <option value="minor">Minor</option>
            </select>
          </>
        }
      />

      {state.pending && <SaPendingNotice note={state.note} endpoint={state.endpoint} />}
      <SaError message={error} onRetry={loadIncidents} />

      <SaCard title="Incident Overview">
        {loading ? (
          <SaLoading label="Loading incidents..." />
        ) : state.results.length === 0 ? (
          <SaEmpty
            title="No active platform incidents"
            description="Incident records will populate here once /api/v1/platform/incidents/ is live."
          />
        ) : (
          <div className="space-y-3">
            {state.results.map((inc, idx) => (
              <div key={inc.id || idx} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-indigo-100 p-4 text-sm">
                <div>
                  <p className="font-semibold">{inc.title}</p>
                  <p className="text-xs text-slate-500">{formatSaDate(inc.created_at)}</p>
                </div>
                <div className="flex items-center gap-2">
                  <SaStatusBadge value={inc.severity || "minor"} />
                  <SaStatusBadge value={inc.status || "investigating"} />
                </div>
              </div>
            ))}
          </div>
        )}
      </SaCard>
    </div>
  );
}
