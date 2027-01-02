"use client";

import { useCallback, useEffect, useState } from "react";
import { Search } from "lucide-react";
import { fetchAuditEventsStub } from "../../../lib/superAdminApi";
import {
  SaCard,
  SaEmpty,
  SaError,
  SaLoading,
  SaPageHeader,
  SaPendingNotice,
  formatSaDate,
  formatSaError,
  saBtnPrimary,
  saInput,
} from "../../../components/super-admin/SuperAdminUI";

export default function AuditEventSearchPage() {
  const [search, setSearch] = useState("");
  const [action, setAction] = useState("");
  const [state, setState] = useState({ pending: false, results: [], endpoint: "", note: "" });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadLogs = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setState(await fetchAuditEventsStub({ search: search.trim(), action: action.trim() }));
    } catch (err) {
      setError(formatSaError(err, "Unable to search audit logs."));
    } finally {
      setLoading(false);
    }
  }, [search, action]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <SaPageHeader
        title="Audit Log Search"
        subtitle="Search platform security, tenant lifecycle, and administrative events."
        onRefresh={loadLogs}
        refreshing={loading}
      />

      {state.pending && <SaPendingNotice note={state.note} endpoint={state.endpoint} />}
      <SaError message={error} onRetry={loadLogs} />

      <SaCard>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            loadLogs();
          }}
          className="mb-5 flex flex-wrap gap-3"
        >
          <div className="relative min-w-[220px] flex-1">
            <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search actor, tenant, or resource..."
              className={`${saInput} pl-9`}
            />
          </div>
          <input
            value={action}
            onChange={(e) => setAction(e.target.value)}
            placeholder="Action filter (optional)"
            className={`${saInput} w-56`}
          />
          <button type="submit" disabled={loading} className={saBtnPrimary}>
            Search
          </button>
        </form>

        {loading ? (
          <SaLoading label="Searching audit logs..." />
        ) : state.results.length === 0 ? (
          <SaEmpty
            title="No audit events found"
            description="Platform audit events will appear once /api/v1/platform/audit-events/ is exposed by the backend."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-indigo-100 bg-indigo-50/50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Action</th>
                  <th className="px-4 py-3">Actor</th>
                  <th className="px-4 py-3">Target</th>
                  <th className="px-4 py-3">Time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {state.results.map((ev, idx) => (
                  <tr key={ev.id || idx}>
                    <td className="px-4 py-3 font-mono text-xs">{ev.action}</td>
                    <td className="px-4 py-3">{ev.actor || "—"}</td>
                    <td className="px-4 py-3">{ev.target || "—"}</td>
                    <td className="px-4 py-3 text-slate-500">{formatSaDate(ev.created_at)}</td>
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
