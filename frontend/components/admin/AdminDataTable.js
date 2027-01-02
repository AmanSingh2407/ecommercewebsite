"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Inbox,
  RefreshCw,
  Search,
  X,
} from "lucide-react";

export const adminInput =
  "w-full rounded-xl border border-gray-200 bg-white px-3.5 py-2.5 text-sm text-gray-800 outline-none transition placeholder:text-gray-400 focus:border-red-400 focus:ring-2 focus:ring-red-100 disabled:bg-gray-50 disabled:text-gray-500";

export const adminBtnPrimary =
  "inline-flex items-center justify-center gap-2 rounded-xl bg-red-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-50";

export const adminBtnSecondary =
  "inline-flex items-center justify-center gap-2 rounded-xl border border-gray-200 bg-white px-4 py-2.5 text-sm font-semibold text-gray-700 transition hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50";

export const adminBtnDanger =
  "inline-flex items-center justify-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-semibold text-red-600 transition hover:bg-red-100 disabled:cursor-not-allowed disabled:opacity-50";

export const adminBtnSuccess =
  "inline-flex items-center justify-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700 transition hover:bg-emerald-100 disabled:cursor-not-allowed disabled:opacity-50";

export function extractAdminList(response) {
  const data = response?.data ?? response;
  if (Array.isArray(data)) return data;
  if (Array.isArray(data?.results)) return data.results;
  if (Array.isArray(data?.items)) return data.items;
  return [];
}

export function extractAdminCount(response) {
  const data = response?.data ?? response;
  if (typeof data?.count === "number") return data.count;
  if (typeof data?.total_count === "number") return data.total_count;
  return extractAdminList(response).length;
}

export function formatAdminMoney(value, currency = "INR") {
  const num = Number(value ?? 0);
  if (!Number.isFinite(num)) return "—";
  try {
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: currency || "INR",
      maximumFractionDigits: 2,
    }).format(num);
  } catch {
    return `${currency || "INR"} ${num.toFixed(2)}`;
  }
}

export function formatAdminDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatAdminError(err, fallback = "Something went wrong. Please try again.") {
  if (!err) return fallback;
  const data = err.data;
  if (data && typeof data === "object") {
    if (typeof data.detail === "string" && data.detail.trim()) return data.detail;
    const entries = Object.entries(data)
      .filter(([key]) => key !== "error_code")
      .map(([key, val]) => {
        const text = Array.isArray(val)
          ? val.map((v) => (typeof v === "string" ? v : JSON.stringify(v))).join(" ")
          : typeof val === "string"
            ? val
            : "";
        if (!text) return "";
        return key === "non_field_errors" ? text : `${key}: ${text}`;
      })
      .filter(Boolean);
    if (entries.length) return entries.join(" | ");
  }
  return err.message || fallback;
}

const BADGE_STYLES = {
  active: "bg-emerald-50 text-emerald-700",
  approved: "bg-emerald-50 text-emerald-700",
  verified: "bg-emerald-50 text-emerald-700",
  processed: "bg-emerald-50 text-emerald-700",
  paid: "bg-emerald-50 text-emerald-700",
  delivered: "bg-emerald-50 text-emerald-700",
  resolved: "bg-emerald-50 text-emerald-700",
  completed: "bg-emerald-50 text-emerald-700",
  clean: "bg-emerald-50 text-emerald-700",
  pending: "bg-amber-50 text-amber-700",
  requested: "bg-amber-50 text-amber-700",
  submitted: "bg-amber-50 text-amber-700",
  under_review: "bg-blue-50 text-blue-700",
  in_review: "bg-blue-50 text-blue-700",
  in_progress: "bg-blue-50 text-blue-700",
  in_transit: "bg-blue-50 text-blue-700",
  open: "bg-blue-50 text-blue-700",
  ready: "bg-blue-50 text-blue-700",
  quarantined: "bg-amber-50 text-amber-700",
  draft: "bg-gray-100 text-gray-600",
  closed: "bg-gray-100 text-gray-600",
  inactive: "bg-gray-100 text-gray-600",
  deactivated: "bg-gray-100 text-gray-600",
  rejected: "bg-red-50 text-red-600",
  failed: "bg-red-50 text-red-600",
  cancelled: "bg-red-50 text-red-600",
  suspended: "bg-red-50 text-red-600",
};

export function AdminStatusBadge({ value }) {
  const label = String(value || "UNKNOWN");
  const style = BADGE_STYLES[label.toLowerCase()] || "bg-gray-100 text-gray-600";
  return (
    <span
      className={`inline-flex whitespace-nowrap rounded-full px-3 py-1 text-xs font-semibold ${style}`}
    >
      {label.replace(/_/g, " ")}
    </span>
  );
}

export function useAdminToast() {
  const [toast, setToast] = useState(null);

  const showToast = useCallback((message, type = "success") => {
    setToast({ id: Date.now(), message, type });
  }, []);

  const clearToast = useCallback(() => setToast(null), []);

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(null), 4000);
    return () => window.clearTimeout(t);
  }, [toast]);

  return { toast, showToast, clearToast };
}

