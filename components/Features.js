
"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { apiRequest } from "../lib/api";

// ==================================================
// SHARED STYLES
// ==================================================

const styles = {
  card:
    "rounded-2xl border border-gray-200 bg-white p-5 text-gray-900 shadow-sm transition-all dark:border-gray-700 dark:bg-gray-900 dark:text-gray-100",

  input:
    "w-full rounded-xl border border-gray-200 bg-white px-4 py-3 text-sm text-gray-900 outline-none transition focus:border-[#FF3F6C] focus:ring-2 focus:ring-[#FF3F6C]/10 dark:border-gray-700 dark:bg-gray-950 dark:text-white",

  button:
    "inline-flex items-center justify-center rounded-xl bg-[#FF3F6C] px-5 py-3 text-sm font-bold text-white transition hover:bg-[#e8325d] disabled:cursor-not-allowed disabled:opacity-50",

  heading:
    "text-2xl font-black tracking-tight text-[#282C3F] dark:text-white sm:text-3xl",
};

// ==================================================
// SHARED UI COMPONENTS
// ==================================================

function ErrorMessage({ message }) {
  if (!message) return null;

  return (
    <p
      role="alert"
      className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-600 dark:border-red-900 dark:bg-red-950/30 dark:text-red-400"
    >
      {message}
    </p>
  );
}

function LoadingState({ message = "Loading..." }) {
  return (
    <div className="py-8 text-center text-sm text-gray-500">
      {message}
    </div>
  );
}

function EmptyState({ message = "No data available." }) {
  return (
    <div className="rounded-2xl border border-dashed border-gray-300 px-5 py-10 text-center text-sm text-gray-500 dark:border-gray-700">
      {message}
    </div>
  );
}

// ==================================================
// REUSABLE API LIST HOOK
// ==================================================

function useList(path, options = {}) {
  const authenticated = options.authenticated ?? true;

  const [items, setItems] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);

    try {
      const data = await apiRequest(path, {
        authenticated,
      });

      const result = Array.isArray(data)
        ? data
        : Array.isArray(data?.results)
          ? data.results
          : [];

      setItems(result);
      setError("");
    } catch (err) {
      setError(
        err?.status === 404
          ? "This feature is waiting for its backend API."
          : err?.message || "Unable to load data."
      );
    } finally {
      setLoading(false);
    }
  }, [path, authenticated]);

  useEffect(() => {
    load();
  }, [load]);

  return {
    items,
    setItems,
    error,
    setError,
    loading,
    load,
  };
}

// ==================================================
// HOME BANNERS
// ==================================================

export function HomeBanners() {
  const { items, loading } = useList("banners/", {
    authenticated: false,
  });

  if (loading || !items.length) return null;

  return (
    <section className="mx-auto max-w-[1600px] px-4 py-6 lg:px-8">
      <div className="flex snap-x snap-mandatory gap-4 overflow-x-auto">
        {items.map((banner) => (
          <a
            key={banner.id}
            href={banner.link || "#"}
            className="w-full min-w-full shrink-0 snap-center overflow-hidden rounded-2xl"
          >
            <img
              src={banner.image}
              alt={banner.title || "Store offer"}
              loading="lazy"
              className="h-44 w-full object-cover sm:h-64 lg:h-80"
            />
          </a>
        ))}
      </div>
    </section>
  );
}

// ==================================================
// CUSTOMER REVIEW CARD
// ==================================================

function ReviewCard({ review }) {
  const rating = Math.min(
    5,
    Math.max(0, Number(review.rating) || 0)
  );

  return (
    <article className="group flex h-full min-h-[260px] flex-col rounded-2xl border border-gray-200 bg-white p-5 shadow-sm transition-all duration-300 hover:-translate-y-1 hover:border-rose-200 hover:shadow-lg dark:border-gray-700 dark:bg-gray-900 sm:p-6">

      {/* STAR RATING */}

      <div
        className="flex items-center gap-1 text-xl text-amber-500"
        aria-label={`${rating} out of 5 stars`}
      >
        {Array.from({ length: 5 }, (_, index) => (
          <span key={index}>
            {index < rating ? "★" : "☆"}
          </span>
        ))}
      </div>

      {/* REVIEW TEXT */}

      <p className="my-6 flex-1 text-sm leading-7 text-gray-600 dark:text-gray-300 sm:text-base">
        "{review.comment}"
      </p>

      {/* CUSTOMER DETAILS */}

      <div className="mt-auto flex items-center gap-3 border-t border-gray-100 pt-5 dark:border-gray-800">

        <div className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-rose-100 text-base font-extrabold uppercase text-rose-600 dark:bg-rose-950/50 dark:text-rose-400">
          {(review.customer_name || "C").charAt(0)}
        </div>

        <div className="min-w-0">
          <h3 className="truncate text-sm font-bold text-gray-900 dark:text-white">
            {review.customer_name || "Verified Customer"}
          </h3>

          <p className="mt-1 text-xs text-gray-400">
            Customer Review
          </p>
        </div>

        {review.is_pinned && (
          <span className="ml-auto shrink-0 rounded-full bg-rose-50 px-2 py-1 text-[10px] font-bold text-rose-600 dark:bg-rose-950/40">
            Featured
          </span>
        )}
      </div>
    </article>
  );
}

