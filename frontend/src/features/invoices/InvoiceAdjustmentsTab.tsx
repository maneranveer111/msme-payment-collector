import { useState } from "react";
import { useTranslation } from "react-i18next";

import { translateEnum } from "../../lib/labels";

import { ApiError } from "../../api/client";
import {
  useCreateAdjustment,
  useInvoiceAdjustments,
  useVoidAdjustment,
} from "../../api/hooks/adjustments";
import {
  DateText,
  Dialog,
  EmptyState,
  ErrorNotice,
  MoneyText,
  StatusChip,
} from "../../components/ui";

export function InvoiceAdjustmentsTab({
  businessId,
  invoiceId,
  canCreate,
  isOwner,
  isConfirmed,
}: {
  businessId: string;
  invoiceId: string;
  canCreate: boolean;
  isOwner: boolean;
  isConfirmed: boolean;
}) {
  const { t } = useTranslation();
  const adjQuery = useInvoiceAdjustments(businessId, invoiceId, true);
  const createAdj = useCreateAdjustment(businessId, invoiceId);
  const voidAdj = useVoidAdjustment(businessId, invoiceId);

  const [kind, setKind] = useState<
    "tds" | "discount" | "credit_note" | "return" | "interest_waiver"
  >("tds");
  const [amount, setAmount] = useState("");
  const [effectiveOn, setEffectiveOn] = useState("");
  const [reason, setReason] = useState("");
  const [reference, setReference] = useState("");
  const [formErr, setFormErr] = useState<string | null>(null);

  const [voidId, setVoidId] = useState<string | null>(null);
  const [voidReason, setVoidReason] = useState("");

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormErr(null);
    const normAmt = amount.replace(/,/g, "").trim();
    if (!effectiveOn || !/^\d+(?:\.\d{1,2})?$/.test(normAmt) || !reason.trim()) {
      setFormErr(t("invoices.invalidMoney"));
      return;
    }
    try {
      await createAdj.mutateAsync({
        kind,
        amount: normAmt,
        effective_on: effectiveOn,
        reason: reason.trim(),
        reference: reference.trim() || null,
      });
      setAmount("");
      setEffectiveOn("");
      setReason("");
      setReference("");
    } catch (err) {
      setFormErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleVoid = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!voidId || !voidReason.trim()) return;
    setFormErr(null);
    try {
      await voidAdj.mutateAsync({ adjId: voidId, payload: { reason: voidReason.trim() } });
      setVoidId(null);
      setVoidReason("");
    } catch (err) {
      setFormErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  return (
    <div className="space-y-5">
      <ErrorNotice message={formErr} />

      {canCreate && isConfirmed && (
        <form
          onSubmit={handleCreate}
          className="rounded-xl border border-slate-200 bg-white p-4 space-y-3"
        >
          <h3 className="text-sm font-semibold text-slate-900">
            {t("invoices.addAdjustment")}
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="space-y-1">
              <label htmlFor="adj-kind" className="block text-xs font-medium text-slate-700">
                {t("invoices.ledgerKind")}
              </label>
              <select
                id="adj-kind"
                value={kind}
                onChange={(e) => setKind(e.target.value as typeof kind)}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="tds">tds</option>
                <option value="discount">discount</option>
                <option value="credit_note">credit_note</option>
                <option value="return">return</option>
                <option value="interest_waiver">interest_waiver</option>
              </select>
            </div>
            <div className="space-y-1">
              <label htmlFor="adj-amt" className="block text-xs font-medium text-slate-700">
                {t("common.amount")}
              </label>
              <input
                id="adj-amt"
                type="text"
                inputMode="decimal"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="adj-date" className="block text-xs font-medium text-slate-700">
                {t("common.date")}
              </label>
              <input
                id="adj-date"
                type="date"
                value={effectiveOn}
                onChange={(e) => setEffectiveOn(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label htmlFor="adj-reason" className="block text-xs font-medium text-slate-700">
                {t("common.reason")}
              </label>
              <input
                id="adj-reason"
                type="text"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="adj-ref" className="block text-xs font-medium text-slate-700">
                {t("payments.reference")}
              </label>
              <input
                id="adj-ref"
                type="text"
                value={reference}
                onChange={(e) => setReference(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>
          <button
            type="submit"
            disabled={createAdj.isPending}
            className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
          >
            {t("invoices.addAdjustment")}
          </button>
        </form>
      )}

      {adjQuery.isLoading ? (
        <p className="text-sm text-slate-600">{t("app.loading")}</p>
      ) : adjQuery.isError ? (
        <ErrorNotice message={adjQuery.error.message} />
      ) : (adjQuery.data ?? []).length === 0 ? (
        <EmptyState message={t("invoices.noAdjustments")} />
      ) : (
        <ul className="rounded-xl border border-slate-200 bg-white divide-y divide-slate-100">
          {(adjQuery.data ?? []).map((a) => (
            <li key={a.id} className="p-4 flex flex-wrap items-center justify-between gap-2 text-sm">
              <div className={a.voided ? "line-through text-slate-400 space-y-0.5" : "space-y-0.5"}>
                <div className="flex items-center gap-2">
                  <StatusChip
                    label={translateEnum(t, "adjustmentKind", a.kind)}
                    tone={a.voided ? "slate" : "blue"}
                  />
                  <MoneyText value={a.amount} className="font-semibold" />
                  {a.voided && <StatusChip label={t("invoices.voided")} tone="red" />}
                </div>
                <p>{a.reason}</p>
                <p className="text-xs text-slate-500">
                  <DateText value={a.effective_on} />
                  {a.void_reason ? ` · ${a.void_reason}` : ""}
                </p>
              </div>
              {isOwner && !a.voided && (
                <button
                  type="button"
                  onClick={() => setVoidId(a.id)}
                  className="min-h-11 rounded-lg border border-red-300 px-3 py-1.5 text-xs font-medium text-red-700"
                >
                  {t("invoices.voidAdjustment")}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      <Dialog
        open={Boolean(voidId)}
        title={t("invoices.voidAdjustment")}
        onClose={() => setVoidId(null)}
      >
        <form onSubmit={handleVoid} className="space-y-3">
          <div className="space-y-1">
            <label htmlFor="void-reason" className="block text-sm font-medium">
              {t("common.reason")}
            </label>
            <input
              id="void-reason"
              type="text"
              value={voidReason}
              onChange={(e) => setVoidReason(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={voidAdj.isPending}
            className="min-h-11 rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white"
          >
            {t("invoices.voidAdjustment")}
          </button>
        </form>
      </Dialog>
    </div>
  );
}
