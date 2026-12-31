import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ApiError } from "../api/client";
import {
  useAmendInvoice,
  useCancelInvoice,
  useConfirmInvoice,
  useInvoiceSummary,
} from "../api/hooks/invoices";
import { useAuth } from "../auth/AuthContext";
import { translateEnum } from "../lib/labels";
import {
  DateInput,
  DateText,
  Dialog,
  ErrorNotice,
  MoneyText,
  StatusChip,
  Tabs,
  type ChipTone,
} from "../components/ui";
import { InvoiceAcceptanceTab } from "../features/invoices/InvoiceAcceptanceTab";
import { InvoiceAcknowledgementsTab } from "../features/invoices/InvoiceAcknowledgementsTab";
import { InvoiceAdjustmentsTab } from "../features/invoices/InvoiceAdjustmentsTab";
import { InvoiceDisputesTab } from "../features/invoices/InvoiceDisputesTab";
import { InvoiceDocumentsTab } from "../features/invoices/InvoiceDocumentsTab";
import { InvoiceInterestLedgerTab } from "../features/invoices/InvoiceInterestLedgerTab";
import { InvoicePromisesTab } from "../features/invoices/InvoicePromisesTab";
import { InvoiceRemindersTab } from "../features/invoices/InvoiceRemindersTab";
import { useWriteOffInvoice } from "../api/hooks/reminders";
import { formatMoney } from "../lib/format";
import { invoiceStatusTone } from "./InvoicesPage";

function todayIstIso(): string {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(
      new Date()
    );
  } catch {
    return new Date().toISOString().slice(0, 10);
  }
}

function eligibilityTone(elig: string): ChipTone {
  if (elig === "ELIGIBLE") return "green";
  if (elig === "UNCERTAIN") return "amber";
  return "red";
}

