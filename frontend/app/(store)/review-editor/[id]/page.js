"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Star, Trash2, Upload } from "lucide-react";
import { apiRequest, apiUpload } from "../../../../lib/api";
import StoreShell, {
  StoreEmpty,
  StoreError,
  StoreLoading,
  formatStoreError,
  getStoreList,
  storeBtnPrimary,
  storeBtnSecondary,
  storeInput,
  useStoreToast,
} from "../../../../components/shared/StoreShell";

export default function ReviewEditorPage() {
  const params = useParams();
  const router = useRouter();
  const rawId = params?.id ? String(params.id) : "new";
  const isNew = rawId === "new";
  const { toast, showToast, clearToast } = useStoreToast();

  const [reviewable, setReviewable] = useState([]);
  const [orderItemId, setOrderItemId] = useState("");
  const [rating, setRating] = useState(5);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [imageFile, setImageFile] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      if (isNew) {
        const res = await apiRequest("orders/marketplace/reviewable-items/", {
          method: "GET",
          authenticated: true,
        });
        const list = getStoreList(res);
        setReviewable(list);
        if (list[0]?.order_item_id) setOrderItemId(list[0].order_item_id);
      } else {
        const data = await apiRequest(`catalog/marketplace/my-reviews/${encodeURIComponent(rawId)}/`, {
          method: "GET",
          authenticated: true,
        });
        setRating(Number(data?.rating || 5));
        setTitle(data?.title || "");
        setContent(data?.content || "");
      }
    } catch (err) {
      if (err?.status === 401) {
        router.replace(`/login?redirect=/review-editor/${encodeURIComponent(rawId)}`);
        return;
      }
      setError(formatStoreError(err, "Unable to load review data."));
    } finally {
      setLoading(false);
    }
  }, [isNew, rawId, router]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    if (!content.trim()) {
      setError("Please write your review content.");
      return;
    }

    setBusy(true);
    try {
      let reviewId = isNew ? null : rawId;
      if (isNew) {
        if (!orderItemId) {
          setError("Select a delivered item to review.");
          setBusy(false);
          return;
        }
        const created = await apiRequest("catalog/marketplace/reviews/", {
          method: "POST",
          authenticated: true,
          body: {
            order_item_id: orderItemId,
            rating: Number(rating),
            title: title.trim(),
            content: content.trim(),
          },
        });
        reviewId = created?.id;
      } else {
        await apiRequest(`catalog/marketplace/my-reviews/${encodeURIComponent(rawId)}/`, {
          method: "PATCH",
          authenticated: true,
          body: {
            rating: Number(rating),
            title: title.trim(),
            content: content.trim(),
          },
        });
      }

      if (imageFile && reviewId) {
        const fd = new FormData();
        fd.append("file", imageFile);
        await apiUpload(
          `catalog/marketplace/my-reviews/${encodeURIComponent(reviewId)}/images/`,
          fd,
          "POST"
        );
      }

      showToast(isNew ? "Review submitted!" : "Review updated!");
      router.push("/orders");
    } catch (err) {
      const msg = formatStoreError(err, "Unable to save review.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async () => {
    if (isNew || !window.confirm("Delete this review?")) return;
    setBusy(true);
    try {
      await apiRequest(`catalog/marketplace/my-reviews/${encodeURIComponent(rawId)}/`, {
        method: "DELETE",
        authenticated: true,
      });
      showToast("Review deleted.");
      router.push("/orders");
    } catch (err) {
      showToast(formatStoreError(err, "Unable to delete review."), "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <StoreShell
      title={isNew ? "Write a Product Review" : "Edit Product Review"}
      subtitle="Share honest feedback using plain text (avoid emails or phone numbers)."
      maxWidth="max-w-2xl"
      toast={toast}
      onCloseToast={clearToast}
      actions={
        <Link href="/orders" className={storeBtnSecondary}>
          ← Back to Orders
        </Link>
      }
    >
      <StoreError message={error} onRetry={loadData} />

      {loading ? (
        <StoreLoading label="Loading..." />
      ) : isNew && reviewable.length === 0 ? (
        <StoreEmpty
          title="No delivered items eligible for review"
          description="Once an order is delivered, you can review the product here."
        />
      ) : (
        <form
          onSubmit={handleSubmit}
          className="space-y-5 rounded-2xl border border-gray-100 bg-white p-6 shadow-sm dark:border-gray-800 dark:bg-gray-900"
        >
          {isNew && (
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-gray-500">Product</label>
              <select
                value={orderItemId}
                onChange={(e) => setOrderItemId(e.target.value)}
                className={storeInput}
              >
                {reviewable.map((item) => (
                  <option key={item.order_item_id} value={item.order_item_id}>
                    {item.product_name} ({item.seller_sku})
                  </option>
                ))}
              </select>
            </div>
          )}

          <div>
            <label className="mb-2 block text-xs font-semibold text-gray-500">Rating</label>
            <div className="flex gap-2">
              {[1, 2, 3, 4, 5].map((star) => (
                <button
                  key={star}
                  type="button"
                  onClick={() => setRating(star)}
                  aria-label={`Rate ${star} stars`}
                  className="p-1"
                >
                  <Star
                    size={26}
                    className={
                      star <= rating
                        ? "fill-amber-400 text-amber-400"
                        : "text-gray-300 dark:text-gray-700"
                    }
                  />
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-semibold text-gray-500">Review Title</label>
            <input
              maxLength={150}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Summarize your experience"
              className={storeInput}
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-semibold text-gray-500">Review *</label>
            <textarea
              required
              rows={4}
              maxLength={4000}
              value={content}
              onChange={(e) => setContent(e.target.value)}
              placeholder="Share details about quality, fit, and delivery..."
              className={storeInput}
            />
          </div>

          <div>
            <label className="mb-1.5 flex items-center gap-2 text-xs font-semibold text-gray-500">
              <Upload size={14} /> Attach Photo (optional)
            </label>
            <input
              type="file"
              accept="image/*"
              onChange={(e) => setImageFile(e.target.files?.[0] || null)}
              className={storeInput}
            />
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" disabled={busy} className={storeBtnPrimary}>
              {busy ? "Saving..." : isNew ? "Submit Review" : "Update Review"}
            </button>
            {!isNew && (
              <button
                type="button"
                disabled={busy}
                onClick={handleDelete}
                className="inline-flex items-center gap-1.5 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm font-semibold text-red-600"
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
