"use client";

import { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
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
  btnPrimary,
  extractList,
  formatError,
  inputClass,
  useToast,
} from "../../../components/seller/SellerUI";

export default function SellerVariantsPage() {
  const { toast, showToast, clearToast } = useToast();

  const [masters, setMasters] = useState([]);
  const [selectedProductId, setSelectedProductId] = useState("");
  const [variants, setVariants] = useState([]);
  const [offers, setOffers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [variantsLoading, setVariantsLoading] = useState(false);
  const [busyVariantId, setBusyVariantId] = useState("");
  const [skuInputs, setSkuInputs] = useState({});
  const [error, setError] = useState("");

  const loadMasters = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [mastersRes, offersRes] = await Promise.allSettled([
        apiRequest("vendor/offers/masters/?page=1&page_size=50", {
          method: "GET",
          authenticated: true,
        }),
        apiRequest("vendor/offers/?page=1&page_size=50", {
          method: "GET",
          authenticated: true,
        }),
      ]);

      if (mastersRes.status === "fulfilled") {
        const list = extractList(mastersRes.value);
        setMasters(list);
        if (!selectedProductId && list[0]?.id) {
          setSelectedProductId(list[0].id);
        }
      } else {
        setError(formatError(mastersRes.reason, "Unable to load master products."));
      }

      if (offersRes.status === "fulfilled") {
        setOffers(extractList(offersRes.value));
      }
    } finally {
      setLoading(false);
    }
  }, [selectedProductId]);

  useEffect(() => {
    loadMasters();
  }, [loadMasters]);

  useEffect(() => {
    if (!selectedProductId) {
      setVariants([]);
      return;
    }
    let active = true;
    setVariantsLoading(true);
    apiRequest(
      `vendor/offers/masters/${encodeURIComponent(selectedProductId)}/variants/`,
      { method: "GET", authenticated: true }
    )
      .then((res) => {
        if (active) setVariants(extractList(res));
      })
      .catch((err) => {
        if (active) showToast(formatError(err, "Unable to load variants."), "error");
      })
      .finally(() => {
        if (active) setVariantsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedProductId, showToast]);

  const handleCreateOffer = async (variant) => {
    const sellerSku = (skuInputs[variant.id] || variant.sku || "").trim();
    if (!sellerSku) {
      setError("Enter a Seller SKU before creating an offer.");
      return;
    }
    setBusyVariantId(variant.id);
    setError("");
    try {
      await apiRequest("vendor/offers/", {
        method: "POST",
        authenticated: true,
        body: {
          product_id: selectedProductId,
          variant_id: variant.id,
          seller_sku: sellerSku,
        },
      });
      await loadMasters();
      showToast(`Offer created for variant ${variant.sku}!`);
    } catch (err) {
      const msg = formatError(err, "Unable to create variant offer.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusyVariantId("");
    }
  };

  const offerForVariant = (variantId) =>
    offers.find((o) => String(o.variant_id) === String(variantId));

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHeader
        title="Product Variants"
        subtitle="Browse master catalog variants and create seller offers for each variant."
        onRefresh={loadMasters}
        refreshing={loading}
      />

      <ErrorAlert message={error} onRetry={loadMasters} />

      {loading ? (
        <LoadingState label="Loading master products..." />
      ) : masters.length === 0 ? (
        <Card>
          <EmptyState
            title="No master products found"
            description="Master catalog products must be published by the platform before you can list variants."
          />
        </Card>
      ) : (
        <>
          <Card title="Select Master Product">
            <Field label="Product">
              <select
                value={selectedProductId}
                onChange={(e) => setSelectedProductId(e.target.value)}
                className={inputClass}
              >
                {masters.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name} ({m.sku || m.id})
                  </option>
                ))}
              </select>
            </Field>
          </Card>

          <Card title="Variants" subtitle={`${variants.length} variant(s)`}>
            {variantsLoading ? (
              <LoadingState label="Loading variants..." />
            ) : variants.length === 0 ? (
              <EmptyState title="No variants available for this product" />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[700px] text-left text-sm">
                  <thead className="border-b border-gray-100 bg-gray-50 text-xs uppercase text-gray-500">
                    <tr>
                      <th className="px-4 py-3">Variant SKU</th>
                      <th className="px-4 py-3">Attributes</th>
                      <th className="px-4 py-3">Your Offer</th>
                      <th className="px-4 py-3">Seller SKU</th>
                      <th className="px-4 py-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {variants.map((v) => {
                      const existing = offerForVariant(v.id);
                      const attrs =
                        v.attributes && typeof v.attributes === "object"
                          ? Object.entries(v.attributes)
                              .map(([k, val]) => `${k}: ${val}`)
                              .join(", ")
                          : "—";

                      return (
                        <tr key={v.id} className="hover:bg-gray-50/70">
                          <td className="px-4 py-3 font-mono text-xs font-semibold text-gray-900">
                            {v.sku}
                          </td>
                          <td className="px-4 py-3 text-gray-600">{attrs || "—"}</td>
                          <td className="px-4 py-3">
                            {existing ? (
                              <StatusBadge value={existing.status} />
                            ) : (
                              <span className="text-xs text-gray-400">Not listed</span>
                            )}
                          </td>
                          <td className="px-4 py-3">
                            {existing ? (
                              <span className="font-mono text-xs text-gray-700">
                                {existing.seller_sku}
                              </span>
                            ) : (
                              <input
                                type="text"
                                placeholder={v.sku}
                                value={skuInputs[v.id] ?? ""}
                                onChange={(e) =>
                                  setSkuInputs((prev) => ({
                                    ...prev,
                                    [v.id]: e.target.value,
                                  }))
                                }
                                className={`${inputClass} py-1.5 text-xs`}
                              />
                            )}
                          </td>
                          <td className="px-4 py-3 text-right">
                            {!existing && (
                              <button
                                type="button"
                                disabled={busyVariantId === v.id}
                                onClick={() => handleCreateOffer(v)}
                                className={`${btnPrimary} px-3 py-1.5 text-xs`}
                              >
                                <Plus size={14} />
                                {busyVariantId === v.id ? "Creating..." : "Create Offer"}
                              </button>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}

      <ToastBanner toast={toast} onClose={clearToast} />
    </div>
  );
}