// ==================================================
// CUSTOMER REVIEW FORM
// ==================================================

function ReviewForm({ onSubmit, error }) {
  const [form, setForm] = useState({
    rating: 5,
    comment: "",
  });

  const [submitting, setSubmitting] = useState(false);
  const [sent, setSent] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();

    setSubmitting(true);
    setSent(false);

    try {
      await onSubmit(form);

      setForm({
        rating: 5,
        comment: "",
      });

      setSent(true);
    } catch {
      // Submission error is displayed by the parent.
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="max-w-xl space-y-4 rounded-2xl border border-gray-200 bg-white p-5 dark:border-gray-700 dark:bg-gray-900"
    >
      <h3 className="text-lg font-bold dark:text-white">
        Share Your Experience
      </h3>

      <select
        aria-label="Rating"
        value={form.rating}
        onChange={(e) =>
          setForm((prev) => ({
            ...prev,
            rating: Number(e.target.value),
          }))
        }
        className={styles.input}
      >
        {[5, 4, 3, 2, 1].map((rating) => (
          <option key={rating} value={rating}>
            {rating} Stars
          </option>
        ))}
      </select>

      <textarea
        required
        minLength={10}
        maxLength={1000}
        rows={4}
        aria-label="Your review"
        placeholder="Tell us about your shopping experience..."
        value={form.comment}
        onChange={(e) =>
          setForm((prev) => ({
            ...prev,
            comment: e.target.value,
          }))
        }
        className={styles.input}
      />

      <p className="text-right text-xs text-gray-400">
        {form.comment.length}/1000
      </p>

      <button
        type="submit"
        disabled={submitting}
        className={styles.button}
      >
        {submitting ? "Submitting..." : "Submit Review"}
      </button>

      {sent && (
        <p className="text-sm text-green-600">
          Thank you for sharing your experience!
        </p>
      )}

      <ErrorMessage message={error} />
    </form>
  );
}

// ==================================================
// APP REVIEWS - CUSTOMER STORIES CAROUSEL
// ==================================================

