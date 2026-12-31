import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";

import { useBuyers } from "../api/hooks";
import { usePayments } from "../api/hooks/payments";
import type { PaymentResponse } from "../api/types";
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

export function paymentStateTone(state: string): ChipTone {
  switch (state) {
    case "EFFECTIVE":
      return "green";
    case "BOUNCED":
    case "REVERSED":
      return "red";
    case "DEPOSITED":
    case "RECEIVED":
      return "amber";
    default:
      return "slate";
  }
}

export function PaymentsPage() {
  const { t } = useTranslation();
  const { activeBusinessId } = useAuth();
  const [searchParams] = useSearchParams();

  const [buyerFilter, setBuyerFilter] = useState(searchParams.get("buyer_id") ?? "");
  const [modeFilter, setModeFilter] = useState(searchParams.get("mode") ?? "");
  const [stateFilter, setStateFilter] = useState(searchParams.get("state") ?? "");
  const [verifiedFilter, setVerifiedFilter] = useState(searchParams.get("verified") ?? "");
  const [offset, setOffset] = useState(0);

  const buyersQuery = useBuyers(activeBusinessId, {
    limit: 200,
    offset: 0,
    includeArchived: true,
  });
  const buyerNameMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const b of buyersQuery.data?.items ?? []) {
      map.set(b.id, b.name);
    }
    return map;
  }, [buyersQuery.data]);

  const paymentsQuery = usePayments(activeBusinessId, {
    buyerId: buyerFilter || undefined,
    mode: modeFilter || undefined,
    state: stateFilter || undefined,
    verified: verifiedFilter || undefined,
    limit: PAGE_LIMIT,
    offset,
  });

  const items = paymentsQuery.data?.items ?? [];
  const total = paymentsQuery.data?.total ?? 0;
  const fromIdx = total === 0 ? 0 : offset + 1;
  const toIdx = Math.min(offset + PAGE_LIMIT, total);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold text-slate-900">{t("payments.title")}</h1>
        <Link
          to="/payments/new"
          className="min-h-11 inline-flex items-center rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
        >
          {t("payments.newPayment")}
        </Link>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <div>
          <label htmlFor="pmt-buyer-filter" className="sr-only">
            {t("invoices.allBuyers")}
          </label>
          <select
            id="pmt-buyer-filter"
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
          <label htmlFor="pmt-mode-filter" className="sr-only">
            {t("payments.allModes")}
          </label>
          <select
            id="pmt-mode-filter"
            value={modeFilter}
            onChange={(e) => {
              setModeFilter(e.target.value);
              setOffset(0);
            }}
            className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">{t("payments.allModes")}</option>
            {["cash", "cheque", "upi", "neft_rtgs", "other"].map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="pmt-state-filter" className="sr-only">
            {t("payments.allStates")}
          </label>
          <select
            id="pmt-state-filter"
            value={stateFilter}
            onChange={(e) => {
              setStateFilter(e.target.value);
              setOffset(0);
            }}
            className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">{t("payments.allStates")}</option>
            {["RECEIVED", "DEPOSITED", "EFFECTIVE", "BOUNCED", "REVERSED"].map((s) => (
              <option key={s} value={s}>
                {translateEnum(t, "paymentState", s)}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="pmt-ver-filter" className="sr-only">
            {t("payments.allVerified")}
          </label>
          <select
            id="pmt-ver-filter"
            value={verifiedFilter}
            onChange={(e) => {
              setVerifiedFilter(e.target.value);
              setOffset(0);
            }}
            className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">{t("payments.allVerified")}</option>
            <option value="true">{t("payments.verifiedOnly")}</option>
            <option value="false">{t("payments.unverifiedOnly")}</option>
          </select>
        </div>
      </div>

      {paymentsQuery.isLoading ? (
        <div className="py-10 text-center text-sm text-slate-600" role="status">
          {t("app.loading")}
        </div>
      ) : paymentsQuery.isError ? (
        <ErrorNotice message={paymentsQuery.error.message} />
      ) : items.length === 0 ? (
        <EmptyState message={t("payments.empty")} />
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
          <ResponsiveTable<PaymentResponse>
            rows={items}
            getKey={(r) => r.id}
            columns={[
              {
                key: "buyer",
                header: t("invoices.buyer"),
                render: (r) => (
                  <Link
                    to={`/payments/${r.id}`}
                    className="inline-flex min-h-11 min-w-11 items-center font-medium text-blue-700 hover:underline"
                  >
                    {buyerNameMap.get(r.buyer_id) ?? r.buyer_id}
                  </Link>
                ),
              },
              {
                key: "mode",
                header: t("payments.mode"),
                render: (r) => translateEnum(t, "paymentMode", r.mode),
              },
              {
                key: "date",
                header: t("payments.receivedOn"),
                render: (r) => <DateText value={r.received_on} />,
              },
              {
                key: "amount",
                header: t("common.amount"),
                render: (r) => <MoneyText value={r.amount} className="font-semibold" />,
              },
              {
                key: "state",
                header: t("common.status"),
                render: (r) => (
                  <div className="flex flex-wrap gap-1.5">
                    <StatusChip
                      label={translateEnum(t, "paymentState", r.state)}
                      tone={paymentStateTone(r.state)}
                    />
                    <StatusChip
                      label={
                        r.verified
                          ? t("payments.verifiedOnly")
                          : t("payments.unverifiedOnly")
                      }
                      tone={r.verified ? "green" : "slate"}
                    />
                  </div>
                ),
              },
            ]}
            renderMobileCard={(r) => (
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <Link
                    to={`/payments/${r.id}`}
                    className="inline-flex min-h-11 min-w-11 items-center font-semibold text-blue-700 hover:underline"
                  >
                    {buyerNameMap.get(r.buyer_id) ?? r.buyer_id}
                  </Link>
                  <MoneyText value={r.amount} className="font-bold text-slate-900" />
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <StatusChip
                    label={translateEnum(t, "paymentState", r.state)}
                    tone={paymentStateTone(r.state)}
                  />
                  <StatusChip
                    label={
                      r.verified
                        ? t("payments.verifiedOnly")
                        : t("payments.unverifiedOnly")
                    }
                    tone={r.verified ? "green" : "slate"}
                  />
                  <span className="text-xs text-slate-500">
                    {r.mode} · <DateText value={r.received_on} />
                  </span>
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
