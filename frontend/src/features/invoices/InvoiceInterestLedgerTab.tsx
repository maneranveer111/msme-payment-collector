import { useTranslation } from "react-i18next";

import { useInvoiceSummary } from "../../api/hooks/invoices";
import { useInvoiceLedger } from "../../api/hooks/ledger";
import { DateText, EmptyState, ErrorNotice, MoneyText, ResponsiveTable } from "../../components/ui";
import { formatDate, formatMoney, formatPercent } from "../../lib/format";
import { translateEnum } from "../../lib/labels";

export function InvoiceInterestLedgerTab({
  businessId,
  invoiceId,
  asOf,
}: {
  businessId: string;
  invoiceId: string;
  asOf: string;
}) {
  const { t } = useTranslation();
  const summaryQuery = useInvoiceSummary(businessId, invoiceId, asOf, true);
  const ledgerQuery = useInvoiceLedger(businessId, invoiceId, asOf, true);

  if (
    (summaryQuery.isLoading && !summaryQuery.data) ||
    (ledgerQuery.isLoading && !ledgerQuery.data)
  ) {
    return (
      <div className="py-8 text-center text-sm text-slate-600" role="status">
        {t("app.loading")}
      </div>
    );
  }

  if (summaryQuery.isError && !summaryQuery.data) {
    return <ErrorNotice message={summaryQuery.error.message} />;
  }
  if (ledgerQuery.isError && !ledgerQuery.data) {
    return <ErrorNotice message={ledgerQuery.error.message} />;
  }

  const workingRows = summaryQuery.data?.interest_working ?? [];
  const legacyRows = summaryQuery.data?.interest_schedule?.rows ?? [];
  const ledgerLines = ledgerQuery.data?.lines ?? [];
  const isUpdating = summaryQuery.isFetching || ledgerQuery.isFetching;

  const formatLedgerDesc = (l: (typeof ledgerLines)[number]) => {
    if (l.kind === "INTEREST" && l.period_start && l.period_end) {
      return t("invoices.ledgerDescInterest", {
        start: formatDate(l.period_start),
        end: formatDate(l.period_end),
      });
    }
    if (l.kind === "PAYMENT") {
      return t("invoices.ledgerDescPayment", {
        int: formatMoney(l.applied_to_interest ?? "0.00").replace(/^₹/, ""),
        prin: formatMoney(l.applied_to_principal ?? "0.00").replace(/^₹/, ""),
      });
    }
    if (l.kind === "PRINCIPAL_ADJUSTMENT" || l.kind === "ADJUSTMENT") {
      return t("invoices.ledgerDescAdjustment");
    }
    if (l.kind === "INTEREST_WAIVER" || l.kind === "WAIVER") {
      return t("invoices.ledgerDescWaiver");
    }
    return l.description;
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs font-medium text-slate-600">
          {t("invoices.calculatedByServerNote")}
        </p>
        {isUpdating && (
          <span
            role="status"
            aria-live="polite"
            className="text-xs font-medium text-slate-500"
          >
            {t("app.updating")}
          </span>
        )}
      </div>

      <section className="rounded-xl border border-slate-200 bg-white overflow-hidden">
        <div className="border-b border-slate-200 px-4 py-3">
          <h2 className="text-base font-semibold text-slate-900">
            {t("invoices.interestTitle")}
          </h2>
        </div>
        {workingRows.length > 0 ? (
          <ResponsiveTable
            rows={workingRows}
            getKey={(r, idx?: number) =>
              `${r.kind}-${r.line_date}-${r.period_start ?? ""}-${r.amount}-${idx ?? 0}`
            }
            columns={[
              {
                key: "period",
                header: t("invoices.period"),
                render: (r) =>
                  r.kind === "INTEREST" && r.period_start && r.period_end ? (
                    <span>
                      <DateText value={r.period_start} /> – <DateText value={r.period_end} />
                    </span>
                  ) : (
                    <DateText value={r.line_date} />
                  ),
              },
              {
                key: "kind",
                header: t("invoices.ledgerKind"),
                render: (r) => (
                  <span>
                    {translateEnum(t, "ledgerKind", r.kind)}
                    {r.kind === "INTEREST" && r.is_partial !== null && r.is_partial !== undefined
                      ? ` (${translateEnum(t, "periodType", r.is_partial ? "partial" : "full")})`
                      : ""}
                  </span>
                ),
              },
              {
                key: "rates",
                header: `${t("invoices.bankRate")} / ${t("invoices.annualRate")}`,
                render: (r) =>
                  r.bank_rate && r.annual_rate
                    ? `${formatPercent(r.bank_rate)} / ${formatPercent(r.annual_rate)}`
                    : "—",
              },
              {
                key: "base",
                header: t("invoices.interestBase"),
                render: (r) =>
                  r.interest_bearing_base ? (
                    <MoneyText value={r.interest_bearing_base} />
                  ) : (
                    "—"
                  ),
              },
              {
                key: "amount",
                header: t("common.amount"),
                render: (r) => <MoneyText value={r.amount} className="font-medium" />,
              },
              {
                key: "split",
                header: t("invoices.appliedSplit"),
                render: (r) =>
                  r.applied_to_interest !== null &&
                  r.applied_to_interest !== undefined &&
                  r.applied_to_principal !== null &&
                  r.applied_to_principal !== undefined ? (
                    <span className="text-xs">
                      <MoneyText value={r.applied_to_interest} /> /{" "}
                      <MoneyText value={r.applied_to_principal} />
                    </span>
                  ) : (
                    "—"
                  ),
              },
              {
                key: "closing",
                header: t("invoices.closingBalance"),
                render: (r) => <MoneyText value={r.balance_after} className="font-semibold" />,
              },
            ]}
            renderMobileCard={(r) => (
              <div className="space-y-1 text-xs">
                <div className="flex justify-between font-semibold text-slate-900">
                  <span>
                    {r.kind === "INTEREST" && r.period_start && r.period_end ? (
                      <>
                        <DateText value={r.period_start} /> – <DateText value={r.period_end} />
                      </>
                    ) : (
                      <DateText value={r.line_date} />
                    )}
                  </span>
                  <span>{translateEnum(t, "ledgerKind", r.kind)}</span>
                </div>
                {r.bank_rate && r.annual_rate && (
                  <p className="text-slate-600">
                    {t("invoices.bankRate")}: {formatPercent(r.bank_rate)} | {t("invoices.annualRate")}:{" "}
                    {formatPercent(r.annual_rate)}
                  </p>
                )}
                <p>
                  {r.interest_bearing_base && (
                    <>
                      {t("invoices.interestBase")}: <MoneyText value={r.interest_bearing_base} /> |{" "}
                    </>
                  )}
                  {t("common.amount")}: <MoneyText value={r.amount} /> |{" "}
                  {t("invoices.closingBalance")}: <MoneyText value={r.balance_after} />
                </p>
              </div>
            )}
          />
        ) : legacyRows.length === 0 ? (
          <EmptyState message={t("invoices.noInterestRows")} />
        ) : (
          <ResponsiveTable
            rows={legacyRows}
            getKey={(r) => `${r.period_start}-${r.period_end}`}
            columns={[
              {
                key: "period",
                header: t("invoices.period"),
                render: (r) => (
                  <span>
                    <DateText value={r.period_start} /> – <DateText value={r.period_end} />
                  </span>
                ),
              },
              {
                key: "bankRate",
                header: t("invoices.bankRate"),
                render: (r) => formatPercent(r.bank_rate),
              },
              {
                key: "annualRate",
                header: t("invoices.annualRate"),
                render: (r) => formatPercent(r.annual_rate),
              },
              {
                key: "opening",
                header: t("invoices.openingBalance"),
                render: (r) => <MoneyText value={r.opening_balance} />,
              },
              {
                key: "interest",
                header: t("invoices.interest"),
                render: (r) => <MoneyText value={r.interest} className="font-medium" />,
              },
              {
                key: "closing",
                header: t("invoices.closingBalance"),
                render: (r) => <MoneyText value={r.closing_balance} className="font-semibold" />,
              },
            ]}
            renderMobileCard={(r) => (
              <div className="space-y-1 text-xs">
                <p className="font-semibold text-slate-900">
                  <DateText value={r.period_start} /> – <DateText value={r.period_end} />
                </p>
                <p className="text-slate-600">
                  {t("invoices.bankRate")}: {formatPercent(r.bank_rate)} | {t("invoices.annualRate")}:{" "}
                  {formatPercent(r.annual_rate)}
                </p>
                <p>
                  {t("invoices.openingBalance")}: <MoneyText value={r.opening_balance} /> |{" "}
                  {t("invoices.interest")}: <MoneyText value={r.interest} /> |{" "}
                  {t("invoices.closingBalance")}: <MoneyText value={r.closing_balance} />
                </p>
              </div>
            )}
          />
        )}
      </section>

      <section className="rounded-xl border border-slate-200 bg-white overflow-hidden">
        <div className="border-b border-slate-200 px-4 py-3">
          <h2 className="text-base font-semibold text-slate-900">
            {t("invoices.ledgerTitle")}
          </h2>
        </div>
        {ledgerLines.length === 0 ? (
          <EmptyState message={t("invoices.noLedgerLines")} />
        ) : (
          <ResponsiveTable
            rows={ledgerLines}
            getKey={(l, idx?: number) => `${l.line_date}-${l.kind}-${l.amount}-${idx ?? l.description}`}
            columns={[
              {
                key: "date",
                header: t("common.date"),
                render: (l) => <DateText value={l.line_date} />,
              },
              {
                key: "kind",
                header: t("invoices.ledgerKind"),
                render: (l) => translateEnum(t, "ledgerKind", l.kind),
              },
              {
                key: "desc",
                header: t("invoices.ledgerDescription"),
                render: (l) => formatLedgerDesc(l),
              },
              {
                key: "amount",
                header: t("common.amount"),
                render: (l) => <MoneyText value={l.amount} />,
              },
              {
                key: "principalAfter",
                header: t("invoices.principalAfter"),
                render: (l) => <MoneyText value={l.principal_after} />,
              },
              {
                key: "interestAfter",
                header: t("invoices.interestAfter"),
                render: (l) => <MoneyText value={l.interest_unpaid_after} />,
              },
              {
                key: "balanceAfter",
                header: t("invoices.balanceAfter"),
                render: (l) => <MoneyText value={l.balance_after} className="font-semibold" />,
              },
            ]}
            renderMobileCard={(l) => (
              <div className="space-y-1 text-xs">
                <div className="flex justify-between font-semibold">
                  <DateText value={l.line_date} />
                  <span>{translateEnum(t, "ledgerKind", l.kind)}</span>
                </div>
                <p className="text-slate-700">{formatLedgerDesc(l)}</p>
                <p>
                  {t("common.amount")}: <MoneyText value={l.amount} /> |{" "}
                  {t("invoices.balanceAfter")}: <MoneyText value={l.balance_after} />
                </p>
              </div>
            )}
          />
        )}
      </section>
    </div>
  );
}
