"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Info } from "lucide-react";
import { apiRequest } from "../../../lib/api";
import StoreShell, {
  StoreError,
  StoreLoading,
  formatStoreError,
  storeBtnSecondary,
  useStoreToast,
} from "../../../components/shared/StoreShell";

const CHANNELS = [
  { key: "email", label: "Email Alerts", desc: "Order confirmations, invoices, and delivery updates." },
  { key: "sms", label: "SMS Alerts", desc: "OTP codes and urgent shipment status alerts." },
  { key: "whatsapp", label: "WhatsApp Updates", desc: "Optional order tracking updates on WhatsApp." },
];

export default function NotificationPreferencesPage() {
  const { toast, clearToast } = useStoreToast();
  const [serviceStatus, setServiceStatus] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadStatus = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest("notifications/", {
        method: "GET",
        authenticated: false,
      });
      setServiceStatus(res);
    } catch (err) {
      setError(formatStoreError(err, "Unable to load notifications service status."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadStatus();
  }, [loadStatus]);

  return (
    <StoreShell
      title="Notification Preferences"
      subtitle="Manage how Styla sends order, security, and promotional alerts."
      maxWidth="max-w-3xl"
      onRefresh={loadStatus}
      refreshing={loading}
      toast={toast}
      onCloseToast={clearToast}
      actions={
        <Link href="/store-notification-inbox" className={storeBtnSecondary}>
          View Inbox
        </Link>
      }
    >
      <StoreError message={error} onRetry={loadStatus} />

      {loading ? (
        <StoreLoading label="Checking notification service..." />
      ) : (
        <div className="space-y-4">
          <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
            <Info size={16} className="mt-0.5 shrink-0" />
            <p>
              Notifications module status: <strong>{serviceStatus?.status || "ready"}</strong>.
              Customer notification preference write APIs are pending backend <code>COM-1</code>{" "}
              provider setup. Sellers can manage preferences in{" "}
              <Link href="/seller/settings/notifications" className="font-bold underline">
                Seller Notification Settings
              </Link>
              .
            </p>
          </div>

          <section className="divide-y divide-gray-100 rounded-2xl border border-gray-100 bg-white shadow-sm dark:divide-gray-800 dark:border-gray-800 dark:bg-gray-900">
            {CHANNELS.map((ch) => (
              <div key={ch.key} className="flex items-center justify-between gap-4 p-5">
                <div>
                  <p className="text-sm font-semibold">{ch.label}</p>
                  <p className="mt-0.5 text-xs text-gray-500">{ch.desc}</p>
                </div>
                <span className="rounded-full bg-gray-100 px-3 py-1 text-[11px] font-semibold text-gray-500 dark:bg-gray-800 dark:text-gray-400">
                  Read-only (pending API)
                </span>
              </div>
            ))}
          </section>
        </div>
      )}
    </StoreShell>
  );
}
