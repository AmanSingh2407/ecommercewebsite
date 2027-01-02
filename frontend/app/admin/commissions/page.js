"use client";

import { useCallback, useEffect, useState } from "react";
import { Info } from "lucide-react";
import { apiRequest } from "@/lib/api";
import AdminDataTable, {
  AdminErrorBanner,
  AdminPageHeader,
  AdminStatusBadge,
  AdminToast,
  adminInput,
  extractAdminCount,
  extractAdminList,
  formatAdminDate,
  formatAdminError,
  useAdminToast,
} from "@/components/admin/AdminDataTable";

export default function AdminCommissionsPage() {
  const { toast, clearToast } = useAdminToast();

  const [vendors, setVendors] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadVendors = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({
        page: String(page),
        page_size: "20",
        ordering: "-created_at",
      });
      if (search.trim()) qs.set("search", search.trim());
      if (statusFilter) qs.set("status", statusFilter);

      const res = await apiRequest(`admin/vendors/?${qs.toString()}`, {
        method: "GET",
        authenticated: true,
      });
      setVendors(extractAdminList(res));
      setTotalCount(extractAdminCount(res));
    } catch (err) {
      setError(formatAdminError(err, "Unable to load vendor commission rates."));
    } finally {
      setLoading(false);
    }
  }, [page, search, statusFilter]);

  useEffect(() => {
    loadVendors();
  }, [loadVendors]);

  const columns = [
    {
      key: "store_name",
      label: "Vendor",
      render: (v) => (
        <div>
          <p className="font-semibold text-gray-900">{v.store_name || "Unnamed Store"}</p>
          <p className="text-xs text-gray-400">{v.slug || v.id}</p>
        </div>
      ),
    },
    { key: "status", label: "Status", render: (v) => <AdminStatusBadge value={v.status} /> },
    {
      key: "commission_rate",
      label: "Commission Rate",
      render: (v) => (
        <span className="font-semibold text-gray-900">
          {v.commission_rate != null ? `${v.commission_rate}%` : "Platform Default"}
        </span>
      ),
    },
    { key: "created_at", label: "Registered", render: (v) => formatAdminDate(v.created_at) },
  ];

  return (
    <div className="space-y-6">
      <AdminPageHeader
        title="Commission Rules"
        subtitle="Inspect current vendor commission rates assigned by the platform."
        onRefresh={loadVendors}
        refreshing={loading}
      />

      <div className="flex items-start gap-2.5 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800">
        <Info size={16} className="mt-0.5 shrink-0" />
        <p>
          Commission rates are currently read-only in the backend API (<code>commission_rate</code> is
          protected pending the commission engine rules C01–C11). Changes will appear automatically
          once the backend exposes a rule-update endpoint.
        </p>
      </div>

      <AdminErrorBanner message={error} onRetry={loadVendors} />

      <AdminDataTable
        columns={columns}
        rows={vendors}
        loading={loading}
        emptyTitle="No vendor commission records found"
        search={search}
        onSearchChange={(val) => {
          setPage(1);
          setSearch(val);
        }}
        searchPlaceholder="Search vendor name or slug..."
        filters={
          <select
            value={statusFilter}
            onChange={(e) => {
              setPage(1);
              setStatusFilter(e.target.value);
            }}
            className={`${adminInput} w-auto py-2 text-xs`}
          >
            <option value="">All Statuses</option>
            <option value="ACTIVE">Active</option>
            <option value="PENDING">Pending</option>
            <option value="SUSPENDED">Suspended</option>
          </select>
        }
        page={page}
        pageSize={20}
        totalCount={totalCount}
        onPageChange={setPage}
      />

      <AdminToast toast={toast} onClose={clearToast} />
    </div>
  );
}
