"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Store } from "lucide-react";
import { apiRequest } from "../../../lib/api";
import {
  Card,
  ErrorAlert,
  Field,
  LoadingState,
  PageHeader,
  StatusBadge,
  ToastBanner,
  btnPrimary,
  btnSecondary,
  formatDate,
  formatError,
  inputClass,
  useToast,
} from "../../../components/seller/SellerUI";

export default function SellerRegistrationPage() {
  const { toast, showToast, clearToast } = useToast();

  const [vendor, setVendor] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const [storeName, setStoreName] = useState("");
  const [slug, setSlug] = useState("");

  const loadExisting = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const profile = await apiRequest("vendors/me/", {
        method: "GET",
        authenticated: true,
      });
      setVendor(profile || null);
    } catch (err) {
      if (err?.status === 403 || err?.status === 404) {
        setVendor(null);
      } else {
        setError(formatError(err, "Unable to check seller registration status."));
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadExisting();
  }, [loadExisting]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");

    const trimmedName = storeName.trim();
    const trimmedSlug = slug.trim();

    if (!trimmedName) {
      setError("Store name is required.");
      return;
    }

    const body = {
      store_name: trimmedName,
      idempotency_key: crypto.randomUUID(),
    };
    if (trimmedSlug) {
      body.slug = trimmedSlug;
    }

    setSubmitting(true);
    try {
      const res = await apiRequest("vendors/register/", {
        method: "POST",
        authenticated: true,
        body,
      });
      const created = res?.vendor || res;
      setVendor(created);
      setStoreName("");
      setSlug("");
      showToast(
        res?.was_duplicate
          ? "Existing seller registration loaded."
          : "Seller account registered successfully!"
      );
    } catch (err) {
      const msg = formatError(err, "Unable to register seller account.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader
        title="Seller Registration"
        subtitle="Create your Styla seller account to start onboarding and listing products."
        onRefresh={loadExisting}
        refreshing={loading}
      />

      <ErrorAlert message={error} onRetry={loadExisting} />

      {loading ? (
        <LoadingState label="Checking registration status..." />
      ) : vendor ? (
        <Card
          title="Seller Account Registered"
          subtitle="You already have a vendor profile linked to your account."
        >
          <div className="grid gap-4 text-sm sm:grid-cols-2">
            <div>
              <p className="text-xs text-gray-400">Store Name</p>
              <p className="mt-1 font-semibold text-gray-900">
                {vendor.store_name || "—"}
              </p>
            </div>
            <div>
              <p className="text-xs text-gray-400">Slug</p>
              <p className="mt-1 font-semibold text-gray-900">
                {vendor.slug || "—"}
              </p>
            </div>
            <div>
              <p className="text-xs text-gray-400">Status</p>
              <div className="mt-1">
                <StatusBadge value={vendor.status} />
              </div>
            </div>
            <div>
              <p className="text-xs text-gray-400">Created At</p>
              <p className="mt-1 text-gray-700">{formatDate(vendor.created_at)}</p>
            </div>
          </div>

          <div className="mt-6 flex flex-wrap gap-3">
            <Link href="/seller/onboarding-kyc" className={btnPrimary}>
              Continue to KYC
            </Link>
            <Link href="/seller/agreement" className={btnSecondary}>
              Seller Agreement
            </Link>
            <Link href="/seller/bank-details" className={btnSecondary}>
              Bank Details
            </Link>
          </div>
        </Card>
      ) : (
        <Card
          title="Register Your Store"
          subtitle="Submit your store details. Commission and status are assigned by the platform."
        >
          <form onSubmit={handleSubmit} className="space-y-4">
            <Field label="Store Name" required>
              <input
                type="text"
                required
                maxLength={150}
                value={storeName}
                onChange={(e) => setStoreName(e.target.value)}
                placeholder="e.g. Urban Threads Studio"
                className={inputClass}
              />
            </Field>

            <Field
              label="Store Slug"
              hint="Optional URL-friendly identifier (max 160 characters)."
            >
              <input
                type="text"
                maxLength={160}
                value={slug}
                onChange={(e) => setSlug(e.target.value)}
                placeholder="e.g. urban-threads-studio"
                className={inputClass}
              />
            </Field>

            <button type="submit" disabled={submitting} className={btnPrimary}>
              <Store size={16} />
              {submitting ? "Registering..." : "Register Seller Account"}
            </button>
          </form>
        </Card>
      )}

      <ToastBanner toast={toast} onClose={clearToast} />
    </div>
  );
}
