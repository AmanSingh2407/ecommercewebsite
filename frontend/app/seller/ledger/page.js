"use client";

import { useCallback, useEffect, useState } from "react";
import { apiRequest } from "../../../lib/api";
import {
  Card,
  EmptyState,
  ErrorAlert,
  LoadingState,
  PageHeader,
  StatusBadge,
  ToastBanner,
  extractList,
  formatDate,
  formatError,
  formatMoney,
  inputClass,
  useToast,
} from "../../../components/seller/SellerUI";

export default function SellerLedgerPage() {
  const { toast, showToast, clearToast } = useToast();

  const [transactions, setTransactions] = useState([]);
  const [selectedId, setSelectedId] = useState("");
  const [selectedDetail, setSelectedDetail] = useState(null);
  const [balances, setBalances] = useState([]);
  const [currencyFilter, setCurrencyFilter] = useState("INR");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadLedger = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ page: "1", page_size: "50" });
      if (currencyFilter) qs.set("currency", currencyFilter);

      const [txRes, balRes] = await Promise.allSettled([
        apiRequest(`vendor/finance/transactions/?${qs.toString()}`, {
          method: "GET",
          authenticated: true,
        }),
        apiRequest(`vendor/finance/balances/?currency=${encodeURIComponent(currencyFilter)}`, {
          method: "GET",
          authenticated: true,
        }),
      ]);

      if (txRes.status === "fulfilled") {
        setTransactions(extractList(txRes.value));
      } else {
        const msg = formatError(txRes.reason, "Unable to load ledger transactions.");
        setError(msg);
        showToast(msg, "error");
      }

      if (balRes.status === "fulfilled") {
        const b = balRes.value;
        setBalances(Array.isArray(b?.results) ? b.results : Array.isArray(b?.balances) ? b.balances : []);
      }
    } finally {
      setLoading(false);
    }
  }, [currencyFilter, showToast]);

  useEffect(() => {
    loadLedger();
  }, [loadLedger]);

  const openTransaction = async (id) => {
    if (selectedId === id) {
      setSelectedId("");
      setSelectedDetail(null);
      return;
    }
    setSelectedId(id);
    setSelectedDetail(null);
    try {
      const detail = await apiRequest(
        `vendor/finance/transactions/${encodeURIComponent(id)}/`,
        { method: "GET", authenticated: true }
      );
      setSelectedDetail(detail);
    } catch (err) {
      showToast(formatError(err, "Unable to load journal entries."), "error");
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHeader
        title="Ledger (Read-Only)"
        subtitle="Immutable sealed financial journal entries for your seller account."
        onRefresh={loadLedger}
        refreshing={loading}
        actions={
          <select
            value={currencyFilter}
            onChange={(e) => setCurrencyFilter(e.target.value)}
            aria-label="Currency filter"
            className={`${inputClass} w-auto`}
          >
            <option value="INR">INR</option>
            <option value="USD">USD</option>
          </select>
        }
      />

      <ErrorAlert message={error} onRetry={loadLedger} />

      {balances.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-3">
          {balances.map((b, i) => (
            <Card key={b.account_code || i}>
              <p className="text-xs font-semibold uppercase text-gray-400">
                {b.account_code || "Balance"}
              </p>
              <p className="mt-2 text-2xl font-bold text-gray-900">
                {formatMoney(b.balance ?? b.amount ?? 0, b.currency || currencyFilter)}
              </p>
            </Card>
          ))}
        </div>
      )}

      <Card title="Journal Transactions" subtitle={`${transactions.length} sealed transaction(s)`}>
        {loading ? (
          <LoadingState label="Loading ledger..." />
        ) : transactions.length === 0 ? (
          <EmptyState
            title="No ledger transactions yet"
            description="Sealed accounting entries will appear here once financial postings are enabled."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[700px] text-left text-sm">
              <thead className="border-b border-gray-100 bg-gray-50 text-xs uppercase text-gray-500">
                <tr>
                  <th className="px-4 py-3">Transaction ID</th>
                  <th className="px-4 py-3">Effect</th>
                  <th className="px-4 py-3">Currency</th>
                  <th className="px-4 py-3">Effective At</th>
                  <th className="px-4 py-3">Recorded At</th>
                  <th className="px-4 py-3 text-right">Entries</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {transactions.map((tx) => (
                  <tr key={tx.id} className="hover:bg-gray-50/70">
                    <td className="px-4 py-3 font-mono text-xs text-gray-700">{tx.id}</td>
                    <td className="px-4 py-3">
                      <StatusBadge value={tx.effect} />
                    </td>
                    <td className="px-4 py-3 text-gray-600">{tx.currency}</td>
                    <td className="px-4 py-3 text-gray-600">{formatDate(tx.effective_at)}</td>
                    <td className="px-4 py-3 text-gray-600">{formatDate(tx.recorded_at)}</td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => openTransaction(tx.id)}
                        className="text-xs font-semibold text-red-500 hover:underline"
                      >
                        {selectedId === tx.id ? "Hide" : "View Entries"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {selectedDetail && (
        <Card title="Transaction Journal Entries" subtitle={selectedDetail.id}>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-gray-100 bg-gray-50 text-xs uppercase text-gray-500">
                <tr>
                  <th className="px-4 py-2.5">Account Code</th>
                  <th className="px-4 py-2.5">Side</th>
                  <th className="px-4 py-2.5 text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {(selectedDetail.entries || []).map((entry) => (
                  <tr key={entry.id}>
                    <td className="px-4 py-2.5 font-mono text-xs">{entry.account_code}</td>
                    <td className="px-4 py-2.5">
                      <StatusBadge value={entry.side} />
                    </td>
                    <td className="px-4 py-2.5 text-right font-semibold">
                      {formatMoney(entry.amount, selectedDetail.currency)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <ToastBanner toast={toast} onClose={clearToast} />
    </div>
  );
}
