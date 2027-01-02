"use client";

import { useCallback, useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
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

const emptyForm = {
  holder_name: "",
  ifsc: "",
  account_number: "",
  account_number_confirmation: "",
};

export default function SellerBankDetailsPage() {
  const { toast, showToast, clearToast } = useToast();

  const [account, setAccount] = useState(null);
  const [form, setForm] = useState(emptyForm);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadAccount = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await apiRequest("vendors/kyc/bank-account/", {
        method: "GET",
        authenticated: true,
      });
      setAccount(data || null);
    } catch (err) {
      if (err?.status === 404) {
        setAccount(null);
      } else {
        setError(formatError(err, "Unable to load bank details."));
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAccount();
  }, [loadAccount]);

  const handleSave = async (e) => {
    e.preventDefault();
    setError("");

    const holder = form.holder_name.trim();
    const ifsc = form.ifsc.trim().toUpperCase();
    const acc = form.account_number.trim();
    const confirm = form.account_number_confirmation.trim();

    if (!holder || !ifsc || !acc || !confirm) {
      setError("All bank account fields are required.");
      return;
    }
    if (acc !== confirm) {
      setError("Account numbers do not match.");
      return;
    }

    setBusy(true);
    try {
      const method = account ? "PATCH" : "POST";
      await apiRequest("vendors/kyc/bank-account/", {
        method,
        authenticated: true,
        body: {
          holder_name: holder,
          ifsc,
          account_number: acc,
          account_number_confirmation: confirm,
        },
      });
      setForm(emptyForm);
      await loadAccount();
      showToast(account ? "Bank details updated successfully." : "Bank account saved successfully.");
    } catch (err) {
      const msg = formatError(err, "Unable to save bank details.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  const handleSubmitVerification = async () => {
    setError("");
    setBusy(true);
    try {
      await apiRequest("vendors/kyc/bank-account/submit-verification/", {
        method: "POST",
        authenticated: true,
        body: {},
      });
      await loadAccount();
      showToast("Bank account submitted for verification!");
    } catch (err) {
      const msg = formatError(err, "Unable to submit bank verification.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <PageHeader
        title="Bank Details"
        subtitle="Manage your masked payout bank account and verification status."
        onRefresh={loadAccount}
        refreshing={loading}
      />

      <ErrorAlert message={error} onRetry={loadAccount} />

      {loading ? (
        <LoadingState label="Loading bank details..." />
      ) : (
        <>
          {account && (
            <Card
              title="Saved Bank Account"
              subtitle={`Last checked: ${formatDate(account.checked_at)}`}
              actions={<StatusBadge value={account.state} />}
            >
              <div className="grid gap-4 text-sm sm:grid-cols-3">
                <div>
                  <p className="text-xs text-gray-400">Account Holder</p>
                  <p className="mt-1 font-semibold text-gray-900">
                    {account.masked?.holder_masked || "—"}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-gray-400">Account Number</p>
                  <p className="mt-1 font-mono text-gray-900">
                    {account.masked?.account_number_masked || "—"}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-gray-400">IFSC Code</p>
                  <p className="mt-1 font-mono text-gray-900">
                    {account.masked?.ifsc_masked || "—"}
                  </p>
                </div>
              </div>

              <div className="mt-5">
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleSubmitVerification}
                  className={btnSecondary}
                >
                  <ShieldCheck size={16} />
                  Submit for Verification
                </button>
              </div>
            </Card>
          )}

          <Card
            title={account ? "Update Bank Account" : "Add Bank Account"}
            subtitle="Sensitive values are encrypted server-side and never displayed in full."
          >
            <form onSubmit={handleSave} className="space-y-4">
              <Field label="Account Holder Name" required>
                <input
                  type="text"
                  required
                  maxLength={150}
                  value={form.holder_name}
                  onChange={(e) => setForm({ ...form, holder_name: e.target.value })}
                  placeholder="Full name as on bank account"
                  className={inputClass}
                />
              </Field>

              <Field label="IFSC Code" required>
                <input
                  type="text"
                  required
                  maxLength={11}
                  value={form.ifsc}
                  onChange={(e) => setForm({ ...form, ifsc: e.target.value.toUpperCase() })}
                  placeholder="e.g. HDFC0001234"
                  className={`${inputClass} uppercase`}
                />
              </Field>

              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Account Number" required>
                  <input
                    type="password"
                    required
                    minLength={6}
                    maxLength={34}
                    value={form.account_number}
                    onChange={(e) => setForm({ ...form, account_number: e.target.value })}
                    placeholder="Enter account number"
                    className={inputClass}
                  />
                </Field>

                <Field label="Confirm Account Number" required>
                  <input
                    type="text"
                    required
                    minLength={6}
                    maxLength={34}
                    value={form.account_number_confirmation}
                    onChange={(e) =>
                      setForm({ ...form, account_number_confirmation: e.target.value })
                    }
                    placeholder="Re-enter account number"
                    className={inputClass}
                  />
                </Field>
              </div>

              <button type="submit" disabled={busy} className={btnPrimary}>
                {busy ? "Saving..." : account ? "Update Bank Details" : "Save Bank Details"}
              </button>
            </form>
          </Card>
        </>
      )}

      <ToastBanner toast={toast} onClose={clearToast} />
    </div>
  );
}
