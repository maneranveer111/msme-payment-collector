import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";

import { useBuyers } from "../api/hooks";
import { useInvoices } from "../api/hooks/invoices";
import type { InvoiceResponse } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { translateEnum } from "../lib/labels";
import {
  DateText,
  EmptyState,
  ErrorNotice,
  MoneyText,
  ResponsiveTable,
  StatusChip,
  type ChipTone,
} from "../components/ui";

const PAGE_LIMIT = 20;

const STATUS_OPTIONS = [
  "DRAFT",
  "AWAITING_ACCEPTANCE",
  "ACCEPTED_NOT_DUE",
  "OVERDUE",
  "PART_PAID",
  "DISPUTED",
  "CLAIM_FILED",
  "WRITTEN_OFF",
  "SETTLED",
  "CANCELLED",
  "NEEDS_REVIEW",
];

export function invoiceStatusTone(status: string | null | undefined): ChipTone {
  switch (status) {
    case "SETTLED":
      return "green";
    case "OVERDUE":
    case "CANCELLED":
      return "red";
    case "DISPUTED":
    case "AWAITING_ACCEPTANCE":
    case "NEEDS_REVIEW":
      return "amber";
    case "PART_PAID":
    case "CLAIM_FILED":
      return "blue";
    default:
      return "slate";
  }
}