export function AppReviews() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [activeIndex, setActiveIndex] = useState(0);
  const [paused, setPaused] = useState(false);

  const [loggedIn, setLoggedIn] = useState(false);

  const [formSubmitting, setFormSubmitting] = useState(false);

  // FETCH REVIEWS

  const loadReviews = useCallback(async () => {
    setLoading(true);

    try {
      const data = await apiRequest("app-reviews/", {
        authenticated: false,
      });

      const reviews = Array.isArray(data)
        ? data
        : Array.isArray(data?.results)
          ? data.results
          : [];

      setItems(reviews);
      setError("");
    } catch (err) {
      setError(
        err?.status === 404
          ? "Customer reviews are currently unavailable."
          : err?.message || "Unable to load customer reviews."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadReviews();
  }, [loadReviews]);

  // CHECK LOGIN

  useEffect(() => {
    setLoggedIn(
      Boolean(localStorage.getItem("styla_access_token"))
    );
  }, []);

  // CAROUSEL SETTINGS

  const totalCards = items.length;
  const visibleCount = Math.min(4, totalCards);

  useEffect(() => {
    setActiveIndex((current) =>
      totalCards > 0 ? current % totalCards : 0
    );
  }, [totalCards]);

  useEffect(() => {
    if (paused || totalCards <= 4) return;

    const mediaQuery = window.matchMedia(
      "(prefers-reduced-motion: reduce)"
    );

    if (mediaQuery.matches) return;

    const interval = setInterval(() => {
      setActiveIndex(
        (current) => (current + 1) % totalCards
      );
    }, 4000);

    return () => clearInterval(interval);
  }, [paused, totalCards]);

  const nextSlide = () => {
    if (!totalCards) return;

    setActiveIndex(
      (current) => (current + 1) % totalCards
    );
  };

  const previousSlide = () => {
    if (!totalCards) return;

    setActiveIndex(
      (current) =>
        (current - 1 + totalCards) % totalCards
    );
  };

  const visibleCards = Array.from(
    { length: visibleCount },
    (_, index) => items[(activeIndex + index) % totalCards]
  );

  // SUBMIT REVIEW

  const handleSubmit = async (form) => {
    setFormSubmitting(true);
    setError("");

    try {
      await apiRequest("app-reviews/", {
        method: "POST",
        body: form,
      });

      await loadReviews();
    } catch (err) {
      setError(
        err?.message || "Unable to submit your review."
      );

      throw err;
    } finally {
      setFormSubmitting(false);
    }
  };

  if (loading && !items.length) {
    return (
      <section className="mx-auto max-w-[1600px] px-4 py-10 sm:py-12 lg:px-8">
        <LoadingState message="Loading customer stories..." />
      </section>
    );
  }

  if (error && !items.length) return null;
  if (!items.length) return null;

  return (
    <section
      className="mx-auto max-w-[1600px] px-4 py-10 sm:py-12 lg:px-8"
      aria-label="Customer reviews"
    >
      {/* SECTION HEADER */}

      <div className="mb-7 flex items-end justify-between gap-4 sm:mb-8">
        <div>
          <p className="mb-2 text-[10px] font-extrabold tracking-[0.25em] text-rose-600 sm:text-xs sm:tracking-[0.3em]">
            CUSTOMER STORIES
          </p>

          <h2 className="text-2xl font-black tracking-tight text-[#282C3F] dark:text-white sm:text-3xl">
            What Our Customers Say
          </h2>

          <p className="mt-2 text-xs text-gray-500 dark:text-gray-400 sm:text-sm">
            Real experiences. Real style. Real happiness.
          </p>
        </div>

        {/* NAVIGATION ARROWS */}

        {totalCards > 4 && (
          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              onClick={previousSlide}
              aria-label="Previous reviews"
              className="grid h-9 w-9 place-items-center rounded-full border border-gray-200 bg-white text-gray-800 transition hover:border-rose-500 hover:text-rose-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500 dark:border-gray-700 dark:bg-gray-900 dark:text-white sm:h-10 sm:w-10"
            >
              <ChevronLeft size={22} strokeWidth={1.8} />
            </button>

            <button
              type="button"
              onClick={nextSlide}
              aria-label="Next reviews"
              className="grid h-9 w-9 place-items-center rounded-full border border-gray-200 bg-white text-gray-800 transition hover:border-rose-500 hover:text-rose-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500 dark:border-gray-700 dark:bg-gray-900 dark:text-white sm:h-10 sm:w-10"
            >
              <ChevronRight size={22} strokeWidth={1.8} />
            </button>
          </div>
        )}
      </div>

      {/* REVIEW CARDS */}

      <div
        className="grid grid-cols-1 gap-3 sm:grid-cols-2 sm:gap-4 lg:grid-cols-4"
        aria-live="polite"
        aria-atomic="true"
        onMouseEnter={() => setPaused(true)}
        onMouseLeave={() => setPaused(false)}
      >
        {visibleCards.map((review) => (
          <ReviewCard
            key={review.id}
            review={review}
          />
        ))}
      </div>

      {/* CAROUSEL INDICATORS */}

      {totalCards > 4 && (
        <div className="mt-6 flex items-center justify-center gap-2">
          {items.map((review, index) => (
            <button
              key={review.id}
              type="button"
              onClick={() => setActiveIndex(index)}
              aria-label={`Show review set ${index + 1}`}
              aria-current={
                activeIndex === index ? "true" : undefined
              }
              className={`h-2 rounded-full transition-all duration-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500 ${
                activeIndex === index
                  ? "w-8 bg-rose-600"
                  : "w-2 bg-gray-300 hover:bg-rose-300 dark:bg-gray-700"
              }`}
            />
          ))}
        </div>
      )}

      {/* WRITE REVIEW */}

      <div className="mt-10">
        {loggedIn ? (
          <ReviewForm
            onSubmit={handleSubmit}
            error={error}
          />
        ) : (
          <Link
            href="/login"
            className={styles.button}
          >
            Login to Write a Review →
          </Link>
        )}
      </div>
    </section>
  );
}

// ==================================================
// ADMIN MANAGER
// ==================================================

export function AdminManager({ type }) {
  const banners = type === "banners";

  const path = banners
    ? "admin/banners/"
    : "admin/app-reviews/";

  const {
    items,
    loading,
    error,
    setError,
    load,
  } = useList(path);

  const [busy, setBusy] = useState(false);

  const run = async (url, options) => {
    setBusy(true);
    setError("");

    try {
      await apiRequest(url, options);
      await load();

      return true;
    } catch (err) {
      setError(
        err?.message || "Operation failed."
      );

      return false;
    } finally {
      setBusy(false);
    }
  };

  const addBanner = async (e) => {
    e.preventDefault();

    const form = e.currentTarget;

    const success = await run(path, {
      method: "POST",
      body: new FormData(form),
    });

    if (success) {
      form.reset();
    }
  };

  return (
    <section className="space-y-6">
      <div>
        <h1 className={styles.heading}>
          {banners ? "Offer Banners" : "Customer Reviews"}
        </h1>

        <p className="mt-2 text-sm text-gray-500">
          Manage your {banners ? "store banners" : "customer feedback"}.
        </p>
      </div>

      <ErrorMessage message={error} />

      {/* ADD BANNER */}

      {banners && (
        <form
          onSubmit={addBanner}
          className={`${styles.card} grid gap-4 sm:grid-cols-2`}
        >
          <input
            name="title"
            required
            placeholder="Banner Title"
            className={styles.input}
          />

          <input
            name="link"
            placeholder="Destination Link"
            className={styles.input}
          />

          <input
            name="image"
            type="file"
            accept="image/*"
            required
            className={styles.input}
          />

          <button
            disabled={busy}
            className={styles.button}
          >
            {busy ? "Adding..." : "Add Banner"}
          </button>
        </form>
      )}

      {/* ADMIN LIST */}

      {loading ? (
        <LoadingState />
      ) : items.length ? (
        <div className="space-y-3">
          {items.map((item) => (
            <div
              key={item.id}
              className={`${styles.card} flex flex-col justify-between gap-4 sm:flex-row sm:items-center`}
            >
              <p className="min-w-0 break-words text-sm font-semibold">
                {banners
                  ? item.title
                  : `${item.customer_name} (${item.rating}★): ${item.comment}`}
              </p>

              <div className="flex shrink-0 items-center gap-4">
                {!banners && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      run(`${path}${item.id}/`, {
                        method: "PATCH",
                        body: {
                          is_pinned: !item.is_pinned,
                        },
                      })
                    }
                    className="text-sm font-bold text-[#FF3F6C] disabled:opacity-50"
                  >
                    {item.is_pinned ? "Unpin" : "Pin"}
                  </button>
                )}

                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    if (
                      window.confirm(
                        "Are you sure you want to delete this?"
                      )
                    ) {
                      run(`${path}${item.id}/`, {
                        method: "DELETE",
                      });
                    }
                  }}
                  className="text-sm font-bold text-red-600 disabled:opacity-50"
                >
                  Delete
                </button>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <EmptyState
          message={`No ${banners ? "banners" : "reviews"} found.`}
        />
      )}
    </section>
  );
}

