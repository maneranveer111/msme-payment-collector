import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";

import { ApiError } from "../api/client";
import { useBuyers } from "../api/hooks";
import { useClaimReadiness, useCreateClaim } from "../api/hooks/claims";
import { useInvoices } from "../api/hooks/invoices";
import type { ClaimReadinessResponse } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { DateText, ErrorNotice, MoneyText } from "../components/ui";
import { NoAccessPage } from "./NoAccessPage";

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

export function NewClaimPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { activeBusinessId, activeRole } = useAuth();

  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [buyerId, setBuyerId] = useState("");
  const [selectedInvoiceIds, setSelectedInvoiceIds] = useState<string[]>([]);
  const [asOf, setAsOf] = useState(todayIso);
  const [readiness, setReadiness] = useState<ClaimReadinessResponse | null>(null);
  const [warningsAck, setWarningsAck] = useState(false);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const isStaff = activeRole === "staff";
  const effectiveBizId = isStaff ? null : activeBusinessId;

  const buyersQuery = useBuyers(effectiveBizId, { limit: 100 });
  const invoicesQuery = useInvoices(effectiveBizId, {
    buyerId: buyerId || undefined,
    limit: 100,
  });
  const readinessMut = useClaimReadiness(effectiveBizId);
  const createMut = useCreateClaim(effectiveBizId);

  if (isStaff) {
    return <NoAccessPage />;
  }

  const confirmedInvoices = (invoicesQuery.data?.items ?? []).filter(
    (inv) => Boolean(inv.confirmed_at) && !inv.cancelled_at
  );

  const toggleInvoice = (id: string) => {
    setSelectedInvoiceIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const hasWarnings =
    readiness?.invoices.some((item) => item.warnings.length > 0) ?? false;

  const handleCheckReadiness = async () => {
    setErrMsg(null);
    setWarningsAck(false);
    try {
      const res = await readinessMut.mutateAsync({
        buyer_id: buyerId,
        invoice_ids: selectedInvoiceIds,
        as_of: asOf,
      });
      setReadiness(res);
      setStep(3);
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleCreate = async () => {
    setErrMsg(null);
    try {
      const created = await createMut.mutateAsync({
        buyer_id: buyerId,
        invoice_ids: selectedInvoiceIds,
        as_of: asOf,
      });
      navigate(`/claims/${created.id}`);
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  return (
    <div className="space-y-5 max-w-2xl">
      <Link
        to="/claims"
        className="inline-flex min-h-11 items-center text-sm font-medium text-blue-700 hover:underline"
      >
        ← {t("claims.title")}
      </Link>

      <h1 className="text-2xl font-bold text-slate-900">{t("claims.newClaim")}</h1>

      <div
        role="note"
        className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900"
      >
        {t("claims.disclaimer")}
      </div>

      <ErrorNotice message={errMsg} />

      {step === 1 && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
          <h2 className="text-base font-semibold text-slate-900">
            {t("claims.step1Buyer")}
          </h2>
          <div>
            <label htmlFor="claim-buyer" className="block text-sm font-medium mb-1">
              {t("invoices.buyer")}
            </label>
            <select
              id="claim-buyer"
              value={buyerId}
              onChange={(e) => {
                setBuyerId(e.target.value);
                setSelectedInvoiceIds([]);
              }}
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="">{t("invoices.buyer")}</option>
              {(buyersQuery.data?.items ?? []).map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          </div>
          <div className="flex justify-end">
            <button
              type="button"
              disabled={!buyerId}
              onClick={() => setStep(2)}
              className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
            >
              {t("common.next")}
            </button>
          </div>
        </section>
      )}

      {step === 2 && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
          <h2 className="text-base font-semibold text-slate-900">
            {t("claims.step2Invoices")}
          </h2>
          <div>
            <label htmlFor="claim-asof" className="block text-sm font-medium mb-1">
              {t("invoices.asOfDate")}
            </label>
            <input
              id="claim-asof"
              type="date"
              value={asOf}
              onChange={(e) => setAsOf(e.target.value)}
              className="min-h-11 rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          {confirmedInvoices.length === 0 ? (
            <p className="text-sm text-slate-600">{t("invoices.empty")}</p>
          ) : (
            <ul className="divide-y divide-slate-200 border border-slate-200 rounded-lg">
              {confirmedInvoices.map((inv) => (
                <li key={inv.id} className="p-3">
                  <label className="flex items-center justify-between gap-3 cursor-pointer text-sm">
                    <span className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={selectedInvoiceIds.includes(inv.id)}
                        onChange={() => toggleInvoice(inv.id)}
                        className="h-4 w-4 rounded border-slate-300"
                      />
                      <span className="font-medium">{inv.invoice_number}</span>
                      <span className="text-xs text-slate-500">
                        (<DateText value={inv.invoice_date} />)
                      </span>
                    </span>
                    <MoneyText value={inv.total_amount} />
                  </label>
                </li>
              ))}
            </ul>
          )}

          <div className="flex justify-between">
            <button
              type="button"
              onClick={() => setStep(1)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm"
            >
              {t("common.prev")}
            </button>
            <button
              type="button"
              disabled={selectedInvoiceIds.length === 0 || readinessMut.isPending}
              onClick={() => void handleCheckReadiness()}
              className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
            >
              {t("common.next")}
            </button>
          </div>
        </section>
      )}

      {step === 3 && readiness && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
          <h2 className="text-base font-semibold text-slate-900">
            {t("claims.step3Readiness")}
          </h2>

          <div className="space-y-3">
            {readiness.invoices.map((item) => (
              <div
                key={item.invoice_id}
                className="rounded-lg border border-slate-200 p-3 space-y-1.5 text-sm"
              >
                <p className="font-semibold text-slate-900">
                  {item.invoice_number ?? item.invoice_id}
                </p>
                {item.blockers.map((b, idx) => (
                  <p key={idx} className="text-xs text-red-700">
                    <strong>{t("claims.blockerLabel")}:</strong> {b}
                  </p>
                ))}
                {item.warnings.map((w, idx) => (
                  <p key={idx} className="text-xs text-amber-800">
                    <strong>{t("claims.warningLabel")}:</strong> {w}
                  </p>
                ))}
              </div>
            ))}
          </div>

          {hasWarnings && (
            <label className="flex items-center gap-2 text-sm cursor-pointer">
              <input
                type="checkbox"
                checked={warningsAck}
                onChange={(e) => setWarningsAck(e.target.checked)}
                className="h-4 w-4 rounded border-slate-300"
              />
              <span>{t("claims.readWarningsTick")}</span>
            </label>
          )}

          <div className="flex justify-between">
            <button
              type="button"
              onClick={() => setStep(2)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm"
            >
              {t("common.prev")}
            </button>
            <button
              type="button"
              disabled={!readiness.can_proceed || (hasWarnings && !warningsAck)}
              onClick={() => setStep(4)}
              className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
            >
              {t("common.next")}
            </button>
          </div>
        </section>
      )}

      {step === 4 && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
          <h2 className="text-base font-semibold text-slate-900">
            {t("claims.step4Create")}
          </h2>
          <p className="text-sm text-slate-700">
            {selectedInvoiceIds.length} invoice(s) · <DateText value={asOf} />
          </p>
          <div className="flex justify-between">
            <button
              type="button"
              onClick={() => setStep(3)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm"
            >
              {t("common.prev")}
            </button>
            <button
              type="button"
              disabled={createMut.isPending}
              onClick={() => void handleCreate()}
              className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
            >
              {t("claims.step4Create")}
            </button>
          </div>
        </section>
      )}
    </div>
  );
}
