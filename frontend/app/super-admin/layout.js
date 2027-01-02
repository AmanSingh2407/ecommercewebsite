"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import PanelAuthGuard from "../../components/shared/PanelAuthGuard";
import {
  Activity,
  Building2,
  CreditCard,
  Globe,
  Layers,
  LayoutDashboard,
  PlusCircle,
  ShieldAlert,
} from "lucide-react";

const NAV_ITEMS = [
  { href: "/super-admin", label: "Overview", icon: LayoutDashboard, exact: true },
  { href: "/super-admin/create-tenant", label: "Create Tenant", icon: PlusCircle },
  { href: "/super-admin/tenant-stores", label: "Tenant Stores", icon: Building2 },
  { href: "/super-admin/domain-directory", label: "Domains & SSL", icon: Globe },
  { href: "/super-admin/plan-directory", label: "Plans", icon: Layers },
  { href: "/super-admin/subscription-directory", label: "Subscriptions", icon: CreditCard },
  { href: "/super-admin/audit-event-search", label: "Audit Log", icon: Activity },
  { href: "/super-admin/operations/incident-list", label: "Incidents", icon: ShieldAlert },
];

export default function SuperAdminLayout({ children }) {
  const pathname = usePathname();

  return (
    <PanelAuthGuard area="super-admin">
    <div className="flex h-dvh flex-col overflow-hidden bg-slate-50 text-slate-900 md:flex-row dark:bg-slate-950 dark:text-slate-100">
      <aside className="flex shrink-0 flex-col border-b border-indigo-100 bg-white md:w-64 md:border-b-0 md:border-r dark:border-slate-800 dark:bg-slate-900">
        <div className="border-b border-indigo-100 px-5 py-4 dark:border-slate-800">
          <Link href="/super-admin" className="block">
            <span className="bg-gradient-to-r from-indigo-600 to-violet-600 bg-clip-text text-xl font-black tracking-tight text-transparent">
              MindManthan
            </span>
            <span className="block text-[10px] font-bold uppercase tracking-[0.2em] text-slate-400">
              Super Admin SaaS
            </span>
          </Link>
        </div>

        <nav className="flex gap-1 overflow-x-auto p-3 md:flex-1 md:flex-col md:overflow-y-auto">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = item.exact
              ? pathname === item.href
              : pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex shrink-0 items-center gap-2.5 rounded-xl px-3 py-2.5 text-sm font-medium transition ${
                  active
                    ? "bg-gradient-to-r from-indigo-600 to-violet-600 text-white shadow-sm shadow-indigo-200 dark:shadow-none"
                    : "text-slate-600 hover:bg-indigo-50 hover:text-indigo-700 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-indigo-300"
                }`}
              >
                <Icon size={17} className="shrink-0" />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="hidden border-t border-indigo-100 p-4 text-xs text-slate-400 md:block dark:border-slate-800">
          <Link href="/admin" className="font-semibold text-indigo-600 hover:underline dark:text-indigo-400">
            ← Switch to Store Admin
          </Link>
        </div>
      </aside>

      <div className="min-h-0 flex-1 overflow-y-auto p-5 sm:p-8">{children}</div>
    </div>
    </PanelAuthGuard>
  );
}