export function InvoiceDetailPage() {
  const { t } = useTranslation();
  const { invoiceId } = useParams();
  const navigate = useNavigate();
  const { activeBusinessId, activeRole } = useAuth();

  const [asOf, setAsOf] = useState<string>(todayIstIso);
  const [activeTab, setActiveTab] = useState("overview");
  const [actionErr, setActionErr] = useState<string | null>(null);

  const [confirmOpen, setConfirmOpen] = useState(false);
  const [understandChecked, setUnderstandChecked] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [cancelReason, setCancelReason] = useState("");
  const [writeOffOpen, setWriteOffOpen] = useState(false);
  const [writeOffDate, setWriteOffDate] = useState(todayIstIso);
  const [writeOffReason, setWriteOffReason] = useState("");

  const summaryQuery = useInvoiceSummary(activeBusinessId, invoiceId, asOf, true);
  const confirmInv = useConfirmInvoice(activeBusinessId, invoiceId ?? "");
  const cancelInv = useCancelInvoice(activeBusinessId, invoiceId ?? "");
  const amendInv = useAmendInvoice(activeBusinessId, invoiceId ?? "");
  const writeOffInv = useWriteOffInvoice(activeBusinessId, invoiceId ?? "");

  if (summaryQuery.isLoading && !summaryQuery.data) {
    return (
      <div className="py-10 text-center text-sm text-slate-600" role="status">
        {t("app.loading")}
      </div>
    );
  }

  if (summaryQuery.isError && !summaryQuery.data) {
    return (
      <div className="space-y-4">
        <Link
          to="/invoices"
          className="inline-flex min-h-11 items-center text-sm font-medium text-blue-700 hover:underline"
        >
          ← {t("invoices.backToList")}
        </Link>
        <ErrorNotice message={summaryQuery.error.message} />
      </div>
    );
  }

  const summary = summaryQuery.data;
  if (!summary || !activeBusinessId || !invoiceId) return null;

  const inv = summary.invoice;
  const isDraft = !inv.confirmed_at && !inv.cancelled_at;
  const isConfirmed = Boolean(inv.confirmed_at) && !inv.cancelled_at;
  const isCancelled = Boolean(inv.cancelled_at);
  const isOwner = activeRole === "owner";
  const canConfirmOrAmend = activeRole === "owner" || activeRole === "accountant";

  const eligResult = summary.eligibility.eligibility;
  const needsAck =
    eligResult === "UNCERTAIN" || eligResult === "LIKELY_NOT_ELIGIBLE";

  const handleConfirm = async () => {
    setActionErr(null);
    try {
      await confirmInv.mutateAsync();
      setConfirmOpen(false);
      setUnderstandChecked(false);
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleCancel = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cancelReason.trim()) {
      setActionErr(t("invoices.cancelReasonRequired"));
      return;
    }
    setActionErr(null);
    try {
      await cancelInv.mutateAsync({ reason: cancelReason.trim() });
      setCancelOpen(false);
      setCancelReason("");
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleAmend = async () => {
    setActionErr(null);
    try {
      const draft = await amendInv.mutateAsync();
      navigate(`/invoices/${draft.id}`);
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleWriteOff = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!writeOffReason.trim()) return;
    setActionErr(null);
    try {
      await writeOffInv.mutateAsync({
        written_off_on: writeOffDate,
        reason: writeOffReason.trim(),
      });
      setWriteOffOpen(false);
      setWriteOffReason("");
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  return (
    <div className="space-y-5">
      <Link
        to="/invoices"
        className="inline-flex min-h-11 items-center text-sm font-medium text-blue-700 hover:underline"
      >
        ← {t("invoices.backToList")}
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold text-slate-900">{inv.invoice_number}</h1>
            <StatusChip
              label={translateEnum(t, "invoiceStatus", summary.status)}
              tone={invoiceStatusTone(summary.status)}
            />
          </div>
          <p className="text-xs text-slate-500">
            <DateText value={inv.invoice_date} /> · FY {inv.financial_year}
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {isDraft && (
            <Link
              to={`/invoices/${inv.id}/edit`}
              className="min-h-11 inline-flex items-center rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
            >
              {t("common.edit")}
            </Link>
          )}
          {isDraft && canConfirmOrAmend && (
            <button
              type="button"
              onClick={() => {
                setUnderstandChecked(false);
                setConfirmOpen(true);
              }}
              className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
            >
              {t("invoices.confirm")}
            </button>
          )}
          {isConfirmed && canConfirmOrAmend && (
            <button
              type="button"
              disabled={amendInv.isPending}
              onClick={() => void handleAmend()}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
            >
              {t("invoices.amend")}
            </button>
          )}
          {isConfirmed && (
            <Link
              to={`/payments/new?buyerId=${inv.buyer_id}`}
              className="min-h-11 inline-flex items-center rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800"
            >
              {t("invoices.recordPayment")}
            </Link>
          )}
          {isConfirmed && isOwner && summary.status !== "SETTLED" && summary.status !== "WRITTEN_OFF" && (
            <button
              type="button"
              onClick={() => {
                setWriteOffReason("");
                setWriteOffOpen(true);
              }}
              className="min-h-11 rounded-lg border border-amber-400 px-4 py-2 text-sm font-medium text-amber-800 hover:bg-amber-50"
            >
              {t("invoices.writeOff")}
            </button>
          )}
          {!isCancelled && isOwner && (
            <button
              type="button"
              onClick={() => setCancelOpen(true)}
              className="min-h-11 rounded-lg border border-red-300 px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-50"
            >
              {t("invoices.cancelInvoice")}
            </button>
          )}
        </div>
      </div>

      <ErrorNotice message={actionErr} />

      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        tabs={[
          { key: "overview", label: t("invoices.tabOverview") },
          { key: "interest", label: t("invoices.tabInterestLedger") },
          { key: "acceptance", label: t("invoices.tabAcceptance") },
          { key: "documents", label: t("invoices.tabDocuments") },
          { key: "disputes", label: t("invoices.tabDisputes") },
          { key: "adjustments", label: t("invoices.tabAdjustments") },
          { key: "reminders", label: t("invoices.tabReminders") },
          { key: "promises", label: t("invoices.tabPromises") },
          { key: "acknowledgements", label: t("invoices.tabAcknowledgements") },
        ]}
      />

      {activeTab === "overview" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <label htmlFor="summary-as-of" className="text-sm font-medium text-slate-700">
              {t("invoices.asOfDate")}
            </label>
            <DateInput
              id="summary-as-of"
              value={asOf}
              onChange={setAsOf}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
            />
            {summaryQuery.isFetching && (
              <span
                role="status"
                aria-live="polite"
                className="text-xs font-medium text-slate-500"
              >
                {t("app.updating")}
              </span>
            )}
          </div>
          {summaryQuery.isError && !summaryQuery.isFetching && (
            <ErrorNotice message={summaryQuery.error.message} />
          )}

          <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-1">
              <p className="text-xs text-slate-500">{t("invoices.totalAmount")}</p>
              <p className="text-lg font-bold text-slate-900">
                <MoneyText value={inv.total_amount} />
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-1">
              <p className="text-xs text-slate-500">{t("invoices.principalRemaining")}</p>
              <p className="text-lg font-bold text-slate-900">
                <MoneyText value={summary.principal_remaining} />
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-1">
              <p className="text-xs text-slate-500">{t("invoices.interestUnpaid")}</p>
              <p className="text-lg font-bold text-slate-900">
                <MoneyText value={summary.interest_unpaid_total} />
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-1">
              <p className="text-xs text-slate-500">{t("invoices.balanceDue")}</p>
              <p className="text-lg font-bold text-blue-800">
                <MoneyText value={summary.balance_due} />
              </p>
            </div>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 text-sm">
            <div>
              <p className="text-xs text-slate-500">{t("invoices.acceptanceDate")}</p>
              <p className="font-medium"><DateText value={summary.acceptance_date} /></p>
            </div>
            <div>
              <p className="text-xs text-slate-500">{t("invoices.appointedDay")}</p>
              <p className="font-medium"><DateText value={summary.appointed_day} /></p>
              {summary.agreed_days_capped && summary.agreed_days !== null && summary.agreed_days !== undefined && (
                <p className="text-xs text-amber-700 mt-0.5">
                  {t("invoices.agreedDaysCappedNote", { days: summary.agreed_days })}
                </p>
              )}
            </div>
            <div>
              <p className="text-xs text-slate-500">{t("invoices.interestStart")}</p>
              <p className="font-medium"><DateText value={summary.interest_start} /></p>
            </div>
            <div>
              <p className="text-xs text-slate-500">{t("invoices.verifiedPaid")}</p>
              <p className="font-medium"><MoneyText value={summary.verified_paid_total} /></p>
            </div>
            <div>
              <p className="text-xs text-slate-500">{t("invoices.unverifiedPaid")}</p>
              <p className="font-medium"><MoneyText value={summary.unverified_paid_total} /></p>
            </div>
            <div>
              <p className="text-xs text-slate-500">{t("invoices.openDisputed")} / {t("invoices.undisputed")}</p>
              <p className="font-medium">
                <MoneyText value={summary.open_disputed_amount} /> /{" "}
                <MoneyText value={summary.undisputed_amount} />
              </p>
            </div>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-2 text-sm">
            <div className="flex items-center gap-2">
              <span className="font-semibold text-slate-900">{t("invoices.eligibility")}:</span>
              <StatusChip
                label={translateEnum(t, "eligibilityResult", eligResult)}
                tone={eligibilityTone(eligResult)}
              />
            </div>
            <ul className="list-disc list-inside text-xs text-slate-700 space-y-0.5">
              {summary.eligibility.reasons.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          </section>

          {summary.limitation && (
            <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-1 text-sm">
              <div className="flex items-center gap-2">
                <span className="font-semibold text-slate-900">{t("invoices.limitation")}:</span>
                <StatusChip
                  label={translateEnum(t, "limitationStatus", summary.limitation.status)}
                  tone={summary.limitation.status === "OK" ? "green" : "amber"}
                />
              </div>
              <p className="text-xs text-slate-600">
                <DateText value={summary.limitation.start_date} /> →{" "}
                <DateText value={summary.limitation.expiry_date} /> (
                {t("dashboard.daysLeft", { days: summary.limitation.days_left })})
              </p>
            </section>
          )}

          {summary.open_promise && (
            <section className="rounded-xl border border-slate-200 bg-white p-4 text-sm">
              <span className="font-semibold">{t("invoices.openPromise")}:</span>{" "}
              <DateText value={summary.open_promise.promised_on} />{" "}
              {summary.open_promise.promised_amount && (
                <>— <MoneyText value={summary.open_promise.promised_amount} /></>
              )}
            </section>
          )}
        </div>
      )}

      {activeTab === "interest" && (
        <InvoiceInterestLedgerTab
          businessId={activeBusinessId}
          invoiceId={invoiceId}
          asOf={asOf}
        />
      )}

      {activeTab === "acceptance" && (
        <InvoiceAcceptanceTab
          businessId={activeBusinessId}
          invoiceId={invoiceId}
          invoiceNumber={inv.invoice_number}
          isConfirmed={isConfirmed}
        />
      )}

      {activeTab === "documents" && (
        <InvoiceDocumentsTab
          businessId={activeBusinessId}
          invoiceId={invoiceId}
          isOwner={isOwner}
          isCancelled={isCancelled}
        />
      )}

      {activeTab === "disputes" && (
        <InvoiceDisputesTab
          businessId={activeBusinessId}
          invoiceId={invoiceId}
          canResolve={canConfirmOrAmend}
          isConfirmed={isConfirmed}
        />
      )}

      {activeTab === "adjustments" && (
        <InvoiceAdjustmentsTab
          businessId={activeBusinessId}
          invoiceId={invoiceId}
          canCreate={canConfirmOrAmend}
          isOwner={isOwner}
          isConfirmed={isConfirmed}
        />
      )}

      {activeTab === "reminders" && (
        <InvoiceRemindersTab
          businessId={activeBusinessId}
          invoiceId={invoiceId}
          canCreate={isConfirmed}
        />
      )}

      {activeTab === "promises" && (
        <InvoicePromisesTab
          businessId={activeBusinessId}
          invoiceId={invoiceId}
          canCancel={canConfirmOrAmend}
          isConfirmed={isConfirmed}
        />
      )}

      {activeTab === "acknowledgements" && (
        <InvoiceAcknowledgementsTab
          businessId={activeBusinessId}
          invoiceId={invoiceId}
          isConfirmed={isConfirmed}
        />
      )}

      <Dialog
        open={confirmOpen}
        title={t("invoices.confirmDialogTitle")}
        onClose={() => setConfirmOpen(false)}
      >
        <div className="space-y-4 text-sm">
          <div className="flex items-center gap-2">
            <span className="font-medium">{t("invoices.eligibility")}:</span>
            <StatusChip label={eligResult} tone={eligibilityTone(eligResult)} />
          </div>
          <ul className="list-disc list-inside text-xs text-slate-700 space-y-1">
            {summary.eligibility.reasons.map((r, i) => (
              <li key={i}>{r}</li>
            ))}
          </ul>

          {needsAck && (
            <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 space-y-2 text-xs text-amber-900">
              <p className="font-medium">{t("invoices.confirmEligibilityWarning")}</p>
              <label className="flex items-start gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={understandChecked}
                  onChange={(e) => setUnderstandChecked(e.target.checked)}
                  className="mt-0.5 h-4 w-4 rounded border-slate-300"
                />
                <span>{t("invoices.confirmUnderstand")}</span>
              </label>
            </div>
          )}

          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setConfirmOpen(false)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm"
            >
              {t("common.cancel")}
            </button>
            <button
              type="button"
              disabled={confirmInv.isPending || (needsAck && !understandChecked)}
              onClick={() => void handleConfirm()}
              className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
            >
              {t("invoices.confirm")}
            </button>
          </div>
        </div>
      </Dialog>

      <Dialog
        open={cancelOpen}
        title={t("invoices.cancelInvoice")}
        onClose={() => setCancelOpen(false)}
      >
        <form onSubmit={handleCancel} className="space-y-3">
          <div className="space-y-1">
            <label htmlFor="inv-cancel-reason" className="block text-sm font-medium">
              {t("common.reason")}
            </label>
            <input
              id="inv-cancel-reason"
              type="text"
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={cancelInv.isPending}
            className="min-h-11 rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white"
          >
            {t("invoices.cancelInvoice")}
          </button>
        </form>
      </Dialog>

      <Dialog
        open={writeOffOpen}
        title={t("invoices.writeOffConfirmTitle")}
        onClose={() => setWriteOffOpen(false)}
      >
        <form onSubmit={handleWriteOff} className="space-y-3 text-sm">
          <p className="text-slate-700">
            {t("invoices.writeOffConfirmDesc", {
              amount: formatMoney(summary.balance_due),
            })}
          </p>
          <div>
            <label htmlFor="wo-date" className="block text-sm font-medium mb-1">
              {t("invoices.asOfDate")}
            </label>
            <input
              id="wo-date"
              type="date"
              required
              value={writeOffDate}
              onChange={(e) => setWriteOffDate(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="wo-reason" className="block text-sm font-medium mb-1">
              {t("common.reason")}
            </label>
            <input
              id="wo-reason"
              type="text"
              required
              value={writeOffReason}
              onChange={(e) => setWriteOffReason(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setWriteOffOpen(false)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm"
            >
              {t("common.cancel")}
            </button>
            <button
              type="submit"
              disabled={writeOffInv.isPending}
              className="min-h-11 rounded-lg bg-amber-700 px-4 py-2 text-sm font-semibold text-white"
            >
              {t("invoices.writeOff")}
            </button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
