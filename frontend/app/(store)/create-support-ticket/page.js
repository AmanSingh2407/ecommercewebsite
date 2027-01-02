"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiRequest } from "../../../lib/api";
import StoreShell, {
  StoreError,
  formatStoreError,
  storeBtnPrimary,
  storeBtnSecondary,
  storeInput,
  useStoreToast,
} from "../../../components/shared/StoreShell";

const CATEGORIES = ["ORDER", "PAYMENT", "RETURN", "PAYOUT", "LISTING", "OTHER"];

export default function CreateSupportTicketPage() {
  const router = useRouter();
  const { toast, showToast, clearToast } = useStoreToast();

  const [category, setCategory] = useState("ORDER");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    if (!subject.trim() || !body.trim()) {
      setError("Subject and description are required.");
      return;
    }

    setBusy(true);
    try {
      const created = await apiRequest("support/tickets/", {
        method: "POST",
        authenticated: true,
        body: {
          category,
          subject: subject.trim(),
          body: body.trim(),
        },
      });
      showToast("Support ticket created!");
      if (created?.id) {
        router.push(`/support-chat?ticketId=${encodeURIComponent(created.id)}`);
      } else {
        router.push("/support-inbox");
      }
    } catch (err) {
      if (err?.status === 401) {
        router.replace("/login?redirect=/create-support-ticket");
        return;
      }
      const msg = formatStoreError(err, "Unable to create ticket.");
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <StoreShell
      title="Create Support Ticket"
      subtitle="Describe your issue and our team will respond shortly."
      maxWidth="max-w-2xl"
      toast={toast}
      onCloseToast={clearToast}
      actions={
        <Link href="/support-inbox" className={storeBtnSecondary}>
          ← Back to Inbox
        </Link>
      }
    >
      <StoreError message={error} />

      <form
        onSubmit={handleSubmit}
        className="space-y-4 rounded-2xl border border-gray-100 bg-white p-6 shadow-sm dark:border-gray-800 dark:bg-gray-900"
      >
        <div>
          <label className="mb-1.5 block text-xs font-semibold text-gray-500">Category</label>
          <select value={category} onChange={(e) => setCategory(e.target.value)} className={storeInput}>
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-1.5 block text-xs font-semibold text-gray-500">Subject *</label>
          <input
            required
            maxLength={160}
            value={subject}
            onChange={(e) => setSubject(e.target.value)}
            placeholder="Brief summary of your issue"
            className={storeInput}
          />
        </div>

        <div>
          <label className="mb-1.5 block text-xs font-semibold text-gray-500">Message *</label>
          <textarea
            required
            rows={5}
            maxLength={6000}
            value={body}
            onChange={(e) => setBody(e.target.value)}
            placeholder="Provide order number or details so we can help faster..."
            className={storeInput}
          />
        </div>

        <button type="submit" disabled={busy} className={storeBtnPrimary}>
          {busy ? "Submitting..." : "Submit Ticket"}
        </button>
      </form>
    </StoreShell>
  );
}
