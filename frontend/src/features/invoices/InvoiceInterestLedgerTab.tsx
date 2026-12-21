import { useTranslation } from "react-i18next";

import { useInvoiceSummary } from "../../api/hooks/invoices";
import { useInvoiceLedger } from "../../api/hooks/ledger";
import { DateText, EmptyState, ErrorNotice, MoneyText, ResponsiveTable } from "../../components/ui";
import { formatPercent } from "../../lib/format";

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

  if (summaryQuery.isLoading || ledgerQuery.isLoading) {
    return (
      <div className="py-8 text-center text-sm text-slate-600" role="status">
        {t("app.loading")}
      </div>
    );
  }

  if (summaryQuery.isError) return <ErrorNotice message={summaryQuery.error.message} />;
  if (ledgerQuery.isError) return <ErrorNotice message={ledgerQuery.error.message} />;

  const interestRows = summaryQuery.data?.interest_schedule?.rows ?? [];
  const ledgerLines = ledgerQuery.data?.lines ?? [];

  return (
    <div className="space-y-6">
      <p className="text-xs font-medium text-slate-600">
        {t("invoices.calculatedByServerNote")}
      </p>

      <section className="rounded-xl border border-slate-200 bg-white overflow-hidden">
        <div className="border-b border-slate-200 px-4 py-3">
          <h2 className="text-base font-semibold text-slate-900">
            {t("invoices.interestTitle")}
          </h2>
        </div>
        {interestRows.length === 0 ? (
          <EmptyState message={t("invoices.noInterestRows")} />
        ) : (
          <ResponsiveTable
            rows={interestRows}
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
                  {t("invoices.bankRate")}: {formatPercent(r.bank_rate)} | {t("invoices.annualRate")}: {formatPercent(r.annual_rate)}
                </p>
                <p>
                  {t("invoices.openingBalance")}: <MoneyText value={r.opening_balance} /> | {t("invoices.interest")}: <MoneyText value={r.interest} /> | {t("invoices.closingBalance")}: <MoneyText value={r.closing_balance} />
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
                render: (l) => l.kind,
              },
              {
                key: "desc",
                header: t("invoices.ledgerDescription"),
                render: (l) => l.description,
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
                  <span>{l.kind}</span>
                </div>
                <p className="text-slate-700">{l.description}</p>
                <p>
                  {t("common.amount")}: <MoneyText value={l.amount} /> | {t("invoices.balanceAfter")}: <MoneyText value={l.balance_after} />
                </p>
              </div>
            )}
          />
        )}
      </section>
    </div>
  );
}
