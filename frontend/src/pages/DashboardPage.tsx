import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { useDashboard } from "../api/hooks";
import { useAuth } from "../auth/AuthContext";
import { formatDate, formatMoney } from "../lib/format";

function bucketLabelKey(bucket: string): string {
  switch (bucket) {
    case "NOT_DUE":
      return "dashboard.bucketNotDue";
    case "D1_30":
      return "dashboard.bucketD1_30";
    case "D31_60":
      return "dashboard.bucketD31_60";
    case "D61_90":
      return "dashboard.bucketD61_90";
    default:
      return "dashboard.bucketD90Plus";
  }
}

function limitationBadgeClasses(status: string): string {
  switch (status) {
    case "EXPIRED":
      return "bg-red-100 text-red-800 border-red-200";
    case "WARN_30":
      return "bg-orange-100 text-orange-800 border-orange-200";
    case "WARN_90":
      return "bg-amber-100 text-amber-800 border-amber-200";
    default:
      return "bg-slate-100 text-slate-800 border-slate-200";
  }
}

export function DashboardPage() {
  const { t } = useTranslation();
  const { activeBusinessId, activeRole } = useAuth();
  const dash = useDashboard(activeBusinessId);

  if (dash.isLoading) {
    return (
      <div className="py-12 text-center text-sm text-slate-600" role="status">
        {t("app.loading")}
      </div>
    );
  }

  if (dash.isError) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800"
      >
        {dash.error.message}
      </div>
    );
  }

  const data = dash.data;
  if (!data) return null;

  const isEmpty =
    data.buyers.length === 0 &&
    data.totals.balance_due === "0.00" &&
    data.pending_realisation.count === 0 &&
    data.open_disputes.count === 0 &&
    data.limitation_warnings.length === 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold text-slate-900">{t("dashboard.title")}</h1>
        <span className="text-xs font-medium text-slate-500">
          {t("dashboard.asOf", { date: formatDate(data.as_of) })}
        </span>
      </div>

      {data.truncated && (
        <div
          role="note"
          className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
        >
          {t("dashboard.truncatedNotice")}
        </div>
      )}

      {(data.needs_review_count ?? 0) > 0 && (
        <div
          role="alert"
          className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 flex flex-wrap items-center justify-between gap-2"
        >
          <span>{t("dashboard.needsReviewNotice", { count: data.needs_review_count })}</span>
          <Link
            to="/invoices?status=NEEDS_REVIEW"
            className="inline-flex min-h-11 items-center font-semibold text-amber-950 underline"
          >
            {t("dashboard.viewNeedsReview")}
          </Link>
        </div>
      )}

      {isEmpty ? (
        <section className="rounded-xl border border-slate-200 bg-white p-8 text-center space-y-4">
          <p className="text-base font-medium text-slate-800">
            {t("dashboard.emptyTitle")}
          </p>
          <Link
            to="/buyers"
            className="inline-flex min-h-11 items-center justify-center rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-800"
          >
            {t("dashboard.emptyCta")}
          </Link>
        </section>
      ) : (
        <>
          <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {[
              { label: t("dashboard.principalOutstanding"), value: data.totals.principal_outstanding },
              { label: t("dashboard.interestUnpaid"), value: data.totals.interest_unpaid },
              { label: t("dashboard.balanceDue"), value: data.totals.balance_due },
              { label: t("dashboard.overdueAmount"), value: data.totals.overdue_amount },
              { label: t("dashboard.dueNext7"), value: data.totals.due_next_7_days },
              { label: t("dashboard.dueNext30"), value: data.totals.due_next_30_days },
            ].map((card) => (
              <div
                key={card.label}
                className="rounded-xl border border-slate-200 bg-white p-4 space-y-1"
              >
                <p className="text-xs font-medium text-slate-500">{card.label}</p>
                <p className="text-xl font-bold text-slate-900">{formatMoney(card.value)}</p>
              </div>
            ))}
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
            <h2 className="text-base font-semibold text-slate-900">
              {t("dashboard.ageingTitle")}
            </h2>
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
              {data.ageing_buckets.map((b) => (
                <div
                  key={b.bucket}
                  className="rounded-lg border border-slate-100 bg-slate-50 p-3 space-y-1"
                >
                  <p className="text-xs font-medium text-slate-600">
                    {t(bucketLabelKey(b.bucket))}
                  </p>
                  <p className="text-sm font-bold text-slate-900">{formatMoney(b.amount)}</p>
                  <p className="text-xs text-slate-500">
                    {t("dashboard.invoiceCount", { count: b.count })}
                  </p>
                </div>
              ))}
            </div>
          </section>

          <section className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-2">
              <h2 className="text-sm font-semibold text-slate-900">
                {t("dashboard.receivedLast30")}
              </h2>
              <p className="text-lg font-bold text-slate-900">
                {formatMoney(data.received_last_30_days.total)}
              </p>
              <div className="text-xs text-slate-600 space-y-0.5">
                <p>
                  {t("dashboard.verified")}: {formatMoney(data.received_last_30_days.verified)}
                </p>
                <p>
                  {t("dashboard.unverified")}: {formatMoney(data.received_last_30_days.unverified)}
                </p>
              </div>
            </div>

            <Link
              to="/payments?state=DEPOSITED"
              className="rounded-xl border border-slate-200 bg-white p-4 space-y-2 hover:border-blue-300 block"
            >
              <h2 className="text-sm font-semibold text-slate-900">
                {t("dashboard.pendingCheques")}
              </h2>
              <p className="text-lg font-bold text-slate-900">
                {formatMoney(data.pending_realisation.amount)}
              </p>
              <p className="text-xs text-slate-600">
                {t("dashboard.invoiceCount", { count: data.pending_realisation.count })}
              </p>
            </Link>

            <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-2">
              <h2 className="text-sm font-semibold text-slate-900">
                {t("dashboard.openDisputes")}
              </h2>
              <p className="text-lg font-bold text-slate-900">
                {formatMoney(data.open_disputes.amount)}
              </p>
              <p className="text-xs text-slate-600">
                {t("dashboard.invoiceCount", { count: data.open_disputes.count })}
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-2">
              <h2 className="text-sm font-semibold text-slate-900">
                {t("dashboard.promisesTitle")}
              </h2>
              <div className="text-sm text-slate-700 space-y-1">
                <p>
                  {t("dashboard.promisesDue7")}:{" "}
                  <span className="font-semibold">{data.promises_due_next_7_days}</span>
                </p>
                <p>
                  {t("dashboard.promisesMissed")}:{" "}
                  <span className="font-semibold text-red-700">{data.missed_promises}</span>
                </p>
              </div>
            </div>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-2">
            <h2 className="text-base font-semibold text-slate-900">
              {t("dashboard.expectedIncomingTitle")}
            </h2>
            <div className="flex flex-wrap gap-6 items-baseline">
              <p className="text-xl font-bold text-emerald-700">
                {formatMoney(data.expected_incoming_next_30_days)}
              </p>
              <p className="text-xs text-slate-600">
                {t("dashboard.excludedUnknownDelay")}:{" "}
                <span className="font-semibold">
                  {formatMoney(data.excluded_unknown_delay_amount)}
                </span>
              </p>
            </div>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
            <h2 className="text-base font-semibold text-slate-900">
              {t("dashboard.limitationTitle")}
            </h2>
            {data.limitation_warnings.length === 0 ? (
              <p className="text-sm text-slate-500">
                {t("dashboard.noLimitationWarnings")}
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-slate-200 text-xs text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">{t("nav.invoices")}</th>
                      <th className="py-2 pr-3">{t("dashboard.buyerName")}</th>
                      <th className="py-2 pr-3">{t("dashboard.balanceDue")}</th>
                      <th className="py-2 pr-3">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.limitation_warnings.map((w) => (
                      <tr key={w.invoice_id}>
                        <td className="py-2 pr-3 font-medium">
                          <Link
                            to={`/invoices/${w.invoice_id}`}
                            className="text-blue-700 hover:underline"
                          >
                            {w.invoice_number}
                          </Link>
                        </td>
                        <td className="py-2 pr-3">{w.buyer_name}</td>
                        <td className="py-2 pr-3">{formatMoney(w.balance_due)}</td>
                        <td className="py-2 pr-3">
                          <span
                            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${limitationBadgeClasses(w.status)}`}
                          >
                            <span>{w.status}</span>
                            <span>({t("dashboard.daysLeft", { days: w.days_left })})</span>
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {activeRole !== "staff" && (
              <div className="pt-2">
                <Link
                  to="/claims"
                  className="inline-flex min-h-11 items-center text-xs font-medium text-blue-700 hover:underline"
                >
                  {t("claims.title")} →
                </Link>
              </div>
            )}
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
            <h2 className="text-base font-semibold text-slate-900">
              {t("dashboard.buyersTitle")}
            </h2>
            {data.buyers.length === 0 ? (
              <p className="text-sm text-slate-500">{t("dashboard.noBuyersYet")}</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-slate-200 text-xs text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">{t("dashboard.buyerName")}</th>
                      <th className="py-2 pr-3">{t("dashboard.pending")}</th>
                      <th className="py-2 pr-3">{t("dashboard.overdue")}</th>
                      <th className="py-2 pr-3">{t("dashboard.oldestOverdue")}</th>
                      <th className="py-2 pr-3">{t("dashboard.avgDelay")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.buyers.map((b) => (
                      <tr key={b.buyer_id}>
                        <td className="py-2 pr-3 font-medium">
                          <Link
                            to={`/buyers/${b.buyer_id}`}
                            className="text-blue-700 hover:underline"
                          >
                            {b.buyer_name}
                          </Link>
                          {b.relationship_sensitive && (
                            <span className="ml-2 inline-block rounded bg-amber-100 px-1.5 py-0.5 text-[11px] font-medium text-amber-800">
                              {t("dashboard.sensitive")}
                            </span>
                          )}
                        </td>
                        <td className="py-2 pr-3">{formatMoney(b.pending)}</td>
                        <td className="py-2 pr-3">{formatMoney(b.overdue)}</td>
                        <td className="py-2 pr-3">{b.oldest_days_overdue}</td>
                        <td className="py-2 pr-3">
                          {b.average_actual_delay !== null
                            ? `${b.average_actual_delay} (${t("dashboard.samples", { count: b.delay_sample_count })})`
                            : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      <footer className="text-xs text-slate-500 pt-2 border-t border-slate-200">
        {t("app.notLegalAdvice")}
      </footer>
    </div>
  );
}