export function InvoicesPage() {
  const { t } = useTranslation();
  const { activeBusinessId } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();

  const [searchInput, setSearchInput] = useState(searchParams.get("search") ?? "");
  const [debouncedSearch, setDebouncedSearch] = useState(searchParams.get("search") ?? "");
  const [statusFilter, setStatusFilter] = useState(searchParams.get("status") ?? "");
  const [buyerFilter, setBuyerFilter] = useState(searchParams.get("buyer_id") ?? "");
  const [fyFilter, setFyFilter] = useState(searchParams.get("financial_year") ?? "");
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const id = window.setTimeout(() => {
      setDebouncedSearch(searchInput);
      setOffset(0);
    }, 250);
    return () => window.clearTimeout(id);
  }, [searchInput]);

  useEffect(() => {
    const next = new URLSearchParams();
    if (debouncedSearch.trim()) next.set("search", debouncedSearch.trim());
    if (statusFilter) next.set("status", statusFilter);
    if (buyerFilter) next.set("buyer_id", buyerFilter);
    if (fyFilter.trim()) next.set("financial_year", fyFilter.trim());
    setSearchParams(next, { replace: true });
  }, [debouncedSearch, statusFilter, buyerFilter, fyFilter, setSearchParams]);

  const buyersQuery = useBuyers(activeBusinessId, { limit: 200, offset: 0, includeArchived: true });
  const buyerNameMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const b of buyersQuery.data?.items ?? []) {
      map.set(b.id, b.name);
    }
    return map;
  }, [buyersQuery.data]);

  const invoicesQuery = useInvoices(activeBusinessId, {
    limit: PAGE_LIMIT,
    offset,
    search: debouncedSearch,
    status: statusFilter || undefined,
    buyerId: buyerFilter || undefined,
    financialYear: fyFilter || undefined,
  });

  const items = invoicesQuery.data?.items ?? [];
  const total = invoicesQuery.data?.total ?? 0;
  const fromIdx = total === 0 ? 0 : offset + 1;
  const toIdx = Math.min(offset + PAGE_LIMIT, total);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold text-slate-900">{t("invoices.title")}</h1>
        <div className="flex flex-wrap gap-2">
          <Link
            to="/invoices/import"
            className="min-h-11 inline-flex items-center rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
          >
            {t("invoices.importCsv")}
          </Link>
          <Link
            to="/invoices/new"
            className="min-h-11 inline-flex items-center rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
          >
            {t("invoices.newInvoice")}
          </Link>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <div>
          <label htmlFor="inv-search" className="sr-only">
            {t("invoices.searchPlaceholder")}
          </label>
          <input
            id="inv-search"
            type="search"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder={t("invoices.searchPlaceholder")}
            className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label htmlFor="inv-status-filter" className="sr-only">
            {t("invoices.allStatuses")}
          </label>
          <select
            id="inv-status-filter"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setOffset(0);
            }}
            className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">{t("invoices.allStatuses")}</option>
            {STATUS_OPTIONS.map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="inv-buyer-filter" className="sr-only">
            {t("invoices.allBuyers")}
          </label>
          <select
            id="inv-buyer-filter"
            value={buyerFilter}
            onChange={(e) => {
              setBuyerFilter(e.target.value);
              setOffset(0);
            }}
            className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">{t("invoices.allBuyers")}</option>
            {(buyersQuery.data?.items ?? []).map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="inv-fy-filter" className="sr-only">
            {t("invoices.fyPlaceholder")}
          </label>
          <input
            id="inv-fy-filter"
            type="text"
            value={fyFilter}
            onChange={(e) => {
              setFyFilter(e.target.value);
              setOffset(0);
            }}
            placeholder={t("invoices.fyPlaceholder")}
            className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          />
        </div>
      </div>

      {invoicesQuery.isLoading ? (
        <div className="py-10 text-center text-sm text-slate-600" role="status">
          {t("app.loading")}
        </div>
      ) : invoicesQuery.isError ? (
        <ErrorNotice message={invoicesQuery.error.message} />
      ) : items.length === 0 ? (
        <EmptyState message={t("invoices.empty")} />
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
          <ResponsiveTable<InvoiceResponse>
            rows={items}
            getKey={(r) => r.id}
            columns={[
              {
                key: "number",
                header: t("invoices.invoiceNumber"),
                render: (r) => (
                  <Link
                    to={`/invoices/${r.id}`}
                    className="inline-flex min-h-11 min-w-11 items-center font-medium text-blue-700 hover:underline"
                  >
                    {r.invoice_number}
                  </Link>
                ),
              },
              {
                key: "buyer",
                header: t("invoices.buyer"),
                render: (r) => buyerNameMap.get(r.buyer_id) ?? r.buyer_id,
              },
              {
                key: "date",
                header: t("invoices.invoiceDate"),
                render: (r) => <DateText value={r.invoice_date} />,
              },
              {
                key: "total",
                header: t("invoices.totalAmount"),
                render: (r) => <MoneyText value={r.total_amount} className="font-medium" />,
              },
              {
                key: "status",
                header: t("common.status"),
                render: (r) => (
                  <StatusChip
                    label={translateEnum(t, "invoiceStatus", r.status ?? "DRAFT")}
                    tone={invoiceStatusTone(r.status)}
                  />
                ),
              },
            ]}
            renderMobileCard={(r) => (
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <Link
                    to={`/invoices/${r.id}`}
                    className="inline-flex min-h-11 min-w-11 items-center font-semibold text-blue-700 hover:underline"
                  >
                    {r.invoice_number}
                  </Link>
                  <StatusChip
                    label={translateEnum(t, "invoiceStatus", r.status ?? "DRAFT")}
                    tone={invoiceStatusTone(r.status)}
                  />
                </div>
                <p className="text-sm text-slate-700">
                  {buyerNameMap.get(r.buyer_id) ?? r.buyer_id}
                </p>
                <div className="flex items-center justify-between text-xs text-slate-600">
                  <DateText value={r.invoice_date} />
                  <MoneyText value={r.total_amount} className="text-sm font-bold text-slate-900" />
                </div>
              </div>
            )}
          />

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 px-4 py-3 text-xs text-slate-600">
            <span>{t("common.pageInfo", { from: fromIdx, to: toIdx, total })}</span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_LIMIT))}
                className="min-h-11 rounded-lg border border-slate-300 px-3 py-1.5 font-medium disabled:opacity-50"
              >
                {t("common.prev")}
              </button>
              <button
                type="button"
                disabled={offset + PAGE_LIMIT >= total}
                onClick={() => setOffset(offset + PAGE_LIMIT)}
                className="min-h-11 rounded-lg border border-slate-300 px-3 py-1.5 font-medium disabled:opacity-50"
              >
                {t("common.next")}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
