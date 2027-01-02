"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Bell, Info } from "lucide-react";
import { apiRequest } from "../../../lib/api";
import StoreShell, {
  StoreEmpty,
  StoreError,
  StoreLoading,
  formatStoreError,
  storeBtnSecondary,
  useStoreToast,
} from "../../../components/shared/StoreShell";

export default function StoreNotificationInboxPage() {
  const { toast, clearToast } = useStoreToast();
  const [status, setStatus] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadInbox = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest("notifications/", {
        method: "GET",
        authenticated: false,
      });
      setStatus(res);
    } catch (err) {
      setError(formatStoreError(err, "Unable to reach notifications service."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadInbox();
  }, [loadInbox]);

  return (
    <StoreShell
      title="Notification Inbox"
      subtitle="Order updates, shipping alerts, and account messages."
      onRefresh={loadInbox}
      refreshing={loading}
      toast={toast}
      onCloseToast={clearToast}
      actions={
        <Link href="/notification-preferences" className={storeBtnSecondary}>
          Preferences
        </Link>
      }
    >
      <StoreError message={error} onRetry={loadInbox} />

      {loading ? (
        <StoreLoading label="Checking notifications..." />
      ) : (
        <div className="space-y-4">
          <div className="flex items-start gap-2.5 rounded-xl border border-blue-100 bg-blue-50 px-4 py-3 text-xs text-blue-800 dark:border-blue-900 dark:bg-blue-950/30 dark:text-blue-200">
            <Info size={16} className="mt-0.5 shrink-0" />
            <p>
              Notifications service status: <strong>{status?.status || "ready"}</strong>. The backend
              currently exposes the health endpoint only (<code>/api/v1/notifications/</code>) pending
              <code>COM-1</code> customer inbox delivery endpoints.
            </p>
          </div>
          <StoreEmpty
            title="No notifications yet"
            description="Order, shipment, and refund alerts will appear here once customer inbox delivery is enabled."
            action={
              <Link href="/orders" className={storeBtnSecondary}>
                <Bell size={15} /> View My Orders
              </Link>
            }
          />
        </div>
      )}
    </StoreShell>
  );
}
