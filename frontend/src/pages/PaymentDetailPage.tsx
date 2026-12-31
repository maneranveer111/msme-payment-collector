import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useParams } from "react-router-dom";

import { ApiError } from "../api/client";
import { useInvoices } from "../api/hooks/invoices";
import {
  useAllocatePayment,
  useAutoAllocatePayment,
  usePayment,
  usePaymentReceipt,
  useRecordPaymentEvent,
  useReleaseAllocation,
} from "../api/hooks/payments";
import type { AutoAllocateResponse } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import {
  ConfirmDialog,
  DateText,
  Dialog,
  ErrorNotice,
  MoneyText,
  StatusChip,
} from "../components/ui";
import { formatMoney } from "../lib/format";
import { translateEnum } from "../lib/labels";
import { paymentStateTone } from "./PaymentsPage";

function parsePaise(raw: string): bigint {
  const clean = raw.trim();
  const neg = clean.startsWith("-");
  const unsigned = neg ? clean.slice(1) : clean;
  const [w = "0", f = ""] = unsigned.split(".");
  const p = BigInt(w || "0") * 100n + BigInt(f.padEnd(2, "0").slice(0, 2));
  return neg ? -p : p;
}

function formatPaise(p: bigint): string {
  const neg = p < 0n;
  const abs = neg ? -p : p;
  const w = abs / 100n;
  const f = (abs % 100n).toString().padStart(2, "0");
  return `${neg ? "-" : ""}${w.toString()}.${f}`;
}

