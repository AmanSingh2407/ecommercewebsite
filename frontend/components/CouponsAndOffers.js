"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiRequest } from "../lib/api";

const OFFER_BACKGROUNDS = [
  "https://images.unsplash.com/photo-1529139574466-a303027c1d8b?w=900&q=85",
  "https://images.unsplash.com/photo-1490481651871-ab68de25d43d?w=900&q=85",
  "https://images.unsplash.com/photo-1483985988355-763728e1935b?w=900&q=85",
  "https://images.unsplash.com/photo-1551232864-3f0890e580d9?w=900&q=85",
  "https://images.unsplash.com/photo-1548036328-c9fa89d128fa?w=900&q=85",
  "https://images.unsplash.com/photo-1441986300917-64674bd600d8?w=900&q=85",
];

const VISIBLE_COUNT = 4;

const formatOfferTitle = (offer) => {
  const value = Number(offer?.discount_value || 0);
  if (offer?.discount_type === "PERCENTAGE") {
    return `${value}% OFF`;
  }
  if (offer?.discount_type === "FIXED_AMOUNT") {
    return `FLAT ₹${value.toLocaleString("en-IN")} OFF`;
  }
  return offer?.name || "SPECIAL OFFER";
};

const formatOfferSubtitle = (offer) => {
  const minPurchase = Number(offer?.min_purchase_amount || 0);
  if (offer?.description) return offer.description;
  if (minPurchase > 0) {
    return `On orders above ₹${minPurchase.toLocaleString("en-IN")}`;
  }
  return offer?.public_terms || "Applicable on eligible styles";
};

const normalizeOffer = (offer, index) => ({
  id: offer.code || `offer-${index}`,
  code: offer.code,
  title: formatOfferTitle(offer),
  subtitle: formatOfferSubtitle(offer),
  tag:
    offer.scope === "VENDOR" && offer.vendor?.store_name
      ? offer.vendor.store_name.toUpperCase()
      : "EXCLUSIVE OFFER",
  image: OFFER_BACKGROUNDS[index % OFFER_BACKGROUNDS.length],
});

