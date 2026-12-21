import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client";
import { useBuyers } from "../api/hooks";
import { useCreatePayment } from "../api/hooks/payments";
import { useAuth } from "../auth/AuthContext";
import { ErrorNotice } from "../components/ui";

const MONEY_RE = /^\d+(?:\.\d{1,2})?$/;

export function PaymentFormPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { activeBusinessId } = useAuth();

  // Generated ONCE per form instance and reused on retry
  const idempotencyKeyRef = useRef<string>(crypto.randomUUID());

  const buyersQuery = useBuyers(activeBusinessId, {
    limit: 200,
    offset: 0,
    includeArchived: false,
  });
  const createPayment = useCreatePayment(activeBusinessId);

  const [buyerId, setBuyerId] = useState(searchParams.get("buyerId") ?? "");
  const [mode, setMode] = useState<"cash" | "cheque" | "upi" | "neft_rtgs" | "other">(
    "upi"
  );
  const [amount, setAmount] = useState("");
  const [receivedOn, setReceivedOn] = useState("");
  const [reference, setReference] = useState("");
  const [chequeNumber, setChequeNumber] = useState("");
  const [chequeDate, setChequeDate] = useState("");
  const [bankName, setBankName] = useState("");
  const [note, setNote] = useState("");

  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setServerError(null);
    const errs: Record<string, string> = {};

    if (!buyerId) errs.buyer_id = t("invoices.buyer");
    const normAmt = amount.replace(/,/g, "").trim();
    if (!MONEY_RE.test(normAmt) || normAmt === "0" || normAmt === "0.00") {
      errs.amount = t("invoices.invalidMoney");
    }
    if (!receivedOn) errs.received_on = t("payments.receivedOn");
    if (mode === "cheque" && !chequeNumber.trim()) {
      errs.cheque_number = t("payments.chequeNumberRequired");
    }

    setFieldErrors(errs);
    if (Object.keys(errs).length > 0) return;

    try {
      const res = await createPayment.mutateAsync({
        idempotencyKey: idempotencyKeyRef.current,
        payload: {
          buyer_id: buyerId,
          mode,
          amount: normAmt,
          received_on: receivedOn,
          reference: reference.trim() || null,
          cheque_number: mode === "cheque" ? chequeNumber.trim() : null,
          cheque_date: mode === "cheque" && chequeDate ? chequeDate : null,
          bank_name: mode === "cheque" && bankName.trim() ? bankName.trim() : null,
          note: note.trim() || null,
        },
      });
      navigate(`/payments/${res.id}`, {
        replace: true,
        state: { warnings: res.warnings },
      });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.fieldErrors) setFieldErrors(err.fieldErrors);
        else setServerError(err.message);
      } else {
        setServerError(t("app.somethingWentWrong"));
      }
    }
  };

  return (
    <div className="max-w-2xl space-y-5">
      <Link
        to="/payments"
        className="inline-flex min-h-11 items-center text-sm font-medium text-blue-700 hover:underline"
      >
        ← {t("payments.backToList")}
      </Link>

      <h1 className="text-2xl font-bold text-slate-900">{t("payments.newPayment")}</h1>
      <ErrorNotice message={serverError} />

      <form
        onSubmit={handleSubmit}
        noValidate
        className="rounded-xl border border-slate-200 bg-white p-5 space-y-4"
      >
        <div className="space-y-1">
          <label htmlFor="pmt-buyer" className="block text-sm font-medium text-slate-700">
            {t("invoices.buyer")}
          </label>
          <select
            id="pmt-buyer"
            value={buyerId}
            onChange={(e) => setBuyerId(e.target.value)}
            className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">-- {t("invoices.buyer")} --</option>
            {(buyersQuery.data?.items ?? []).map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
          {fieldErrors.buyer_id && (
            <p role="alert" className="text-xs text-red-700">
              {fieldErrors.buyer_id}
            </p>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="space-y-1">
            <label htmlFor="pmt-mode" className="block text-sm font-medium text-slate-700">
              {t("payments.mode")}
            </label>
            <select
              id="pmt-mode"
              value={mode}
              onChange={(e) => setMode(e.target.value as typeof mode)}
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="cash">cash</option>
              <option value="cheque">cheque</option>
              <option value="upi">upi</option>
              <option value="neft_rtgs">neft_rtgs</option>
              <option value="other">other</option>
            </select>
          </div>

          <div className="space-y-1">
            <label htmlFor="pmt-amount" className="block text-sm font-medium text-slate-700">
              {t("common.amount")}
            </label>
            <input
              id="pmt-amount"
              type="text"
              inputMode="decimal"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            {fieldErrors.amount && (
              <p role="alert" className="text-xs text-red-700">
                {fieldErrors.amount}
              </p>
            )}
          </div>

          <div className="space-y-1">
            <label htmlFor="pmt-received" className="block text-sm font-medium text-slate-700">
              {t("payments.receivedOn")}
            </label>
            <input
              id="pmt-received"
              type="date"
              value={receivedOn}
              onChange={(e) => setReceivedOn(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            {fieldErrors.received_on && (
              <p role="alert" className="text-xs text-red-700">
                {fieldErrors.received_on}
              </p>
            )}
          </div>

          <div className="space-y-1">
            <label htmlFor="pmt-ref" className="block text-sm font-medium text-slate-700">
              {t("payments.reference")}
            </label>
            <input
              id="pmt-ref"
              type="text"
              value={reference}
              onChange={(e) => setReference(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
        </div>

        {mode === "cheque" && (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="space-y-1">
              <label htmlFor="pmt-chq-no" className="block text-xs font-medium text-slate-700">
                {t("payments.chequeNumber")}
              </label>
              <input
                id="pmt-chq-no"
                type="text"
                value={chequeNumber}
                onChange={(e) => setChequeNumber(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
              {fieldErrors.cheque_number && (
                <p role="alert" className="text-xs text-red-700">
                  {fieldErrors.cheque_number}
                </p>
              )}
            </div>
            <div className="space-y-1">
              <label htmlFor="pmt-chq-date" className="block text-xs font-medium text-slate-700">
                {t("payments.chequeDate")}
              </label>
              <input
                id="pmt-chq-date"
                type="date"
                value={chequeDate}
                onChange={(e) => setChequeDate(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="pmt-bank" className="block text-xs font-medium text-slate-700">
                {t("payments.bankName")}
              </label>
              <input
                id="pmt-bank"
                type="text"
                value={bankName}
                onChange={(e) => setBankName(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
            </div>
          </div>
        )}

        <div className="space-y-1">
          <label htmlFor="pmt-note" className="block text-sm font-medium text-slate-700">
            {t("common.note")}
          </label>
          <input
            id="pmt-note"
            type="text"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        <button
          type="submit"
          disabled={createPayment.isPending}
          className="min-h-11 rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
        >
          {t("payments.newPayment")}
        </button>
      </form>
    </div>
  );
}
