"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Inbox, Info, RefreshCw, X } from "lucide-react";

export const saInput =
  "w-full rounded-xl border border-indigo-100 bg-white px-3.5 py-2.5 text-sm text-slate-900 outline-none transition placeholder:text-slate-400 focus:border-violet-500 focus:ring-2 focus:ring-violet-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100";

export const saBtnPrimary =
  "inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm shadow-indigo-200 transition hover:from-indigo-700 hover:to-violet-700 disabled:cursor-not-allowed disabled:opacity-50 dark:shadow-none";

export const saBtnSecondary =
  "inline-flex items-center justify-center gap-2 rounded-xl border border-indigo-200 bg-white px-4 py-2.5 text-sm font-semibold text-indigo-700 transition hover:bg-indigo-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-indigo-300 dark:hover:bg-slate-800";

export const saBtnDanger =
  "inline-flex items-center justify-center gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-600 transition hover:bg-rose-100 disabled:opacity-50";

export const saBtnSuccess =
  "inline-flex items-center justify-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700 transition hover:bg-emerald-100 disabled:opacity-50";

export function formatSaDate(value) {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatSaError(err, fallback = "Something went wrong.") {
  if (!err) return fallback;
  const data = err.data;
  if (data && typeof data === "object") {
    if (typeof data.detail === "string") return data.detail;
    const entries = Object.entries(data)
      .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(" ") : v}`)
      .filter(Boolean);
    if (entries.length) return entries.join(" | ");
  }
  return err.message || fallback;
}

export function useSaToast() {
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

export function SaToast({ toast, onClose }) {
  if (!toast) return null;
  const isError = toast.type === "error";
  return (
    <div
      role="status"
      className={`fixed bottom-5 right-5 z-[100] flex max-w-sm items-start gap-3 rounded-xl border px-4 py-3 text-sm shadow-lg ${
        isError
          ? "border-rose-200 bg-rose-50 text-rose-700"
          : "border-indigo-200 bg-indigo-50 text-indigo-800"
      }`}
    >
      {isError ? <AlertCircle size={18} className="mt-0.5 shrink-0" /> : <CheckCircle2 size={18} className="mt-0.5 shrink-0" />}
      <p className="flex-1">{toast.message}</p>
      <button type="button" onClick={onClose} aria-label="Dismiss"><X size={16} /></button>
    </div>
  );
}

export function SaPageHeader({ title, subtitle, onRefresh, refreshing = false, actions }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div>
        <p className="text-[11px] font-bold uppercase tracking-[0.2em] text-indigo-600 dark:text-indigo-400">
          MindManthan Platform
        </p>
        <h1 className="mt-1 text-2xl font-extrabold text-slate-900 dark:text-white">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {actions}
        {onRefresh && (
          <button type="button" onClick={onRefresh} disabled={refreshing} className={saBtnSecondary}>
            <RefreshCw size={15} className={refreshing ? "animate-spin" : ""} /> Refresh
          </button>
        )}
      </div>
    </div>
  );
}

export function SaCard({ title, subtitle, actions, children }) {
  return (
    <section className="rounded-2xl border border-indigo-100/80 bg-white p-5 shadow-sm sm:p-6 dark:border-slate-800 dark:bg-slate-900">
      {(title || actions) && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            {title && <h2 className="text-base font-bold text-slate-900 dark:text-white">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{subtitle}</p>}
          </div>
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

export function SaStatusBadge({ value }) {
  const label = String(value || "UNKNOWN");
  const k = label.toLowerCase();
  let cls = "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300";
  if (["active", "verified", "resolved", "operational"].includes(k)) {
    cls = "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300";
  } else if (["pending", "unverified", "investigating"].includes(k)) {
    cls = "bg-amber-50 text-amber-700 dark:bg-amber-950/40 dark:text-amber-300";
  } else if (["suspended", "critical", "inactive", "outage"].includes(k)) {
    cls = "bg-rose-50 text-rose-600 dark:bg-rose-950/40 dark:text-rose-300";
  }
  return (
    <span className={`inline-flex rounded-full px-3 py-1 text-xs font-semibold uppercase tracking-wide ${cls}`}>
      {label}
    </span>
  );
}

export function SaPendingNotice({ note, endpoint }) {
  return (
    <div className="mb-5 flex items-start gap-2.5 rounded-xl border border-violet-200 bg-violet-50 px-4 py-3 text-xs text-violet-800 dark:border-violet-900 dark:bg-violet-950/30 dark:text-violet-200">
      <Info size={16} className="mt-0.5 shrink-0" />
      <p>
        <strong>Typed API Stub:</strong> {note}{" "}
        {endpoint && <code className="rounded bg-white/70 px-1.5 py-0.5 dark:bg-slate-900">{endpoint}</code>}
      </p>
    </div>
  );
}

export function SaError({ message, onRetry }) {
  if (!message) return null;
  return (
    <div role="alert" className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
      <div className="flex items-start gap-2">
        <AlertCircle size={17} className="mt-0.5 shrink-0" />
        <span>{message}</span>
      </div>
      {onRetry && <button type="button" onClick={onRetry} className="text-xs font-bold underline">Retry</button>}
    </div>
  );
}

export function SaLoading({ label = "Loading..." }) {
  return (
    <div className="rounded-2xl border border-indigo-100 bg-white px-6 py-14 text-center shadow-sm dark:border-slate-800 dark:bg-slate-900">
      <div className="mx-auto h-8 w-8 animate-spin rounded-full border-4 border-indigo-100 border-t-violet-600" />
      <p className="mt-3 text-sm text-slate-500">{label}</p>
    </div>
  );
}

export function SaEmpty({ title = "No records found", description }) {
  return (
    <div className="rounded-2xl border border-dashed border-indigo-200 bg-indigo-50/30 px-6 py-12 text-center dark:border-slate-700 dark:bg-slate-900/50">
      <Inbox size={28} className="mx-auto text-indigo-300" />
      <p className="mt-3 text-sm font-semibold text-slate-700 dark:text-slate-200">{title}</p>
      {description && <p className="mt-1 text-xs text-slate-500">{description}</p>}
    </div>
  );
}