export default function CouponsAndOffers() {
  const router = useRouter();

  const [coupons, setCoupons] = useState([]);
  const [loading, setLoading] = useState(true);
  const [activeIndex, setActiveIndex] = useState(0);
  const [paused, setPaused] = useState(false);
  const [copied, setCopied] = useState("");

  useEffect(() => {
    let active = true;

    apiRequest("promotions/marketplace/offers/?currency=INR&page_size=12", {
      method: "GET",
      authenticated: false,
    })
      .then((response) => {
        if (!active) return;
        const list = Array.isArray(response?.results) ? response.results : [];
        setCoupons(list.map(normalizeOffer));
      })
      .catch(() => {
        if (active) setCoupons([]);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (paused || coupons.length <= VISIBLE_COUNT) return;

    const timer = window.setInterval(() => {
      setActiveIndex((current) => (current + 1) % coupons.length);
    }, 2000);

    return () => window.clearInterval(timer);
  }, [paused, coupons.length]);

  const visibleCount = Math.min(VISIBLE_COUNT, coupons.length);
  const visibleCoupons = Array.from(
    { length: visibleCount },
    (_, index) => coupons[(activeIndex + index) % coupons.length]
  );

  const handleCopy = async (event, code) => {
    event.stopPropagation();

    try {
      await navigator.clipboard.writeText(code);
      setCopied(code);

      window.setTimeout(() => {
        setCopied((current) => (current === code ? "" : current));
      }, 1800);
    } catch (error) {
      console.error("Unable to copy coupon:", error);
    }
  };

  const handleCouponClick = (code) => {
    router.push(`/offers/${code}`);
  };

  if (!loading && coupons.length === 0) {
    return null;
  }

  return (
    <section
      id="offers"
      className="mx-auto max-w-[1500px] px-4 py-10 transition-colors duration-300 lg:px-8"
      aria-label="Coupons and offers"
    >
      <div className="mb-7">
        <p className="mb-2 text-[10px] font-extrabold tracking-[0.3em] text-rose-600 sm:text-xs">
          EXCLUSIVE OFFERS FOR YOU
        </p>

        <h2 className="text-2xl font-black tracking-tight text-[#282C3F] dark:text-white sm:text-3xl">
          Coupons & Offers
        </h2>

        <p className="mt-2 text-xs text-gray-500 dark:text-gray-400 sm:text-sm">
          Amazing deals. Better prices. More style.
        </p>
      </div>

      {loading ? (
        <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
          {Array.from({ length: 4 }, (_, index) => (
            <div
              key={index}
              className="min-h-[190px] animate-pulse rounded-xl bg-gray-200 dark:bg-gray-800 md:min-h-[230px] md:rounded-2xl"
            />
          ))}
        </div>
      ) : (
        <>
          <div
            className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4"
            onMouseEnter={() => setPaused(true)}
            onMouseLeave={() => setPaused(false)}
            onFocus={() => setPaused(true)}
            onBlur={(event) => {
              if (!event.currentTarget.contains(event.relatedTarget)) {
                setPaused(false);
              }
            }}
          >
            {visibleCoupons.map((coupon) => (
              <article
                key={coupon.id}
                role="link"
                tabIndex={0}
                aria-label={`View products for ${coupon.code}`}
                onClick={() => handleCouponClick(coupon.code)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    handleCouponClick(coupon.code);
                  }
                }}
                className="group relative flex min-h-[190px] min-w-0 cursor-pointer flex-col justify-between overflow-hidden rounded-xl border border-white/10 p-4 text-white shadow-sm transition-all duration-300 ease-out hover:z-10 hover:scale-[1.03] hover:shadow-xl focus:outline-none focus:ring-2 focus:ring-rose-500 md:min-h-[230px] md:rounded-2xl md:p-6"
                style={{
                  backgroundImage: `
                    linear-gradient(
                      90deg,
                      rgba(10, 15, 30, 0.88) 0%,
                      rgba(10, 15, 30, 0.68) 55%,
                      rgba(10, 15, 30, 0.38) 100%
                    ),
                    url("${coupon.image}")
                  `,
                  backgroundSize: "cover",
                  backgroundPosition: "center",
                }}
              >
                <div className="relative z-10">
                  <span className="inline-block rounded-full border border-white/20 bg-white/15 px-2.5 py-1 text-[9px] font-bold tracking-wider text-white backdrop-blur-sm md:text-[10px]">
                    {coupon.tag}
                  </span>

                  <h3 className="mt-5 text-xl font-extrabold leading-tight text-white md:text-2xl">
                    {coupon.title}
                  </h3>

                  <p className="mt-2 text-[11px] text-white/85 md:text-xs">
                    {coupon.subtitle}
                  </p>

                  <p className="mt-2 text-[9px] font-semibold text-white/70">
                    VIEW ELIGIBLE PRODUCTS →
                  </p>
                </div>

                <div className="relative z-10 mt-5 flex items-center justify-between gap-2 border-t border-white/25 pt-3">
                  <div className="min-w-0">
                    <p className="text-[9px] uppercase tracking-widest text-white/70">
                      Coupon Code
                    </p>

                    <p className="text-sm font-bold tracking-wider text-white md:text-base">
                      {coupon.code}
                    </p>
                  </div>

                  <button
                    type="button"
                    onClick={(event) => handleCopy(event, coupon.code)}
                    className="shrink-0 rounded-lg bg-white px-3 py-2 text-[10px] font-bold text-gray-900 transition hover:bg-rose-100 md:text-xs"
                  >
                    {copied === coupon.code ? "COPIED ✓" : "COPY"}
                  </button>
                </div>
              </article>
            ))}
          </div>

          {coupons.length > 1 && (
            <div className="mt-6 flex justify-center gap-2">
              {coupons.map((coupon, index) => (
                <button
                  key={coupon.id}
                  type="button"
                  onClick={() => setActiveIndex(index)}
                  aria-label={`Show offer ${index + 1}`}
                  aria-current={activeIndex === index ? "true" : undefined}
                  className={`h-2 rounded-full transition-all duration-300 ${
                    activeIndex === index
                      ? "w-8 bg-rose-600"
                      : "w-2 bg-gray-300 dark:bg-gray-700"
                  }`}
                />
              ))}
            </div>
          )}
        </>
      )}
    </section>
  );
}