export function AdminToast({ toast, onClose }) {
  if (!toast) return null;
  const isError = toast.type === "error";
  return (
    <div
      role="status"
      className={`fixed bottom-5 right-5 z-[100] flex max-w-sm items-start gap-3 rounded-xl border px-4 py-3 text-sm shadow-lg ${
        isError
          ? "border-red-200 bg-red-50 text-red-700"
          : "border-emerald-200 bg-emerald-50 text-emerald-800"
      }`}
    >
      {isError ? (
        <AlertCircle size={18} className="mt-0.5 shrink-0" />
      ) : (
        <CheckCircle2 size={18} className="mt-0.5 shrink-0" />
      )}
      <p className="flex-1 leading-5">{toast.message}</p>
      <button
        type="button"
        onClick={onClose}
        aria-label="Close notification"
        className="opacity-60 hover:opacity-100"
      >
        <X size={16} />
      </button>
    </div>
  );
}

export function AdminPageHeader({ title, subtitle, onRefresh, refreshing = false, actions }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-gray-500">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {actions}
        {onRefresh && (
          <button
            type="button"
            onClick={onRefresh}
            disabled={refreshing}
            className={adminBtnSecondary}
          >
            <RefreshCw size={15} className={refreshing ? "animate-spin" : ""} />
            Refresh
          </button>
        )}
      </div>
    </div>
  );
}

export function AdminErrorBanner({ message, onRetry }) {
  if (!message) return null;
  return (
    <div
      role="alert"
      className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
    >
      <div className="flex items-start gap-2">
        <AlertCircle size={17} className="mt-0.5 shrink-0" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="text-xs font-bold underline hover:text-red-900"
        >
          Retry
        </button>
      )}
    </div>
  );
}

/**
 * Reusable Admin DataTable with optional search, filter controls, loading, empty state, and pagination.
 */
export default function AdminDataTable({
  columns,
  rows = [],
  loading = false,
  emptyTitle = "No records found",
  emptyDescription,
  search,
  onSearchChange,
  searchPlaceholder = "Search...",
  filters,
  page = 1,
  pageSize = 20,
  totalCount = 0,
  onPageChange,
  rowKey = (row) => row.id,
}) {
  const totalPages = Math.max(1, Math.ceil((totalCount || rows.length) / pageSize));

  return (
    <div className="overflow-hidden rounded-2xl border border-gray-100 bg-white shadow-sm">
      {(onSearchChange || filters) && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-gray-100 p-4">
          {onSearchChange && (
            <div className="relative min-w-[220px] flex-1 max-w-md">
              <Search
                size={16}
                className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-gray-400"
              />
              <input
                type="text"
                value={search ?? ""}
                onChange={(e) => onSearchChange(e.target.value)}
                placeholder={searchPlaceholder}
                className={`${adminInput} pl-10`}
              />
            </div>
          )}
          {filters && <div className="flex flex-wrap items-center gap-2">{filters}</div>}
        </div>
      )}

      {loading ? (
        <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
          <div className="h-8 w-8 animate-spin rounded-full border-4 border-red-100 border-t-red-600" />
          <p className="mt-3 text-sm text-gray-500">Loading records...</p>
        </div>
      ) : rows.length === 0 ? (
        <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
          <Inbox size={30} className="text-gray-300" />
          <p className="mt-3 text-sm font-semibold text-gray-700">{emptyTitle}</p>
          {emptyDescription && (
            <p className="mt-1 max-w-md text-xs text-gray-500">{emptyDescription}</p>
          )}
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] text-left text-sm">
            <thead className="border-b border-gray-100 bg-gray-50 text-xs font-semibold uppercase tracking-wide text-gray-500">
              <tr>
                {columns.map((col) => (
                  <th
                    key={col.key}
                    className={`px-4 py-3.5 ${col.align === "right" ? "text-right" : ""}`}
                  >
                    {col.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {rows.map((row, idx) => (
                <tr key={rowKey(row, idx)} className="transition hover:bg-gray-50/70">
                  {columns.map((col) => (
                    <td
                      key={col.key}
                      className={`px-4 py-3.5 text-gray-700 ${
                        col.align === "right" ? "text-right" : ""
                      }`}
                    >
                      {col.render ? col.render(row) : row[col.key] ?? "—"}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {onPageChange && (totalCount > pageSize || page > 1) && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-gray-100 px-4 py-3 text-xs text-gray-500">
          <span>
            Page <strong>{page}</strong> of <strong>{totalPages}</strong> ({totalCount} total)
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1 || loading}
              onClick={() => onPageChange(page - 1)}
              className="inline-flex items-center gap-1 rounded-lg border border-gray-200 px-3 py-1.5 font-semibold text-gray-700 hover:bg-gray-50 disabled:opacity-40"
            >
              <ChevronLeft size={14} /> Prev
            </button>
            <button
              type="button"
              disabled={page >= totalPages || loading}
              onClick={() => onPageChange(page + 1)}
              className="inline-flex items-center gap-1 rounded-lg border border-gray-200 px-3 py-1.5 font-semibold text-gray-700 hover:bg-gray-50 disabled:opacity-40"
            >
              Next <ChevronRight size={14} />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