export function PaymentDetailPage() {
  const { t } = useTranslation();
  const { paymentId } = useParams();
  const location = useLocation();
  const { activeBusinessId, activeRole } = useAuth();

  const paymentQuery = usePayment(activeBusinessId, paymentId);
  const payment = paymentQuery.data;

  const buyerInvoicesQuery = useInvoices(
    activeBusinessId,
    { buyerId: payment?.buyer_id, limit: 100, offset: 0 },
    Boolean(payment?.buyer_id)
  );
  const recordEvent = useRecordPaymentEvent(activeBusinessId, paymentId ?? "");
  const allocateMut = useAllocatePayment(activeBusinessId, paymentId ?? "");
  const releaseMut = useReleaseAllocation(activeBusinessId, paymentId ?? "");
  const autoAllocateMut = useAutoAllocatePayment(activeBusinessId, paymentId ?? "");

  const [receiptOpen, setReceiptOpen] = useState(false);
  const receiptQuery = usePaymentReceipt(activeBusinessId, paymentId, receiptOpen);

  const [actionErr, setActionErr] = useState<string | null>(null);
  const [clearDate, setClearDate] = useState("");
  const [verifyOpen, setVerifyOpen] = useState(false);
  const [verifyMethod, setVerifyMethod] = useState<
    "owner_confirmed" | "bank_statement" | "buyer_receipt"
  >("owner_confirmed");
  const [verifyNote, setVerifyNote] = useState("");
  const [reverseOpen, setReverseOpen] = useState(false);
  const [autoAllocOpen, setAutoAllocOpen] = useState(false);
  const [autoAllocResult, setAutoAllocResult] = useState<AutoAllocateResponse | null>(
    null
  );

  const [allocInvoiceId, setAllocInvoiceId] = useState("");
  const [allocAmount, setAllocAmount] = useState("");

  const groupedAllocations = useMemo(() => {
    const byInv = new Map<
      string,
      {
        invoice_id: string;
        invoice_number: string;
        netPaise: bigint;
        entries: Array<{
          id: string;
          isRelease: boolean;
          absAmount: string;
          created_at: string;
        }>;
      }
    >();
    for (const al of payment?.allocations ?? []) {
      const p = parsePaise(al.amount);
      const isRelease = p < 0n;
      const absAmount = formatPaise(isRelease ? -p : p);
      const existing = byInv.get(al.invoice_id);
      if (existing) {
        existing.netPaise += p;
        existing.entries.push({
          id: al.id,
          isRelease,
          absAmount,
          created_at: al.created_at,
        });
      } else {
        byInv.set(al.invoice_id, {
          invoice_id: al.invoice_id,
          invoice_number: al.invoice_number ?? al.invoice_id,
          netPaise: p,
          entries: [
            {
              id: al.id,
              isRelease,
              absAmount,
              created_at: al.created_at,
            },
          ],
        });
      }
    }
    return Array.from(byInv.values()).map((g) => ({
      ...g,
      net: formatPaise(g.netPaise),
    }));
  }, [payment?.allocations]);

  if (paymentQuery.isLoading) {
    return (
      <div className="py-10 text-center text-sm text-slate-600" role="status">
        {t("app.loading")}
      </div>
    );
  }
  if (paymentQuery.isError) return <ErrorNotice message={paymentQuery.error.message} />;
  if (!payment) return null;

  const canPrivileged = activeRole === "owner" || activeRole === "accountant";
  const routeState = location.state as { warnings?: string[] } | null;
  const warnings = Array.from(
    new Set([...(payment.warnings ?? []), ...(routeState?.warnings ?? [])])
  );

  const openInvoices = (buyerInvoicesQuery.data?.items ?? []).filter(
    (inv) =>
      Boolean(inv.confirmed_at) &&
      !inv.cancelled_at &&
      inv.status !== "SETTLED" &&
      inv.status !== "WRITTEN_OFF"
  );

  const handleEvent = async (
    kind: "deposited" | "cleared" | "bounced" | "verified" | "reversed",
    occurredOn: string,
    method?: "owner_confirmed" | "bank_statement" | "buyer_receipt" | null,
    note?: string | null
  ) => {
    setActionErr(null);
    try {
      await recordEvent.mutateAsync({
        kind,
        occurred_on: occurredOn,
        method: method ?? null,
        note: note ?? null,
      });
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleAllocate = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionErr(null);
    const normAmt = allocAmount.replace(/,/g, "").trim();
    if (!allocInvoiceId || !/^\d+(?:\.\d{1,2})?$/.test(normAmt)) {
      setActionErr(t("invoices.invalidMoney"));
      return;
    }
    try {
      await allocateMut.mutateAsync({ invoice_id: allocInvoiceId, amount: normAmt });
      setAllocAmount("");
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  return (
    <div className="space-y-5">
      <Link
        to="/payments"
        className="inline-flex min-h-11 items-center text-sm font-medium text-blue-700 hover:underline"
      >
        ← {t("payments.backToList")}
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold text-slate-900">
              <MoneyText value={payment.amount} />
            </h1>
            <StatusChip
              label={translateEnum(t, "paymentState", payment.state)}
              tone={paymentStateTone(payment.state)}
            />
            <StatusChip
              label={
                payment.verified
                  ? t("payments.verifiedOnly")
                  : t("payments.unverifiedOnly")
              }
              tone={payment.verified ? "green" : "slate"}
            />
          </div>
          <p className="text-xs text-slate-600">
            {translateEnum(t, "paymentMode", payment.mode)} · {t("payments.receivedOn")}:{" "}
            <DateText value={payment.received_on} />
            {payment.effective_on && (
              <>
                {" "}
                · {t("payments.effectiveOn")}: <DateText value={payment.effective_on} />
              </>
            )}
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setReceiptOpen(true)}
            className="min-h-11 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
          >
            {t("payments.receipt")}
          </button>

          {canPrivileged &&
            payment.state === "EFFECTIVE" &&
            !payment.verified && (
              <button
                type="button"
                disabled={
                  recordEvent.isPending ||
                  allocateMut.isPending ||
                  releaseMut.isPending ||
                  autoAllocateMut.isPending
                }
                onClick={() => setVerifyOpen(true)}
                className="min-h-11 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
              >
                {t("payments.verifyPayment")}
              </button>
            )}

          {canPrivileged && payment.state !== "REVERSED" && (
            <button
              type="button"
              disabled={
                recordEvent.isPending ||
                allocateMut.isPending ||
                releaseMut.isPending ||
                autoAllocateMut.isPending
              }
              onClick={() => setReverseOpen(true)}
              className="min-h-11 rounded-lg border border-red-300 px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-50 disabled:opacity-50"
            >
              {t("payments.reversePayment")}
            </button>
          )}
        </div>
      </div>

      {warnings.length > 0 && (
        <div
          role="note"
          className="rounded-xl border border-amber-300 bg-amber-50 p-3.5 text-sm text-amber-900 space-y-1"
        >
          {warnings.map((w) => (
            <p key={w}>
              {w === "possible_duplicate"
                ? t("payments.warnPossibleDuplicate")
                : w === "cash_over_limit"
                  ? t("payments.warnCashOverLimit")
                  : w}
            </p>
          ))}
        </div>
      )}

      <ErrorNotice message={actionErr} />

      {payment.mode === "cheque" &&
        (payment.state === "RECEIVED" || payment.state === "DEPOSITED") && (
          <section className="rounded-xl border border-slate-200 bg-white p-4 flex flex-wrap items-end gap-3">
            {payment.state === "RECEIVED" && (
              <button
                type="button"
                disabled={
                  recordEvent.isPending ||
                  allocateMut.isPending ||
                  releaseMut.isPending ||
                  autoAllocateMut.isPending
                }
                onClick={() => void handleEvent("deposited", payment.received_on)}
                className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
              >
                {t("payments.markDeposited")}
              </button>
            )}
            {payment.state === "DEPOSITED" && (
              <>
                <div className="space-y-1">
                  <label htmlFor="chq-clear-date" className="block text-xs font-medium">
                    {t("common.date")}
                  </label>
                  <input
                    id="chq-clear-date"
                    type="date"
                    value={clearDate}
                    onChange={(e) => setClearDate(e.target.value)}
                    className="min-h-11 rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <button
                  type="button"
                  disabled={
                    recordEvent.isPending ||
                    allocateMut.isPending ||
                    releaseMut.isPending ||
                    autoAllocateMut.isPending
                  }
                  onClick={() => {
                    if (clearDate) void handleEvent("cleared", clearDate);
                  }}
                  className="min-h-11 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
                >
                  {t("payments.markCleared")}
                </button>
                <button
                  type="button"
                  disabled={
                    recordEvent.isPending ||
                    allocateMut.isPending ||
                    releaseMut.isPending ||
                    autoAllocateMut.isPending
                  }
                  onClick={() =>
                    void handleEvent("bounced", clearDate || payment.received_on)
                  }
                  className="min-h-11 rounded-lg border border-red-300 px-4 py-2 text-sm font-medium text-red-700 disabled:opacity-50"
                >
                  {t("payments.markBounced")}
                </button>
              </>
            )}
          </section>
        )}

      <section className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">{t("payments.allocatedTotal")}</p>
          <p className="text-lg font-bold">
            <MoneyText value={payment.allocated_total} />
          </p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">{t("payments.unallocatedAmount")}</p>
          <p className="text-lg font-bold">
            <MoneyText value={payment.unallocated_amount} />
          </p>
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-slate-900">
            {t("payments.allocations")}
          </h2>
          {canPrivileged && payment.state === "EFFECTIVE" && (
            <button
              type="button"
              disabled={
                recordEvent.isPending ||
                allocateMut.isPending ||
                releaseMut.isPending ||
                autoAllocateMut.isPending
              }
              onClick={() => setAutoAllocOpen(true)}
              className="min-h-11 rounded-lg border border-blue-700 px-3.5 py-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-50 disabled:opacity-50"
            >
              {t("payments.autoAllocate")}
            </button>
          )}
        </div>

        {autoAllocResult && (
          <div role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
            {t("payments.allocatedTotal")}: <MoneyText value={autoAllocResult.allocated_now} /> |{" "}
            {t("payments.unallocatedAmount")}: <MoneyText value={autoAllocResult.unallocated_remaining} />
          </div>
        )}

        {groupedAllocations.length > 0 && (
          <ul className="divide-y divide-slate-100 text-sm">
            {groupedAllocations.map((g) => (
              <li key={g.invoice_id} className="py-2.5 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <Link
                      to={`/invoices/${g.invoice_id}`}
                      className="inline-flex min-h-11 min-w-11 items-center font-medium text-blue-700 hover:underline"
                    >
                      {g.invoice_number}
                    </Link>
                    <p className="text-xs text-slate-500">
                      {t("payments.netAllocated")}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <MoneyText value={g.net} className="font-semibold" />
                    {canPrivileged && g.netPaise > 0n && (
                      <button
                        type="button"
                        disabled={
                          recordEvent.isPending ||
                          allocateMut.isPending ||
                          releaseMut.isPending ||
                          autoAllocateMut.isPending
                        }
                        onClick={() => {
                          setActionErr(null);
                          void releaseMut
                            .mutateAsync({ invoice_id: g.invoice_id, amount: g.net })
                            .catch((err) =>
                              setActionErr(
                                err instanceof ApiError
                                  ? err.message
                                  : t("app.somethingWentWrong")
                              )
                            );
                        }}
                        className="min-h-11 rounded-lg border border-slate-300 px-3 py-1 text-xs disabled:opacity-50"
                      >
                        {t("payments.release")}
                      </button>
                    )}
                  </div>
                </div>
                <details className="text-xs text-slate-600">
                  <summary className="cursor-pointer select-none font-medium text-slate-700">
                    {t("payments.history")} ({g.entries.length})
                  </summary>
                  <ul className="mt-1 space-y-1 pl-3 border-l border-slate-200">
                    {g.entries.map((entry) => (
                      <li key={entry.id} className="flex items-center justify-between gap-2">
                        <span>
                          {entry.isRelease
                            ? t("payments.releasedEntry")
                            : t("payments.allocatedEntry")}{" "}
                          · <DateText value={entry.created_at} />
                        </span>
                        <MoneyText value={entry.absAmount} />
                      </li>
                    ))}
                  </ul>
                </details>
              </li>
            ))}
          </ul>
        )}

        {payment.state === "EFFECTIVE" && (
          openInvoices.length === 0 ? (
            <p className="border-t border-slate-100 pt-3 text-sm text-slate-600">
              {t("payments.noOpenInvoices")}
            </p>
          ) : (
            <form onSubmit={handleAllocate} className="border-t border-slate-100 pt-3 flex flex-col sm:flex-row gap-2">
              <div className="flex-1">
                <label htmlFor="alloc-inv" className="sr-only">
                  {t("payments.selectInvoice")}
                </label>
                <select
                  id="alloc-inv"
                  value={allocInvoiceId}
                  onChange={(e) => {
                    const nextId = e.target.value;
                    setAllocInvoiceId(nextId);
                    const found = openInvoices.find((x) => x.id === nextId);
                    if (found) {
                      const unallocP = parsePaise(payment.unallocated_amount);
                      const balP = parsePaise(found.balance_due ?? found.total_amount);
                      const minP = unallocP < balP ? unallocP : balP;
                      setAllocAmount(minP > 0n ? formatPaise(minP) : "");
                    }
                  }}
                  className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  <option value="">-- {t("payments.selectInvoice")} --</option>
                  {openInvoices.map((inv) => (
                    <option key={inv.id} value={inv.id}>
                      {t("payments.balanceDueOption", {
                        number: inv.invoice_number,
                        amount: formatMoney(inv.balance_due ?? inv.total_amount),
                      })}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="alloc-amt" className="sr-only">
                  {t("common.amount")}
                </label>
                <input
                  id="alloc-amt"
                  type="text"
                  inputMode="decimal"
                  placeholder={t("common.amount")}
                  value={allocAmount}
                  onChange={(e) => setAllocAmount(e.target.value)}
                  className="min-h-11 w-full sm:w-36 rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <button
                type="submit"
                disabled={
                  recordEvent.isPending ||
                  allocateMut.isPending ||
                  releaseMut.isPending ||
                  autoAllocateMut.isPending
                }
                className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
              >
                {t("payments.allocate")}
              </button>
            </form>
          )
        )}
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-2">
        <h2 className="text-base font-semibold text-slate-900">{t("payments.events")}</h2>
        <ul className="divide-y divide-slate-100 text-sm">
          {(payment.events ?? []).map((ev) => (
            <li key={ev.id} className="py-2 flex justify-between">
              <span>
                <StatusChip
                  label={translateEnum(t, "paymentEventKind", ev.kind)}
                  tone="blue"
                />{" "}
                {ev.note && <span className="text-xs text-slate-600">{ev.note}</span>}
              </span>
              <DateText value={ev.occurred_on} className="text-xs text-slate-500" />
            </li>
          ))}
        </ul>
      </section>

      <Dialog
        open={verifyOpen}
        title={t("payments.verifyPayment")}
        onClose={() => setVerifyOpen(false)}
      >
        <div className="space-y-3">
          <div className="space-y-1">
            <label htmlFor="ver-method" className="block text-sm font-medium">
              {t("payments.verifyMethod")}
            </label>
            <select
              id="ver-method"
              value={verifyMethod}
              onChange={(e) => setVerifyMethod(e.target.value as typeof verifyMethod)}
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="owner_confirmed">owner_confirmed</option>
              <option value="bank_statement">bank_statement</option>
              <option value="buyer_receipt">buyer_receipt</option>
            </select>
          </div>
          <div className="space-y-1">
            <label htmlFor="ver-note" className="block text-sm font-medium">
              {t("common.note")}
            </label>
            <input
              id="ver-note"
              type="text"
              value={verifyNote}
              onChange={(e) => setVerifyNote(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="button"
            onClick={() => {
              void handleEvent(
                "verified",
                payment.effective_on ?? payment.received_on,
                verifyMethod,
                verifyNote.trim() || null
              ).then(() => setVerifyOpen(false));
            }}
            className="min-h-11 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white"
          >
            {t("payments.verifyPayment")}
          </button>
        </div>
      </Dialog>

      <ConfirmDialog
        open={reverseOpen}
        title={t("payments.reverseConfirmTitle")}
        description={t("payments.reverseConfirmDesc")}
        danger
        onCancel={() => setReverseOpen(false)}
        onConfirm={() => {
          void handleEvent("reversed", payment.received_on).then(() =>
            setReverseOpen(false)
          );
        }}
      />

      <ConfirmDialog
        open={autoAllocOpen}
        title={t("payments.autoAllocateConfirmTitle")}
        description={t("payments.autoAllocateConfirmDesc")}
        onCancel={() => setAutoAllocOpen(false)}
        onConfirm={() => {
          setActionErr(null);
          void autoAllocateMut
            .mutateAsync()
            .then((res) => {
              setAutoAllocResult(res);
              setAutoAllocOpen(false);
            })
            .catch((err) => {
              setAutoAllocOpen(false);
              setActionErr(
                err instanceof ApiError ? err.message : t("app.somethingWentWrong")
              );
            });
        }}
      />

      <Dialog
        open={receiptOpen}
        title={t("payments.receiptTitle")}
        onClose={() => setReceiptOpen(false)}
      >
        {receiptQuery.isLoading ? (
          <p className="text-sm">{t("app.loading")}</p>
        ) : receiptQuery.data ? (
          <div className="space-y-3 text-sm print:p-0">
            <p className="font-bold text-base">{receiptQuery.data.business_name}</p>
            <p>
              {t("invoices.buyer")}: <span className="font-medium">{receiptQuery.data.buyer_name}</span>
            </p>
            <p>
              {t("common.amount")}: <MoneyText value={receiptQuery.data.amount} className="font-bold" />
            </p>
            <p>
              {t("payments.mode")}: {receiptQuery.data.mode} · {t("payments.receivedOn")}:{" "}
              <DateText value={receiptQuery.data.received_on} />
            </p>
            {receiptQuery.data.invoices.length > 0 && (
              <div>
                <p className="font-semibold text-xs text-slate-600">{t("payments.invoicesApplied")}</p>
                <ul className="list-disc list-inside text-xs">
                  {receiptQuery.data.invoices.map((ri) => (
                    <li key={ri.invoice_id}>
                      {ri.invoice_number}: <MoneyText value={ri.amount} />
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {receiptQuery.data.cash_signature_note && (
              <p className="rounded-lg border border-slate-300 bg-slate-50 p-2.5 text-xs">
                {receiptQuery.data.cash_signature_note}
              </p>
            )}
            <button
              type="button"
              onClick={() => window.print()}
              className="min-h-11 rounded-lg bg-slate-800 px-4 py-2 text-xs font-semibold text-white print:hidden"
            >
              {t("common.print")}
            </button>
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}
