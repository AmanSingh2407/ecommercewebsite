"use client";

import { useCallback, useEffect, useState } from "react";
import { Globe, Plus, ShieldCheck, Trash2 } from "lucide-react";
import {
  addTenantDomain,
  deleteTenantDomain,
  listTenantDomains,
  listTenants,
  updateTenantDomain,
  verifyDomainSslStub,
} from "../../../lib/superAdminApi";
import {
  SaCard,
  SaEmpty,
  SaError,
  SaLoading,
  SaPageHeader,
  SaStatusBadge,
  SaToast,
  formatSaError,
  saBtnDanger,
  saBtnPrimary,
  saBtnSecondary,
  saInput,
  useSaToast,
} from "../../../components/super-admin/SuperAdminUI";

export default function DomainDirectoryPage() {
  const { toast, showToast, clearToast } = useSaToast();

  const [tenants, setTenants] = useState([]);
  const [tenantId, setTenantId] = useState("");
  const [domains, setDomains] = useState([]);
  const [newDomain, setNewDomain] = useState("");
  const [isPrimary, setIsPrimary] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadTenants = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const list = await listTenants();
      setTenants(list);
      if (!tenantId && list[0]?.id) setTenantId(list[0].id);
    } catch (err) {
      setError(formatSaError(err, "Unable to load tenants."));
      setLoading(false);
    }
  }, [tenantId]);

  useEffect(() => {
    loadTenants();
  }, [loadTenants]);

  const loadDomains = useCallback(async () => {
    if (!tenantId) {
      setDomains([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    try {
      setDomains(await listTenantDomains(tenantId));
    } catch (err) {
      setError(formatSaError(err, "Unable to load domains."));
    } finally {
      setLoading(false);
    }
  }, [tenantId]);

  useEffect(() => {
    loadDomains();
  }, [loadDomains]);

  const handleAdd = async (e) => {
    e.preventDefault();
    if (!tenantId || !newDomain.trim()) return;
    setBusy(true);
    setError("");
    try {
      await addTenantDomain(tenantId, {
        domain: newDomain.trim().toLowerCase(),
        is_primary: isPrimary,
      });
      setNewDomain("");
      setIsPrimary(false);
      await loadDomains();
      showToast("Domain added successfully.");
    } catch (err) {
      const msg = formatSaError(err, "Unable to add domain.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  const handleSetPrimary = async (domainId) => {
    setBusy(true);
    try {
      await updateTenantDomain(tenantId, domainId, { is_primary: true });
      await loadDomains();
      showToast("Primary domain updated.");
    } catch (err) {
      showToast(formatSaError(err, "Unable to update domain."), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleVerify = async (domainId) => {
    setBusy(true);
    try {
      await verifyDomainSslStub(tenantId, domainId);
      await loadDomains();
      showToast("Domain SSL verified.");
    } catch (err) {
      if (err?.status === 404 || err?.status === 405) {
        showToast("DNS/SSL verification endpoint is pending backend implementation.", "error");
      } else {
        showToast(formatSaError(err, "Verification failed."), "error");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (domainId) => {
    if (!window.confirm("Remove this domain?")) return;
    setBusy(true);
    try {
      await deleteTenantDomain(tenantId, domainId);
      await loadDomains();
      showToast("Domain removed.");
    } catch (err) {
      showToast(formatSaError(err, "Unable to delete domain."), "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <SaPageHeader
        title="Domains & SSL"
        subtitle="Attach custom domains to tenants, set primary domains, and check SSL verification status."
        onRefresh={loadDomains}
        refreshing={loading}
      />

      <SaError message={error} onRetry={loadDomains} />

      <SaCard title="Select Tenant">
        <select
          value={tenantId}
          onChange={(e) => setTenantId(e.target.value)}
          className={`${saInput} max-w-md`}
        >
          <option value="">Select tenant...</option>
          {tenants.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name} ({t.slug})
            </option>
          ))}
        </select>
      </SaCard>

      {tenantId && (
        <SaCard title="Add Custom Domain">
          <form onSubmit={handleAdd} className="flex flex-wrap items-center gap-3">
            <input
              required
              value={newDomain}
              onChange={(e) => setNewDomain(e.target.value)}
              placeholder="shop.example.com"
              className={`${saInput} min-w-[240px] flex-1`}
            />
            <label className="flex items-center gap-2 text-xs font-semibold text-slate-600">
              <input
                type="checkbox"
                checked={isPrimary}
                onChange={(e) => setIsPrimary(e.target.checked)}
                className="h-4 w-4 accent-indigo-600"
              />
              Primary
            </label>
            <button type="submit" disabled={busy} className={saBtnPrimary}>
              <Plus size={15} /> Add Domain
            </button>
          </form>
        </SaCard>
      )}

      <SaCard title="Configured Domains">
        {loading ? (
          <SaLoading label="Loading domains..." />
        ) : domains.length === 0 ? (
          <SaEmpty title="No domains configured for this tenant" />
        ) : (
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {domains.map((d) => (
              <div key={d.id} className="flex flex-wrap items-center justify-between gap-3 py-3.5 text-sm">
                <div className="flex items-center gap-2.5">
                  <Globe size={18} className="text-indigo-500" />
                  <div>
                    <p className="font-semibold">{d.domain}</p>
                    <p className="text-xs text-slate-400">
                      {d.is_primary ? "Primary domain" : "Secondary domain"}
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <SaStatusBadge value={d.is_verified ? "verified" : "unverified"} />
                  {!d.is_primary && (
                    <button type="button" disabled={busy} onClick={() => handleSetPrimary(d.id)} className={saBtnSecondary}>
                      Set Primary
                    </button>
                  )}
                  <button type="button" disabled={busy} onClick={() => handleVerify(d.id)} className={saBtnSecondary}>
                    <ShieldCheck size={14} /> Verify SSL
                  </button>
                  <button type="button" disabled={busy} onClick={() => handleDelete(d.id)} className={saBtnDanger}>
                    <Trash2 size={13} /> Remove
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </SaCard>

      <SaToast toast={toast} onClose={clearToast} />
    </div>
  );
}
