"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowLeft, ArrowRight, CheckCircle2 } from "lucide-react";
import { createTenant } from "../../../lib/superAdminApi";
import {
  SaCard,
  SaError,
  SaPageHeader,
  SaToast,
  formatSaError,
  saBtnPrimary,
  saBtnSecondary,
  saInput,
  useSaToast,
} from "../../../components/super-admin/SuperAdminUI";

const STEPS = ["Store Details", "Owner Account", "Review & Create"];

export default function CreateTenantWizardPage() {
  const router = useRouter();
  const { toast, showToast, clearToast } = useSaToast();

  const [step, setStep] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState({
    name: "",
    slug: "",
    owner_first_name: "",
    owner_last_name: "",
    owner_email: "",
    owner_phone: "",
    owner_password: "",
  });

  const update = (key, value) => {
    setForm((prev) => ({
      ...prev,
      [key]: value,
      ...(key === "name" && !prev.slug
        ? { slug: value.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") }
        : {}),
    }));
  };

  const nextStep = () => {
    setError("");
    if (step === 0 && (!form.name.trim() || !form.slug.trim())) {
      setError("Store name and slug are required.");
      return;
    }
    if (step === 1 && (!form.owner_first_name.trim() || !form.owner_email.trim())) {
      setError("Owner first name and email are required.");
      return;
    }
    setStep((s) => Math.min(2, s + 1));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const payload = {
        name: form.name.trim(),
        slug: form.slug.trim().toLowerCase(),
        owner_first_name: form.owner_first_name.trim(),
        owner_last_name: form.owner_last_name.trim(),
        owner_email: form.owner_email.trim().toLowerCase(),
        owner_phone: form.owner_phone.trim(),
      };
      if (form.owner_password) payload.owner_password = form.owner_password;

      await createTenant(payload);
      showToast("Tenant store created successfully!");
      router.push("/super-admin/tenant-stores");
    } catch (err) {
      const msg = formatSaError(err, "Unable to create tenant.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <SaPageHeader
        title="Create Tenant Wizard"
        subtitle="Provision a new SaaS storefront and assign its store owner account."
      />

      <div className="flex items-center gap-2">
        {STEPS.map((label, idx) => (
          <div key={label} className="flex flex-1 items-center gap-2">
            <span
              className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                idx <= step
                  ? "bg-gradient-to-r from-indigo-600 to-violet-600 text-white"
                  : "bg-indigo-100 text-indigo-400"
              }`}
            >
              {idx + 1}
            </span>
            <span className={`hidden text-xs font-semibold sm:inline ${idx === step ? "text-indigo-700" : "text-slate-400"}`}>
              {label}
            </span>
          </div>
        ))}
      </div>

      <SaError message={error} />

      <SaCard title={STEPS[step]}>
        <form onSubmit={handleSubmit} className="space-y-4">
          {step === 0 && (
            <>
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-slate-600">Store Name *</label>
                <input
                  required
                  value={form.name}
                  onChange={(e) => update("name", e.target.value)}
                  placeholder="e.g. Acme Fashion"
                  className={saInput}
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-slate-600">Tenant Slug *</label>
                <input
                  required
                  value={form.slug}
                  onChange={(e) => update("slug", e.target.value.toLowerCase())}
                  placeholder="e.g. acme-fashion"
                  className={`${saInput} font-mono`}
                />
              </div>
            </>
          )}

          {step === 1 && (
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-slate-600">Owner First Name *</label>
                <input
                  required
                  value={form.owner_first_name}
                  onChange={(e) => update("owner_first_name", e.target.value)}
                  className={saInput}
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-slate-600">Owner Last Name</label>
                <input
                  value={form.owner_last_name}
                  onChange={(e) => update("owner_last_name", e.target.value)}
                  className={saInput}
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-slate-600">Owner Email *</label>
                <input
                  required
                  type="email"
                  value={form.owner_email}
                  onChange={(e) => update("owner_email", e.target.value)}
                  className={saInput}
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-slate-600">Owner Phone</label>
                <input
                  value={form.owner_phone}
                  onChange={(e) => update("owner_phone", e.target.value)}
                  className={saInput}
                />
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1.5 block text-xs font-semibold text-slate-600">
                  Owner Password (required for new users)
                </label>
                <input
                  type="password"
                  value={form.owner_password}
                  onChange={(e) => update("owner_password", e.target.value)}
                  placeholder="Leave blank if owner account already exists"
                  className={saInput}
                />
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-2 rounded-xl bg-indigo-50/50 p-4 text-sm dark:bg-slate-800">
              <p><strong>Store Name:</strong> {form.name}</p>
              <p><strong>Slug:</strong> <span className="font-mono">{form.slug}</span></p>
              <p><strong>Owner:</strong> {form.owner_first_name} {form.owner_last_name}</p>
              <p><strong>Email:</strong> {form.owner_email}</p>
              {form.owner_phone && <p><strong>Phone:</strong> {form.owner_phone}</p>}
            </div>
          )}

          <div className="flex items-center justify-between pt-3">
            <button
              type="button"
              disabled={step === 0 || busy}
              onClick={() => setStep((s) => Math.max(0, s - 1))}
              className={saBtnSecondary}
            >
              <ArrowLeft size={15} /> Back
            </button>

            {step < 2 ? (
              <button type="button" onClick={nextStep} className={saBtnPrimary}>
                Next <ArrowRight size={15} />
              </button>
            ) : (
              <button type="submit" disabled={busy} className={saBtnPrimary}>
                <CheckCircle2 size={16} />
                {busy ? "Creating..." : "Create Tenant"}
              </button>
            )}
          </div>
        </form>
      </SaCard>

      <SaToast toast={toast} onClose={clearToast} />
    </div>
  );
}
