import { useState } from "react";
import { useTranslation } from "react-i18next";

import { translateEnum } from "../../lib/labels";

import { ApiError } from "../../api/client";
import {
  useCancelPromise,
  useCreatePromise,
  useInvoicePromises,
} from "../../api/hooks/reminders";
import {
  DateText,
  Dialog,
  EmptyState,
  ErrorNotice,
  MoneyText,
  StatusChip,
  type ChipTone,
} from "../../components/ui";
function normalizeMoneyInput(raw: string): string | null {
  const cleaned = raw.replace(/,/g, "").trim();
  if (!/^\d+(?:\.\d{1,2})?$/.test(cleaned)) return null;
  return cleaned;
}

interface Props {
  businessId: string;
  invoiceId: string;
  canCancel: boolean;
  isConfirmed: boolean;
}

function promiseTone(status: string): ChipTone {
  if (status === "KEPT") return "green";
  if (status === "MISSED") return "red";
  if (status === "CANCELLED") return "slate";
  return "blue";
}

function addDaysIso(base: Date, deltaDays: number): string {
  const d = new Date(base);
  d.setDate(d.getDate() + deltaDays);
  return d.toISOString().slice(0, 10);
}

export function InvoicePromisesTab({
  businessId,
  invoiceId,
  canCancel,
  isConfirmed,
}: Props) {
  const { t } = useTranslation();
  const promisesQuery = useInvoicePromises(businessId, invoiceId);
  const createMut = useCreatePromise(businessId, invoiceId);
  const cancelMut = useCancelPromise(businessId, invoiceId);

  const [addOpen, setAddOpen] = useState(false);
  const [promisedOn, setPromisedOn] = useState(() => addDaysIso(new Date(), 7));
  const [promisedAmount, setPromisedAmount] = useState("");
  const [source, setSource] = useState<
    "whatsapp" | "phone" | "email" | "in_person" | "other"
  >("whatsapp");
  const [note, setNote] = useState("");
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const [cancelTargetId, setCancelTargetId] = useState<string | null>(null);
  const [cancelReason, setCancelReason] = useState("");

  const items = promisesQuery.data ?? [];

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrMsg(null);

    const minDate = addDaysIso(new Date(), -7);
    const maxDate = addDaysIso(new Date(), 90);
    if (!promisedOn || promisedOn < minDate || promisedOn > maxDate) {
      setErrMsg(t("promises.dateRangeError"));
      return;
    }

    let normalizedAmount: string | null = null;
    if (promisedAmount.trim()) {
      normalizedAmount = normalizeMoneyInput(promisedAmount);
      if (!normalizedAmount) {
        setErrMsg(t("invoices.invalidMoney"));
        return;
      }
    }

    try {
      await createMut.mutateAsync({
        promised_on: promisedOn,
        promised_amount: normalizedAmount,
        source,
        note: note.trim() || null,
      });
      setAddOpen(false);
      setPromisedAmount("");
      setNote("");
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleCancel = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cancelTargetId || !cancelReason.trim()) return;
    setErrMsg(null);
    try {
      await cancelMut.mutateAsync({
        promiseId: cancelTargetId,
        reason: cancelReason.trim(),
      });
      setCancelTargetId(null);
      setCancelReason("");
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-base font-semibold text-slate-900">{t("promises.title")}</h2>
        {isConfirmed && (
          <button
            type="button"
            onClick={() => {
              setErrMsg(null);
              setAddOpen(true);
            }}
            className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
          >
            {t("promises.addPromise")}
          </button>
        )}
      </div>

      <ErrorNotice message={errMsg} />

      {promisesQuery.isLoading ? (
        <div className="py-6 text-center text-sm text-slate-600" role="status">
          {t("app.loading")}
        </div>
      ) : promisesQuery.isError ? (
        <ErrorNotice message={promisesQuery.error.message} />
      ) : items.length === 0 ? (
        <EmptyState message={t("promises.noPromises")} />
      ) : (
        <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
          {items.map((p) => (
            <li key={p.id} className="p-4 flex flex-wrap items-center justify-between gap-3 text-sm">
              <div className="space-y-0.5">
                <div className="flex items-center gap-2">
                  <StatusChip
                    label={translateEnum(t, "promiseStatus", p.status)}
                    tone={promiseTone(p.status)}
                  />
                  <span className="font-medium">
                    <DateText value={p.promised_on} />
                  </span>
                  {p.promised_amount && <MoneyText value={p.promised_amount} />}
                </div>
                <p className="text-xs text-slate-600">
                  {translateEnum(t, "promiseSource", p.source)}
                  {p.note ? ` · ${p.note}` : ""}
                </p>
              </div>
              {canCancel && p.status === "OPEN" && (
                <button
                  type="button"
                  onClick={() => {
                    setCancelTargetId(p.id);
                    setCancelReason("");
                  }}
                  className="min-h-11 rounded-lg border border-red-300 px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50"
                >
                  {t("promises.cancelPromise")}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      <Dialog
        open={addOpen}
        title={t("promises.addPromise")}
        onClose={() => setAddOpen(false)}
      >
        <form onSubmit={handleCreate} className="space-y-3 text-sm">
          <div>
            <label htmlFor="prom-date" className="block text-sm font-medium mb-1">
              {t("promises.promisedOn")}
            </label>
            <input
              id="prom-date"
              type="date"
              required
              value={promisedOn}
              onChange={(e) => setPromisedOn(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="prom-amt" className="block text-sm font-medium mb-1">
              {t("promises.promisedAmount")}
            </label>
            <input
              id="prom-amt"
              type="text"
              inputMode="decimal"
              value={promisedAmount}
              onChange={(e) => setPromisedAmount(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="prom-src" className="block text-sm font-medium mb-1">
              {t("promises.source")}
            </label>
            <select
              id="prom-src"
              value={source}
              onChange={(e) =>
                setSource(
                  e.target.value as "whatsapp" | "phone" | "email" | "in_person" | "other"
                )
              }
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="whatsapp">whatsapp</option>
              <option value="phone">phone</option>
              <option value="email">email</option>
              <option value="in_person">in_person</option>
              <option value="other">other</option>
            </select>
          </div>
          <div>
            <label htmlFor="prom-note" className="block text-sm font-medium mb-1">
              {t("buyers.notes")}
            </label>
            <input
              id="prom-note"
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setAddOpen(false)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm"
            >
              {t("common.cancel")}
            </button>
            <button
              type="submit"
              disabled={createMut.isPending}
              className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white"
            >
              {t("common.save")}
            </button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={Boolean(cancelTargetId)}
        title={t("promises.cancelPromise")}
        onClose={() => setCancelTargetId(null)}
      >
        <form onSubmit={handleCancel} className="space-y-3 text-sm">
          <div>
            <label htmlFor="prom-cancel-reason" className="block text-sm font-medium mb-1">
              {t("common.reason")}
            </label>
            <input
              id="prom-cancel-reason"
              type="text"
              required
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={cancelMut.isPending}
            className="min-h-11 rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white"
          >
            {t("promises.cancelPromise")}
          </button>
        </form>
      </Dialog>
    </div>
  );
}
