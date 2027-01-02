"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { apiRequest } from "../../lib/api";

const FIELDS = [
  ["full_name", "Full name"],
  ["phone", "Phone"],
  ["address_line_1", "Address line 1"],
  ["address_line_2", "Area / Landmark (optional)"],
  ["city", "City"],
  ["state", "State"],
  ["postal_code", "PIN code"],
];
const box = "rounded-xl border border-gray-200 p-5 dark:border-gray-700";
const btn = "rounded-lg bg-[#FF3F6C] px-5 py-3 text-sm font-bold text-white disabled:opacity-50";

function loadRazorpay() {
  return new Promise((resolve, reject) => {
    if (window.Razorpay) return resolve();
    const script = document.createElement("script");
    script.src = "https://checkout.razorpay.com/v1/checkout.js";
    script.onload = resolve;
    script.onerror = () => reject(new Error("Could not load payment window."));
    document.body.appendChild(script);
  });
}

export default function CheckoutPage() {
  const router = useRouter();
  const [info, setInfo] = useState(null);
  const [form, setForm] = useState({});
  const [addressId, setAddressId] = useState("");
  const [payment, setPayment] = useState("COD");
  const [methods, setMethods] = useState([]);
  const [vendorMethods, setVendorMethods] = useState({});
  const [quote, setQuote] = useState(null);
  const [session, setSession] = useState(null);
  const [order, setOrder] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const reserveKey = useRef("");
  const orderKey = useRef("");

  const vendorGroups = useMemo(() => {
    const groups = info?.cart?.vendor_groups;
    return Array.isArray(groups) ? groups : [];
  }, [info]);

  const run = async (task) => {
    setBusy(true);
    setError("");
    try {
      await task();
    } catch (err) {
      if (err.status === 401) {
        router.push("/login?redirect=/checkout");
      } else {
        setError(err.message);
      }
    } finally {
      setBusy(false);
    }
  };

  const loadCheckout = async () => {
    const data = await apiRequest("checkout/marketplace/", {
      method: "GET",
      authenticated: true,
    });
    setInfo(data);
    const addresses = Array.isArray(data?.addresses) ? data.addresses : [];
    const chosen = addresses.find((a) => a.is_default) || addresses[0];
    if (chosen) setAddressId(String(chosen.id));

    const enabledMethods = (data?.payment_capabilities || []).filter(
      (p) => p.enabled
    );
    if (enabledMethods.length && !enabledMethods.some((p) => p.method === payment)) {
      setPayment(enabledMethods[0].method);
    }
  };

  useEffect(() => {
    run(loadCheckout);
  }, []);

  useEffect(() => {
    setMethods([]);
    setVendorMethods({});
    setQuote(null);
    if (!addressId) return;
    let active = true;

    apiRequest("shipping/available-methods/", {
      method: "POST",
      authenticated: true,
      body: { address_id: Number(addressId), is_cod: payment === "COD" },
    })
      .then((data) => {
        if (!active) return;
        const list = (data?.methods || []).filter(
          (m) => m.is_serviceable && (payment !== "COD" || m.cod_allowed)
        );
        setMethods(list);
        if (!list.length) {
          setError(data?.reason || "No delivery method for this address.");
          return;
        }
        const defaults = {};
        vendorGroups.forEach((group) => {
          defaults[group.vendor_id] = list[0].shipping_method_id;
        });
        setVendorMethods(defaults);
      })
      .catch((err) => active && setError(err.message));

    return () => {
      active = false;
    };
  }, [addressId, payment, vendorGroups]);

  const allVendorsSelected =
    vendorGroups.length > 0 &&
    vendorGroups.every((group) => Boolean(vendorMethods[group.vendor_id]));

  const selection = {
    shipping_address_id: Number(addressId),
    billing_address_id: Number(addressId),
    payment_method: payment,
    shipping_method_selections: vendorGroups.map((group) => ({
      vendor_id: group.vendor_id,
      shipping_method_id: vendorMethods[group.vendor_id],
    })),
  };

  const saveAddress = (e) => {
    e.preventDefault();
    run(async () => {
      await apiRequest("accounts/addresses/", {
        method: "POST",
        authenticated: true,
        body: {
          address_type: "SHIPPING",
          full_name: form.full_name || "",
          phone: form.phone || "",
          address_line_1: form.address_line_1 || "",
          address_line_2: form.address_line_2 || "",
          city: form.city || "",
          state: form.state || "",
          postal_code: form.postal_code || "",
          country: "India",
          is_default: !(info?.addresses || []).length,
        },
      });
      setForm({});
      await loadCheckout();
    });
  };

  const review = () =>
    run(async () => {
      const preview = await apiRequest("checkout/marketplace/preview/", {
        method: "POST",
        authenticated: true,
        body: selection,
      });
      setQuote(preview);
      setSession(null);
      reserveKey.current = crypto.randomUUID();
      orderKey.current = crypto.randomUUID();
    });

  const payOnline = async (placed) => {
    const pay = await apiRequest("payments/marketplace/initiate/", {
      method: "POST",
      authenticated: true,
      body: { order_id: placed.id },
    });
    await loadRazorpay();
    new window.Razorpay({
      key: pay.public_key_id,
      order_id: pay.gateway_order_id,
      amount: pay.amount_minor,
      currency: pay.currency,
      name: "Styla",
      handler: (response) =>
        run(async () => {
          await apiRequest(`payments/marketplace/${placed.id}/verify/`, {
            method: "POST",
            authenticated: true,
            body: {
              razorpay_order_id: response.razorpay_order_id,
              razorpay_payment_id: response.razorpay_payment_id,
              razorpay_signature: response.razorpay_signature,
            },
          });
          router.push(`/order-confirmation?order=${placed.id}`);
        }),
    }).open();
  };

  const placeOrder = () =>
    run(async () => {
      let activeSession = session;
      if (!activeSession) {
        activeSession = await apiRequest("checkout/marketplace/reserve/", {
          method: "POST",
          authenticated: true,
          body: {
            ...selection,
            quotation_token: quote.quotation_token,
            idempotency_key: reserveKey.current || crypto.randomUUID(),
          },
        });
        setSession(activeSession);
      }

      let placed = order;
      if (!placed) {
        placed = await apiRequest("orders/marketplace/", {
          method: "POST",
          authenticated: true,
          body: {
            checkout_session_id: activeSession.id,
            idempotency_key: orderKey.current || crypto.randomUUID(),
          },
        });
        setOrder(placed);
      }

      if (payment === "ONLINE") {
        await payOnline(placed);
      } else {
        router.push(`/order-confirmation?order=${placed.id}`);
      }
    });

  const totals = quote?.totals;
  const vendorNameById = useMemo(() => {
    const map = {};
    vendorGroups.forEach((group) => {
      map[group.vendor_id] = group.store_name || "Seller";
    });
    return map;
  }, [vendorGroups]);

  return (
    <main className="mx-auto min-h-screen max-w-3xl space-y-5 px-5 py-10 text-[#282C3F] dark:text-gray-100">
      <h1 className="text-2xl font-extrabold">Checkout</h1>
      {error && (
        <p role="alert" className="text-sm text-red-600">
          {error}
        </p>
      )}
      {!info && !error && <p>Loading...</p>}

      {info && !info.checkout_eligible && !order && (
        <p>{info.reason || "Your cart is not ready for checkout."}</p>
      )}

      {info && (
        <>
          <section className={box}>
            <h2 className="mb-3 font-bold">Delivery address</h2>
            {(info.addresses || []).map((a) => (
              <label key={a.id} className="mb-2 flex gap-2 text-sm">
                <input
                  type="radio"
                  checked={addressId === String(a.id)}
                  disabled={!!session || !!order}
                  onChange={() => setAddressId(String(a.id))}
                />
                {a.address_type}: {a.city}, {a.state} {a.postal_code}
              </label>
            ))}
            {!order && !session && (
              <details open={!(info.addresses || []).length}>
                <summary className="cursor-pointer text-sm font-semibold">
                  Add new address
                </summary>
                <form
                  onSubmit={saveAddress}
                  className="mt-3 grid gap-3 sm:grid-cols-2"
                >
                  {FIELDS.map(([name, label]) => (
                    <input
                      key={name}
                      required={name !== "address_line_2"}
                      placeholder={label}
                      aria-label={label}
                      value={form[name] || ""}
                      onChange={(e) =>
                        setForm({ ...form, [name]: e.target.value })
                      }
                      className="rounded-lg border border-gray-200 px-3 py-2 text-sm dark:border-gray-700 dark:bg-transparent"
                    />
                  ))}
                  <button type="submit" disabled={busy} className={btn}>
                    Save address
                  </button>
                </form>
              </details>
            )}
          </section>

          <section className={box}>
            <h2 className="mb-3 font-bold">Payment and delivery</h2>
            {(info.payment_capabilities || [])
              .filter((p) => p.enabled)
              .map((p) => (
                <label key={p.method} className="mr-5 text-sm">
                  <input
                    type="radio"
                    checked={payment === p.method}
                    disabled={!!session || !!order}
                    onChange={() => setPayment(p.method)}
                  />{" "}
                  {p.method === "COD" ? "Cash on delivery" : "Pay online"}
                </label>
              ))}

            {vendorGroups.length > 0 && methods.length > 0 && (
              <div className="mt-4 space-y-4">
                {vendorGroups.map((group) => (
                  <div
                    key={group.vendor_id}
                    className="rounded-lg border border-gray-100 p-3 dark:border-gray-800"
                  >
                    <p className="mb-2 text-xs font-bold uppercase tracking-wide text-gray-500">
                      Seller: {group.store_name || "Vendor"} ({group.item_count} item
                      {group.item_count === 1 ? "" : "s"})
                    </p>
                    {methods.map((m) => (
                      <label
                        key={`${group.vendor_id}-${m.shipping_method_id}`}
                        className="mt-1 block text-sm"
                      >
                        <input
                          type="radio"
                          name={`shipping-${group.vendor_id}`}
                          checked={
                            vendorMethods[group.vendor_id] ===
                            m.shipping_method_id
                          }
                          disabled={!!session || !!order}
                          onChange={() => {
                            setVendorMethods((prev) => ({
                              ...prev,
                              [group.vendor_id]: m.shipping_method_id,
                            }));
                            setQuote(null);
                          }}
                        />{" "}
                        {m.shipping_method_name} (₹{m.total_shipping_cost})
                      </label>
                    ))}
                  </div>
                ))}
              </div>
            )}
          </section>

          {totals && (
            <section className={`${box} space-y-2 text-sm`}>
              {(quote.fulfillment_groups || []).map((group) => (
                <div
                  key={group.vendor_id}
                  className="border-b border-gray-100 pb-2 last:border-b-0 dark:border-gray-800"
                >
                  <p className="font-semibold">
                    {vendorNameById[group.vendor_id] || "Seller"} —{" "}
                    {group.shipping_method_name}
                  </p>
                  <p className="text-xs text-gray-500">
                    Items: ₹{group.subtotal} | Tax: ₹{group.tax_total} | Shipping: ₹
                    {group.shipping_charge}
                  </p>
                </div>
              ))}
              <p>Shipping: ₹{totals.shipping_charge}</p>
              {Number(totals.cod_fee) > 0 && <p>COD Fee: ₹{totals.cod_fee}</p>}
              <p className="text-lg font-extrabold">
                Total: ₹{totals.grand_total}
              </p>
            </section>
          )}

          {quote ? (
            <button
              type="button"
              disabled={busy}
              onClick={placeOrder}
              className={btn}
            >
              {order ? "Retry payment" : "Place order"}
            </button>
          ) : (
            <button
              type="button"
              disabled={busy || !allVendorsSelected || !info.checkout_eligible}
              onClick={review}
              className={btn}
            >
              Review order
            </button>
          )}
        </>
      )}
    </main>
  );
}
