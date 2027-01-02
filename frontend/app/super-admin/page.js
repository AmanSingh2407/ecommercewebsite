"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Building2, Globe, Layers, PlusCircle, ShieldAlert, Activity } from "lucide-react";
import { listTenants } from "../../lib/superAdminApi";
import {
  SaCard,
  SaError,
  SaPageHeader,
  SaStatusBadge,
  formatSaDate,
  formatSaError,
  saBtnPrimary,
  saBtnSecondary,
} from "../../components/super-admin/SuperAdminUI";

export default function SuperAdminOverviewPage() {
  const [tenants, setTenants] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadData = useCallback(async () => {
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
    loadData();
  }, [loadData]);

  const activeCount = tenants.filter((t) => t.status === "active").length;
  const suspendedCount = tenants.filter((t) => t.status === "suspended").length;

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <SaPageHeader
        title="Platform Overview"
        subtitle="Manage multi-tenant stores, domains, plans, subscriptions, audit logs, and incidents."
        onRefresh={loadData}
        refreshing={loading}
        actions={
          <Link href="/super-admin/create-tenant" className={saBtnPrimary}>
            <PlusCircle size={16} /> Create Tenant
          </Link>
        }
      />

      <SaError message={error} onRetry={loadData} />

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-2xl border border-indigo-100 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Total Tenants</p>
          <p className="mt-2 text-3xl font-extrabold text-indigo-700 dark:text-indigo-400">{tenants.length}</p>
        </div>
        <div className="rounded-2xl border border-indigo-100 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Active</p>
          <p className="mt-2 text-3xl font-extrabold text-emerald-600">{activeCount}</p>
        </div>
        <div className="rounded-2xl border border-indigo-100 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Suspended</p>
          <p className="mt-2 text-3xl font-extrabold text-rose-600">{suspendedCount}</p>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { href: "/super-admin/tenant-stores", title: "Tenant Stores", desc: "Suspend or reactivate stores", icon: Building2 },
          { href: "/super-admin/domain-directory", title: "Domains & SSL", desc: "Manage custom domains", icon: Globe },
          { href: "/super-admin/plan-directory", title: "Plans & Subscriptions", desc: "SaaS billing stubs", icon: Layers },
          { href: "/super-admin/audit-event-search", title: "Audit & Incidents", desc: "Search logs & status", icon: ShieldAlert },
        ].map((item) => {
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              className="group rounded-2xl border border-indigo-100 bg-white p-5 shadow-sm transition hover:border-violet-300 hover:shadow-md dark:border-slate-800 dark:bg-slate-900"
            >
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600 group-hover:bg-violet-600 group-hover:text-white dark:bg-slate-800 dark:text-indigo-300">
                <Icon size={20} />
              </div>
              <h3 className="mt-4 font-bold text-slate-900 dark:text-white">{item.title}</h3>
              <p className="mt-1 text-xs text-slate-500">{item.desc}</p>
            </Link>
          );
        })}
      </div>

      <SaCard
        title="Recent Tenants"
        actions={
          <Link href="/super-admin/tenant-stores" className={saBtnSecondary}>
            <Activity size={15} /> View All
          </Link>
        }
      >
        {tenants.length === 0 ? (
          <p className="py-6 text-center text-sm text-slate-500">
            {loading ? "Loading tenants..." : "No tenants created yet."}
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-indigo-100 bg-indigo-50/50 text-xs uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-800">
                <tr>
                  <th className="px-4 py-3">Name</th>
                  <th className="px-4 py-3">Slug</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {tenants.slice(0, 5).map((t) => (
                  <tr key={t.id}>
                    <td className="px-4 py-3 font-semibold">{t.name}</td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-500">{t.slug}</td>
                    <td className="px-4 py-3"><SaStatusBadge value={t.status} /></td>
                    <td className="px-4 py-3 text-slate-500">{formatSaDate(t.created_at)}</td>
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
