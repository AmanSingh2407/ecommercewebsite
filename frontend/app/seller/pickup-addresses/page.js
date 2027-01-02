"use client";

import { useCallback, useEffect, useState } from "react";
import { MapPin, Plus } from "lucide-react";
import { apiRequest } from "../../../lib/api";
import {
  Card,
  EmptyState,
  ErrorAlert,
  Field,
  LoadingState,
  PageHeader,
  StatusBadge,
  ToastBanner,
  btnDanger,
  btnPrimary,
  btnSecondary,
  extractList,
  formatError,
  inputClass,
  useToast,
} from "../../../components/seller/SellerUI";

const emptyForm = {
  label: "",
  contact_name: "",
  contact_phone: "",
  address_line1: "",
  address_line2: "",
  city: "",
  region: "",
  postal_code: "",
  country: "IN",
  pickup: true,
  returns: true,
};

export default function PickupAddressesPage() {
  const { toast, showToast, clearToast } = useToast();

  const [warehouses, setWarehouses] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [form, setForm] = useState(emptyForm);

  const loadWarehouses = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest("vendors/warehouses/", {
        method: "GET",
        authenticated: true,
      });
      setWarehouses(extractList(res));
    } catch (err) {
      if (err?.status === 404) {
        setWarehouses([]);
      } else {
        setError(formatError(err, "Unable to load pickup warehouses."));
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadWarehouses();
  }, [loadWarehouses]);

  const handleSave = async (e) => {
    e.preventDefault();
    setError("");

    const payload = {
      label: form.label.trim(),
      contact_name: form.contact_name.trim(),
      contact_phone: form.contact_phone.trim(),
      address_line1: form.address_line1.trim(),
      address_line2: form.address_line2.trim(),
      city: form.city.trim(),
      region: form.region.trim(),
      postal_code: form.postal_code.trim(),
      country: form.country.trim().toUpperCase(),
      pickup: Boolean(form.pickup),
      returns: Boolean(form.returns),
    };

    if (!payload.label || !payload.contact_name || !payload.contact_phone || !payload.address_line1 || !payload.city || !payload.region || !payload.postal_code) {
      setError("Please fill in all required address fields.");
      return;
    }

    setBusy(true);
    try {
      if (editingId) {
        await apiRequest(`vendors/warehouses/${encodeURIComponent(editingId)}/`, {
          method: "PATCH",
          authenticated: true,
          body: payload,
        });
      } else {
        await apiRequest("vendors/warehouses/", {
          method: "POST",
          authenticated: true,
          body: payload,
        });
      }
      setForm(emptyForm);
      setEditingId(null);
      setShowForm(false);
      await loadWarehouses();
      showToast(editingId ? "Warehouse updated successfully." : "Pickup address added successfully.");
    } catch (err) {
      const msg = formatError(err, "Unable to save pickup address.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  const runAction = async (id, action, label, body = {}) => {
    setError("");
    setBusy(true);
    try {
      await apiRequest(`vendors/warehouses/${encodeURIComponent(id)}/${action}/`, {
        method: "POST",
        authenticated: true,
        body,
      });
      await loadWarehouses();
      showToast(label);
    } catch (err) {
      const msg = formatError(err, "Action failed.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <PageHeader
        title="Pickup & Return Addresses"
        subtitle="Manage seller warehouses used for order pickups and customer returns."
        onRefresh={loadWarehouses}
        refreshing={loading}
        actions={
          <button
            type="button"
            onClick={() => {
              setEditingId(null);
              setForm(emptyForm);
              setShowForm((prev) => !prev);
            }}
            className={btnPrimary}
          >
            <Plus size={16} />
            {showForm ? "Close Form" : "Add Address"}
          </button>
        }
      />

      <ErrorAlert message={error} onRetry={loadWarehouses} />

      {showForm && (
        <Card title={editingId ? "Edit Warehouse Address" : "Add New Warehouse Address"}>
          <form onSubmit={handleSave} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Warehouse Label" required>
                <input
                  required
                  maxLength={80}
                  value={form.label}
                  onChange={(e) => setForm({ ...form, label: e.target.value })}
                  placeholder="e.g. Mumbai Main Hub"
                  className={inputClass}
                />
              </Field>
              <Field label="Contact Name" required>
                <input
                  required
                  maxLength={150}
                  value={form.contact_name}
                  onChange={(e) => setForm({ ...form, contact_name: e.target.value })}
                  placeholder="Warehouse manager name"
                  className={inputClass}
                />
              </Field>
              <Field label="Contact Phone" required>
                <input
                  required
                  maxLength={32}
                  value={form.contact_phone}
                  onChange={(e) => setForm({ ...form, contact_phone: e.target.value })}
                  placeholder="+91 9876543210"
                  className={inputClass}
                />
              </Field>
              <Field label="Country Code (ISO 2)" required>
                <input
                  required
                  maxLength={2}
                  value={form.country}
                  onChange={(e) => setForm({ ...form, country: e.target.value.toUpperCase() })}
                  placeholder="IN"
                  className={`${inputClass} uppercase`}
                />
              </Field>
              <Field label="Address Line 1" required>
                <input
                  required
                  maxLength={255}
                  value={form.address_line1}
                  onChange={(e) => setForm({ ...form, address_line1: e.target.value })}
                  placeholder="Building, street address"
                  className={inputClass}
                />
              </Field>
              <Field label="Address Line 2">
                <input
                  maxLength={255}
                  value={form.address_line2}
                  onChange={(e) => setForm({ ...form, address_line2: e.target.value })}
                  placeholder="Landmark / suite (optional)"
                  className={inputClass}
                />
              </Field>
              <Field label="City" required>
                <input
                  required
                  maxLength={100}
                  value={form.city}
                  onChange={(e) => setForm({ ...form, city: e.target.value })}
                  className={inputClass}
                />
              </Field>
              <Field label="State / Region" required>
                <input
                  required
                  maxLength={100}
                  value={form.region}
                  onChange={(e) => setForm({ ...form, region: e.target.value })}
                  className={inputClass}
                />
              </Field>
              <Field label="Postal / PIN Code" required>
                <input
                  required
                  maxLength={16}
                  value={form.postal_code}
                  onChange={(e) => setForm({ ...form, postal_code: e.target.value })}
                  className={inputClass}
                />
              </Field>
            </div>

            <div className="flex flex-wrap gap-6 text-sm text-gray-700">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={form.pickup}
                  onChange={(e) => setForm({ ...form, pickup: e.target.checked })}
                  className="h-4 w-4 accent-red-500"
                />
                Enable for order pickups
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={form.returns}
                  onChange={(e) => setForm({ ...form, returns: e.target.checked })}
                  className="h-4 w-4 accent-red-500"
                />
                Enable for customer returns
              </label>
            </div>

            <div className="flex flex-wrap gap-2">
              <button type="submit" disabled={busy} className={btnPrimary}>
                {busy ? "Saving..." : editingId ? "Update Address" : "Save Address"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setShowForm(false);
                  setEditingId(null);
                  setForm(emptyForm);
                }}
                className={btnSecondary}
              >
                Cancel
              </button>
            </div>
          </form>
        </Card>
      )}

      {loading ? (
        <LoadingState label="Loading warehouses..." />
      ) : warehouses.length === 0 ? (
        <Card>
          <EmptyState
            title="No pickup or return addresses added"
            description="Add at least one active warehouse so orders can be picked up and fulfilled."
          />
        </Card>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          {warehouses.map((w) => (
            <Card key={w.id}>
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <MapPin size={18} className="text-red-500" />
                  <h3 className="font-bold text-gray-900">{w.label}</h3>
                </div>
                <StatusBadge value={w.state} />
              </div>

              <p className="mt-2 text-sm text-gray-600">
                {w.city}, {w.region} {w.postal_code} ({w.country})
              </p>

              <div className="mt-3 flex flex-wrap gap-2 text-[11px] font-semibold">
                {w.default_pickup && (
                  <span className="rounded bg-emerald-50 px-2 py-0.5 text-emerald-700">
                    Default Pickup
                  </span>
                )}
                {w.default_return && (
                  <span className="rounded bg-blue-50 px-2 py-0.5 text-blue-700">
                    Default Return
                  </span>
                )}
                {w.pickup && !w.default_pickup && (
                  <span className="rounded bg-gray-100 px-2 py-0.5 text-gray-600">
                    Pickup Enabled
                  </span>
                )}
                {w.returns && !w.default_return && (
                  <span className="rounded bg-gray-100 px-2 py-0.5 text-gray-600">
                    Returns Enabled
                  </span>
                )}
              </div>

              <div className="mt-4 flex flex-wrap gap-2 border-t border-gray-100 pt-3">
                {w.pickup && !w.default_pickup && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      runAction(w.id, "set-default-pickup", "Default pickup warehouse updated.")
                    }
                    className="text-xs font-semibold text-red-500 hover:underline"
                  >
                    Set Default Pickup
                  </button>
                )}
                {w.returns && !w.default_return && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      runAction(w.id, "set-default-return", "Default return warehouse updated.")
                    }
                    className="text-xs font-semibold text-blue-600 hover:underline"
                  >
                    Set Default Return
                  </button>
                )}
                {String(w.state || "").toUpperCase() === "ACTIVE" && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      runAction(w.id, "deactivate", "Warehouse deactivated.", {
                        reason_code: "SELLER_DEACTIVATED",
                      })
                    }
                    className={`${btnDanger} ml-auto`}
                  >
                    Deactivate
                  </button>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}

      <ToastBanner toast={toast} onClose={clearToast} />
    </div>
  );
}
