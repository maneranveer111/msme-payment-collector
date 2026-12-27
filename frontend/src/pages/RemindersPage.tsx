import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { ApiError } from "../api/client";
import { useBuyers } from "../api/hooks";
import { useInvoices } from "../api/hooks/invoices";
import {
  useGenerateReminders,
  useReminders,
  useTemplateReview,
} from "../api/hooks/reminders";
import type { ReminderResponse } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { translateEnum } from "../lib/labels";
import {
  DateText,
  EmptyState,
  ErrorNotice,
  MoneyText,
  ResponsiveTable,
  StatusChip,
  Tabs,
  type ChipTone,
} from "../components/ui";

export function reminderStatusTone(status: string): ChipTone {
  if (status === "sent") return "green";
  if (status === "approved" || status === "sending") return "blue";
  if (status === "failed") return "red";
  if (status === "cancelled") return "slate";
  return "amber";
}

export function maskRecipient(value: string | null | undefined): string {
  if (!value) return "—";
  const atIdx = value.indexOf("@");
  if (atIdx > 0) {
    return `***${value.slice(atIdx)}`;
  }
  if (value.length > 4) {
    return `******${value.slice(-4)}`;
  }
  return value;
}

const PAGE_SIZE = 20;

export function RemindersPage() {
  const { t } = useTranslation();
  const { activeBusinessId, activeRole } = useAuth();

  const [status, setStatus] = useState<string>("draft");
  const [buyerId, setBuyerId] = useState<string>("");
  const [invoiceId, setInvoiceId] = useState<string>("");
  const [offset, setOffset] = useState(0);
  const [genMessage, setGenMessage] = useState<string | null>(null);
  const [genErr, setGenErr] = useState<string | null>(null);

  const canGenerate = activeRole === "owner" || activeRole === "accountant";

  const templateReviewQuery = useTemplateReview();
  const buyersQuery = useBuyers(activeBusinessId, { limit: 100 });
  const invoicesQuery = useInvoices(activeBusinessId, { limit: 100 });
  const remindersQuery = useReminders(activeBusinessId, {
    status,
    buyerId: buyerId || undefined,
    invoiceId: invoiceId || undefined,
    limit: PAGE_SIZE,
    offset,
  });
  const generateMut = useGenerateReminders(activeBusinessId);

  const items = remindersQuery.data?.items ?? [];
  const total = remindersQuery.data?.total ?? 0;

  const hasUnreviewedInList =
    templateReviewQuery.data &&
    items.some(
      (r) =>
        (r.language === "hi" || r.language === "gu") &&
        templateReviewQuery.data[r.language] === false
    );

  const buyerNameMap = new Map(
    (buyersQuery.data?.items ?? []).map((b) => [b.id, b.name])
  );
  const invoiceNumMap = new Map(
    (invoicesQuery.data?.items ?? []).map((inv) => [inv.id, inv.invoice_number])
  );

  const handleGenerate = async () => {
    setGenErr(null);
    setGenMessage(null);
    try {
      const res = await generateMut.mutateAsync();
      if (res.drafts_created === 0) {
        setGenMessage(t("reminders.nothingDue"));
      } else {
        setGenMessage(t("reminders.createdDraftsCount", { count: res.drafts_created }));
      }
    } catch (err) {
      setGenErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-slate-900">{t("reminders.title")}</h1>
        {canGenerate && (
          <button
            type="button"
            disabled={generateMut.isPending}
            onClick={() => void handleGenerate()}
            className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
          >
            {t("reminders.createTodaysDrafts")}
          </button>
        )}
      </div>

      {genMessage && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-900"
        >
          {genMessage}
        </div>
      )}
      <ErrorNotice message={genErr} />

      {hasUnreviewedInList && (
        <div
          role="note"
          className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900"
        >
          {t("reminders.unreviewedTemplateBanner")}
        </div>
      )}

      <Tabs
        activeKey={status}
        onChange={(next) => {
          setStatus(next);
          setOffset(0);
        }}
        tabs={[
          { key: "draft", label: "Draft" },
          { key: "approved", label: "Approved" },
          { key: "sent", label: "Sent" },
          { key: "failed", label: "Failed" },
          { key: "cancelled", label: "Cancelled" },
        ]}
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="rem-filter-buyer" className="block text-xs font-medium text-slate-600 mb-1">
            {t("invoices.buyer")}
          </label>
          <select
            id="rem-filter-buyer"
            value={buyerId}
            onChange={(e) => {
              setBuyerId(e.target.value);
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
          <label htmlFor="rem-filter-invoice" className="block text-xs font-medium text-slate-600 mb-1">
            {t("invoices.invoiceNumber")}
          </label>
          <select
            id="rem-filter-invoice"
            value={invoiceId}
            onChange={(e) => {
              setInvoiceId(e.target.value);
              setOffset(0);
            }}
            className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">{t("invoices.allStatuses")}</option>
            {(invoicesQuery.data?.items ?? []).map((inv) => (
              <option key={inv.id} value={inv.id}>
                {inv.invoice_number}
              </option>
            ))}
          </select>
        </div>
      </div>

      {remindersQuery.isLoading ? (
        <div className="py-10 text-center text-sm text-slate-600" role="status">
          {t("app.loading")}
        </div>
      ) : remindersQuery.isError ? (
        <ErrorNotice message={remindersQuery.error.message} />
      ) : items.length === 0 ? (
        <EmptyState message={t("reminders.noReminders")} />
      ) : (
        <>
          <ResponsiveTable<ReminderResponse>
            rows={items}
            getKey={(r) => r.id}
            columns={[
              {
                key: "step",
                header: t("reminders.step"),
                render: (r) => (
                  <Link
                    to={`/reminders/${r.id}`}
                    className="inline-flex min-h-11 min-w-11 items-center font-semibold text-blue-700 hover:underline"
                  >
                    {translateEnum(t, "reminderStep", r.step)}
                  </Link>
                ),
              },
              {
                key: "invoice",
                header: t("invoices.invoiceNumber"),
                render: (r) => invoiceNumMap.get(r.invoice_id) ?? r.invoice_id.slice(0, 8),
              },
              {
                key: "buyer",
                header: t("invoices.buyer"),
                render: (r) => buyerNameMap.get(r.buyer_id) ?? r.buyer_id.slice(0, 8),
              },
              {
                key: "channel",
                header: t("reminders.channel"),
                render: (r) => `${r.channel} (${r.language})`,
              },
              {
                key: "amount",
                header: t("invoices.balanceDue"),
                render: (r) => <MoneyText value={r.amount_due} />,
              },
              {
                key: "status",
                header: t("common.status"),
                render: (r) => (
                  <StatusChip
                    label={translateEnum(t, "reminderStatus", r.status)}
                    tone={reminderStatusTone(r.status)}
                  />
                ),
              },
              {
                key: "date",
                header: t("invoices.asOfDate"),
                render: (r) => <DateText value={r.as_of} />,
              },
            ]}
            renderMobileCard={(r) => (
              <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-2 text-sm">
                <div className="flex items-center justify-between gap-2">
                  <Link
                    to={`/reminders/${r.id}`}
                    className="inline-flex min-h-11 min-w-11 items-center font-semibold text-blue-700 hover:underline"
                  >
                    {translateEnum(t, "reminderStep", r.step)} · {r.channel} ({r.language})
                  </Link>
                  <StatusChip
                    label={translateEnum(t, "reminderStatus", r.status)}
                    tone={reminderStatusTone(r.status)}
                  />
                </div>
                <p className="text-xs text-slate-600">
                  {invoiceNumMap.get(r.invoice_id) ?? r.invoice_id.slice(0, 8)} ·{" "}
                  {buyerNameMap.get(r.buyer_id) ?? r.buyer_id.slice(0, 8)}
                </p>
                <div className="flex items-center justify-between text-xs text-slate-700">
                  <MoneyText value={r.amount_due} />
                  <DateText value={r.as_of} />
                </div>
              </div>
            )}
          />

          <div className="flex items-center justify-between text-xs text-slate-600">
            <span>
              {t("common.pageInfo", {
                from: total === 0 ? 0 : offset + 1,
                to: Math.min(offset + PAGE_SIZE, total),
                total,
              })}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 py-1.5 disabled:opacity-40"
              >
                {t("common.prev")}
              </button>
              <button
                type="button"
                disabled={offset + PAGE_SIZE >= total}
                onClick={() => setOffset(offset + PAGE_SIZE)}
                className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 py-1.5 disabled:opacity-40"
              >
                {t("common.next")}
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