// ==================================================
// PRODUCT VIEWS ANALYTICS
// ==================================================

export function ProductViews({ scope }) {
  const { items, loading, error } = useList(
    `${scope}/analytics/product-views/`
  );

  const sortedItems = [...items].sort(
    (a, b) =>
      (Number(b.view_count) || 0) -
      (Number(a.view_count) || 0)
  );

  return (
    <section className="space-y-6">
      <div>
        <h1 className={styles.heading}>
          Product Visibility
        </h1>

        <p className="mt-2 text-sm text-gray-500">
          Track product views and customer interest.
        </p>
      </div>

      <ErrorMessage message={error} />

      {loading ? (
        <LoadingState />
      ) : sortedItems.length ? (
        <div className="space-y-3">
          {sortedItems.map((product, index) => (
            <div
              key={product.product_id}
              className={`${styles.card} flex items-center justify-between gap-4`}
            >
              <div className="min-w-0">
                <p className="text-xs text-gray-400">
                  Rank #{index + 1}
                </p>

                <p className="mt-1 truncate text-sm font-semibold">
                  {product.product_name}
                </p>
              </div>

              <span className="shrink-0 text-sm font-bold text-[#FF3F6C]">
                {Number(product.view_count) || 0} views
              </span>
            </div>
          ))}
        </div>
      ) : (
        <EmptyState message="No product visibility data available." />
      )}
    </section>
  );
}

// ==================================================
// SUPER ADMIN
// ==================================================

export function SuperAdmin() {
  const {
    items,
    loading,
    error,
  } = useList("tenants/");

  return (
    <main className="mx-auto min-h-screen max-w-5xl space-y-6 p-4 sm:p-6">
      <div>
        <h1 className={styles.heading}>
          Super Admin: Stores
        </h1>

        <p className="mt-2 text-sm text-gray-500">
          Overview of registered stores and tenant status.
        </p>
      </div>

      <ErrorMessage message={error} />

      {loading ? (
        <LoadingState message="Loading stores..." />
      ) : items.length ? (
        <div className="grid gap-4 sm:grid-cols-2">
          {items.map((tenant) => (
            <div
              key={tenant.id}
              className={styles.card}
            >
              <div className="flex items-center justify-between gap-3">
                <h2 className="truncate font-bold">
                  {tenant.name}
                </h2>

                <span className="shrink-0 rounded-full bg-gray-100 px-3 py-1 text-xs font-semibold capitalize text-gray-700 dark:bg-gray-800 dark:text-gray-200">
                  {tenant.status}
                </span>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <EmptyState message="No stores registered yet." />
      )}
    </main>
  );
}
