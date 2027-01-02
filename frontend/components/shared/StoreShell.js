"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AlertCircle, CheckCircle2, Inbox, RefreshCw, X } from "lucide-react";
import Navbar from "../Navbar";
import Footer from "../Footer";

export const storeInput =
  "w-full rounded-xl border border-gray-200 bg-white px-3.5 py-2.5 text-sm text-[#282C3F] outline-none transition placeholder:text-gray-400 focus:border-[#FF3F6C] focus:ring-2 focus:ring-pink-100 dark:border-gray-700 dark:bg-gray-900 dark:text-white";

export const storeBtnPrimary =
  "inline-flex items-center justify-center gap-2 rounded-xl bg-[#FF3F6C] px-5 py-2.5 text-sm font-bold text-white transition hover:bg-[#e8325e] disabled:cursor-not-allowed disabled:opacity-50";

export const storeBtnSecondary =
  "inline-flex items-center justify-center gap-2 rounded-xl border border-gray-200 bg-white px-4 py-2.5 text-sm font-semibold text-[#282C3F] transition hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-gray-700 dark:bg-gray-900 dark:text-gray-200 dark:hover:bg-gray-800";

export function formatMoney(value, currency = "INR") {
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

export function formatDate(value) {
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

export function getStoreList(res) {
  const data = res?.data ?? res;
  if (Array.isArray(data)) return data;
  if (Array.isArray(data?.results)) return data.results;
  if (Array.isArray(data?.items)) return data.items;
  return [];
}

export function formatStoreError(err, fallback = "Something went wrong. Please try again.") {
  if (!err) return fallback;
  const data = err.data;
  if (data && typeof data === "object") {
    if (typeof data.detail === "string" && data.detail.trim()) return data.detail;
    const entries = Object.entries(data)
      .filter(([k]) => k !== "error_code")
      .map(([k, v]) => {
        const text = Array.isArray(v) ? v.join(" ") : typeof v === "string" ? v : "";
        return text ? (k === "non_field_errors" ? text : `${k}: ${text}`) : "";
      })
      .filter(Boolean);
    if (entries.length) return entries.join(" | ");
  }
  return err.message || fallback;
}

export function useStoreToast() {
  const [toast, setToast] = useState(null);
  const showToast = useCallback((message, type = "success") => {
    setToast({ id: Date.now(), message, type });
  }, []);
  const clearToast = useCallback(() => setToast(null), []);
  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 4000);
    return () => window.clearTimeout(timer);
  }, [toast]);
  return { toast, showToast, clearToast };
}

export function StoreStatusBadge({ value }) {
  const label = String(value || "UNKNOWN");
  const key = label.toLowerCase();
  let cls = "bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300";
  if (["approved", "processed", "delivered", "completed", "resolved", "issued"].includes(key)) {
    cls = "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300";
  } else if (["requested", "pending", "submitted", "draft"].includes(key)) {
    cls = "bg-amber-50 text-amber-700 dark:bg-amber-950/40 dark:text-amber-300";
  } else if (["open", "in_progress", "under_review", "pickup_scheduled"].includes(key)) {
    cls = "bg-blue-50 text-blue-700 dark:bg-blue-950/40 dark:text-blue-300";
  } else if (["rejected", "cancelled", "failed"].includes(key)) {
    cls = "bg-red-50 text-red-600 dark:bg-red-950/40 dark:text-red-300";
  }
  return (
    <span className={`inline-flex rounded-full px-3 py-1 text-xs font-semibold ${cls}`}>
      {label.replace(/_/g, " ")}
    </span>
  );
}

export function StoreLoading({ label = "Loading..." }) {
  return (
    <div className="rounded-2xl border border-gray-100 bg-white px-6 py-14 text-center shadow-sm dark:border-gray-800 dark:bg-gray-900">
      <div className="mx-auto h-8 w-8 animate-spin rounded-full border-4 border-pink-100 border-t-[#FF3F6C]" />
      <p className="mt-3 text-sm text-gray-500 dark:text-gray-400">{label}</p>
    </div>
  );
}

export function StoreEmpty({ title = "No records found", description, action }) {
  return (
    <div className="rounded-2xl border border-dashed border-gray-200 bg-white px-6 py-14 text-center dark:border-gray-800 dark:bg-gray-900">
      <Inbox size={30} className="mx-auto text-gray-300 dark:text-gray-600" />
      <p className="mt-3 text-sm font-semibold text-[#282C3F] dark:text-white">{title}</p>
      {description && <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function StoreError({ message, onRetry }) {
  if (!message) return null;
  return (
    <div
      role="alert"
      className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300"
    >
      <div className="flex items-start gap-2">
        <AlertCircle size={17} className="mt-0.5 shrink-0" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <button type="button" onClick={onRetry} className="text-xs font-bold underline">
          Retry
        </button>
      )}
    </div>
  );
}

export default function StoreShell({
  title,
  subtitle,
  eyebrow = "Your Styla account",
  onRefresh,
  refreshing = false,
  actions,
  toast,
  onCloseToast,
  maxWidth = "max-w-5xl",
  children,
}) {
  const router = useRouter();
  const [isDark, setIsDark] = useState(false);

  useEffect(() => {
    try {
      setIsDark(localStorage.getItem("styla_dark") === "true");
    } catch {
      setIsDark(false);
    }
  }, []);

  const toggleTheme = () => {
    setIsDark((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("styla_dark", String(next));
      } catch {
        // Ignore storage errors
      }
      return next;
    });
  };

  return (
    <div className={isDark ? "dark" : ""}>
      <div className="min-h-screen bg-[#F5F5F6] text-[#282C3F] transition-colors dark:bg-[#0B1220] dark:text-white">
        <Navbar
          cat="All"
          setCat={() => router.push("/products")}
          q=""
          setQ={() => {}}
          wishCount={0}
          bagCount={0}
          onBagClick={() => router.push("/cart")}
          onThemeToggle={toggleTheme}
          isDark={isDark}
        />

        <main className={`mx-auto ${maxWidth} px-4 py-8 sm:px-6 sm:py-10`}>
          <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
            <div>
              <p className="text-xs font-bold uppercase tracking-[0.2em] text-[#FF3F6C]">
                {eyebrow}
              </p>
              <h1 className="mt-2 text-2xl font-bold sm:text-3xl">{title}</h1>
              {subtitle && (
                <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">{subtitle}</p>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {actions}
              {onRefresh && (
                <button
                  type="button"
                  onClick={onRefresh}
                  disabled={refreshing}
                  className={storeBtnSecondary}
                >
                  <RefreshCw size={15} className={refreshing ? "animate-spin" : ""} />
                  Refresh
                </button>
              )}
            </div>
          </div>

          {children}
        </main>

        <Footer />

        {toast && (
          <div
            role="status"
            className={`fixed bottom-5 right-5 z-[100] flex max-w-sm items-start gap-3 rounded-xl border px-4 py-3 text-sm shadow-lg ${
              toast.type === "error"
                ? "border-red-200 bg-red-50 text-red-700"
                : "border-emerald-200 bg-emerald-50 text-emerald-800"
            }`}
          >
            {toast.type === "error" ? (
              <AlertCircle size={18} className="mt-0.5 shrink-0" />
            ) : (
              <CheckCircle2 size={18} className="mt-0.5 shrink-0" />
            )}
            <p className="flex-1">{toast.message}</p>
            <button
              type="button"
              onClick={onCloseToast}
              aria-label="Close notification"
              className="opacity-60 hover:opacity-100"
            >
              <X size={16} />
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
