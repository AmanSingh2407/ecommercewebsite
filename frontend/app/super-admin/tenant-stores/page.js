"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { PlusCircle, Search } from "lucide-react";
import { listTenants, updateTenant } from "../../../lib/superAdminApi";
import {
  SaCard,
  SaEmpty,
  SaError,
  SaLoading,
  SaPageHeader,
  SaStatusBadge,
  SaToast,
  formatSaDate,
  formatSaError,
  saBtnDanger,
  saBtnPrimary,
  saBtnSuccess,
  saInput,
  useSaToast,
} from "../../../components/super-admin/SuperAdminUI";

export default function TenantStoresPage() {
  const { toast, showToast, clearToast } = useSaToast();
  const [tenants, setTenants] = useState([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState("");
  const [error, setError] = useState("");

  const loadTenants = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setTenants(await listTenants());
    } catch (err) {
      setError(formatSaError(err, "Unable to load tenants."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTenants();
  }, [loadTenants]);

  const filtered = useMemo(() => {
    const term = search.trim().toLowerCase();
    return tenants.filter((t) => {
      const matchTerm =
        !term ||
        t.name?.toLowerCase().includes(term) ||
        t.slug?.toLowerCase().includes(term);
      const matchStatus = !statusFilter || t.status === statusFilter;
      return matchTerm && matchStatus;
    });
  }, [tenants, search, statusFilter]);

  const changeStatus = async (tenant, nextStatus) => {
    setBusyId(tenant.id);
    try {
      await updateTenant(tenant.id, { status: nextStatus });
      showToast(`${tenant.name} is now ${nextStatus}.`);
      await loadTenants();
    } catch (err) {
      showToast(formatSaError(err, "Unable to update tenant status."), "error");
    } finally {
      setBusyId("");
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <SaPageHeader
        title="Tenant Overview"
        subtitle="Inspect all SaaS storefronts and suspend or reactivate tenants."
        onRefresh={loadTenants}
        refreshing={loading}
        actions={
          <Link href="/super-admin/create-tenant" className={saBtnPrimary}>
            <PlusCircle size={16} /> Create Tenant
          </Link>
        }
      />

      <SaError message={error} onRetry={loadTenants} />

      <SaCard
        actions={
          <div className="flex flex-wrap gap-2">
            <div className="relative">
              <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search tenants..."
                className={`${saInput} w-56 py-2 pl-9 text-xs`}
              />
            </div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className={`${saInput} w-auto py-2 text-xs`}
            >
              <option value="">All Status</option>
              <option value="active">Active</option>
              <option value="suspended">Suspended</option>
              <option value="inactive">Inactive</option>
            </select>
          </div>
        }
      >
        {loading ? (
          <SaLoading label="Loading tenants..." />
        ) : filtered.length === 0 ? (
          <SaEmpty title="No tenants match your filters" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[700px] text-left text-sm">
              <thead className="border-b border-indigo-100 bg-indigo-50/50 text-xs uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-800">
                <tr>
                  <th className="px-4 py-3">Store</th>
                  <th className="px-4 py-3">Slug</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Created</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {filtered.map((t) => (
                  <tr key={t.id}>
                    <td className="px-4 py-3 font-semibold">{t.name}</td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-500">{t.slug}</td>
                    <td className="px-4 py-3"><SaStatusBadge value={t.status} /></td>
                    <td className="px-4 py-3 text-slate-500">{formatSaDate(t.created_at)}</td>
                    <td className="px-4 py-3 text-right">
                      <div className="flex justify-end gap-2">
                        {t.status === "active" ? (
                          <button
                            type="button"
                            disabled={busyId === t.id}
                            onClick={() => changeStatus(t, "suspended")}
                            className={saBtnDanger}
                          >
                            Suspend
                          </button>
                        ) : (
                          <button
                            type="button"
                            disabled={busyId === t.id}
                            onClick={() => changeStatus(t, "active")}
                            className={saBtnSuccess}
                          >
                            Reactivate
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SaCard>

      <SaToast toast={toast} onClose={clearToast} />
    </div>
  );
}
