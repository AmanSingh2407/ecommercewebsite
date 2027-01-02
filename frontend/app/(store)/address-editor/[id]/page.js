"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Trash2 } from "lucide-react";
import { apiRequest } from "../../../../lib/api";
import StoreShell, {
  StoreError,
  StoreLoading,
  formatStoreError,
  storeBtnPrimary,
  storeBtnSecondary,
  storeInput,
  useStoreToast,
} from "../../../../components/shared/StoreShell";

const emptyForm = {
  address_type: "SHIPPING",
  full_name: "",
  phone: "",
  address_line_1: "",
  address_line_2: "",
  landmark: "",
  city: "",
  state: "",
  postal_code: "",
  country: "India",
  is_default: false,
};

export default function AddressEditorPage() {
  const params = useParams();
  const router = useRouter();
  const rawId = params?.id ? String(params.id) : "new";
  const isNew = rawId === "new";
  const { toast, showToast, clearToast } = useStoreToast();

  const [form, setForm] = useState(emptyForm);
  const [loading, setLoading] = useState(!isNew);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const loadAddress = useCallback(async () => {
    if (isNew) return;
    setLoading(true);
    setError("");
    try {
      const data = await apiRequest(`accounts/addresses/${encodeURIComponent(rawId)}/`, {
        method: "GET",
        authenticated: true,
      });
      setForm({
        address_type: data.address_type || "SHIPPING",
        full_name: data.full_name || "",
        phone: data.phone || "",
        address_line_1: data.address_line_1 || "",
        address_line_2: data.address_line_2 || "",
        landmark: data.landmark || "",
        city: data.city || "",
        state: data.state || "",
        postal_code: data.postal_code || "",
        country: data.country || "India",
        is_default: Boolean(data.is_default),
      });
    } catch (err) {
      if (err?.status === 401) {
        router.replace(`/login?redirect=/address-editor/${encodeURIComponent(rawId)}`);
        return;
      }
      setError(formatStoreError(err, "Unable to load address."));
    } finally {
      setLoading(false);
    }
  }, [isNew, rawId, router]);

  useEffect(() => {
    loadAddress();
  }, [loadAddress]);

  const handleSave = async (e) => {
    e.preventDefault();
    setError("");

    const payload = {
      address_type: form.address_type,
      full_name: form.full_name.trim(),
      phone: form.phone.trim(),
      address_line_1: form.address_line_1.trim(),
      address_line_2: form.address_line_2.trim(),
      landmark: form.landmark.trim(),
      city: form.city.trim(),
      state: form.state.trim(),
      postal_code: form.postal_code.trim(),
      country: form.country.trim() || "India",
      is_default: Boolean(form.is_default),
    };

    if (!payload.full_name || !payload.phone || !payload.address_line_1 || !payload.city || !payload.state || !payload.postal_code) {
      setError("Please fill in all required fields.");
      return;
    }

    setSaving(true);
    try {
      if (isNew) {
        await apiRequest("accounts/addresses/", {
          method: "POST",
          authenticated: true,
          body: payload,
        });
      } else {
        await apiRequest(`accounts/addresses/${encodeURIComponent(rawId)}/`, {
          method: "PATCH",
          authenticated: true,
          body: payload,
        });
      }
      showToast(isNew ? "Address added successfully!" : "Address updated successfully!");
      router.push("/profile");
    } catch (err) {
      const msg = formatStoreError(err, "Unable to save address.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (isNew || !window.confirm("Delete this address?")) return;
    setSaving(true);
    try {
      await apiRequest(`accounts/addresses/${encodeURIComponent(rawId)}/`, {
        method: "DELETE",
        authenticated: true,
      });
      showToast("Address deleted.");
      router.push("/profile");
    } catch (err) {
      showToast(formatStoreError(err, "Unable to delete address."), "error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <StoreShell
      title={isNew ? "Add New Address" : "Edit Address"}
      subtitle="Saved directly to your Styla account address book."
      maxWidth="max-w-3xl"
      toast={toast}
      onCloseToast={clearToast}
      actions={
        <Link href="/profile" className={storeBtnSecondary}>
          ← Back to Profile
        </Link>
      }
    >
      <StoreError message={error} onRetry={loadAddress} />

      {loading ? (
        <StoreLoading label="Loading address..." />
      ) : (
        <form
          onSubmit={handleSave}
          className="space-y-4 rounded-2xl border border-gray-100 bg-white p-6 shadow-sm dark:border-gray-800 dark:bg-gray-900"
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-gray-500">Address Type</label>
              <select
                value={form.address_type}
                onChange={(e) => setForm({ ...form, address_type: e.target.value })}
                className={storeInput}
              >
                <option value="SHIPPING">Shipping</option>
                <option value="BILLING">Billing</option>
              </select>
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-gray-500">Full Name *</label>
              <input
                required
                value={form.full_name}
                onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                className={storeInput}
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-gray-500">Phone *</label>
              <input
                required
                value={form.phone}
                onChange={(e) => setForm({ ...form, phone: e.target.value })}
                className={storeInput}
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-gray-500">Postal / PIN Code *</label>
              <input
                required
                value={form.postal_code}
                onChange={(e) => setForm({ ...form, postal_code: e.target.value })}
                className={storeInput}
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-gray-500">Address Line 1 *</label>
              <input
                required
                value={form.address_line_1}
                onChange={(e) => setForm({ ...form, address_line_1: e.target.value })}
                className={storeInput}
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-gray-500">Address Line 2</label>
              <input
                value={form.address_line_2}
                onChange={(e) => setForm({ ...form, address_line_2: e.target.value })}
                className={storeInput}
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-gray-500">Landmark</label>
              <input
                value={form.landmark}
                onChange={(e) => setForm({ ...form, landmark: e.target.value })}
                className={storeInput}
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-gray-500">City *</label>
              <input
                required
                value={form.city}
                onChange={(e) => setForm({ ...form, city: e.target.value })}
                className={storeInput}
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-gray-500">State *</label>
              <input
                required
                value={form.state}
                onChange={(e) => setForm({ ...form, state: e.target.value })}
                className={storeInput}
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-gray-500">Country *</label>
              <input
                required
                value={form.country}
                onChange={(e) => setForm({ ...form, country: e.target.value })}
                className={storeInput}
              />
            </div>
          </div>

          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={form.is_default}
              onChange={(e) => setForm({ ...form, is_default: e.target.checked })}
              className="h-4 w-4 accent-[#FF3F6C]"
            />
            Set as default address
          </label>

          <div className="flex flex-wrap items-center gap-3 pt-2">
            <button type="submit" disabled={saving} className={storeBtnPrimary}>
              {saving ? "Saving..." : isNew ? "Save Address" : "Update Address"}
            </button>
            {!isNew && (
              <button
                type="button"
                disabled={saving}
                onClick={handleDelete}
                className="inline-flex items-center gap-1.5 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm font-semibold text-red-600 hover:bg-red-100"
              >
                <Trash2 size={15} /> Delete
              </button>
            )}
          </div>
        </form>
      )}
    </StoreShell>
  );
}
