import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ApiError } from "../api/client";
import { useBuyers } from "../api/hooks";
import {
  useCreateInvoice,
  useInvoice,
  useUpdateInvoice,
} from "../api/hooks/invoices";
import { useAuth } from "../auth/AuthContext";
import { ErrorNotice, MoneyText } from "../components/ui";

const MONEY_INPUT_RE = /^\d+(?:\.\d{1,2})?$/;

function normalizeMoneyInput(raw: string): string {
  return raw.replace(/,/g, "").trim();
}

export function InvoiceFormPage() {
  const { t } = useTranslation();
  const { invoiceId } = useParams();
  const isEdit = Boolean(invoiceId);
  const navigate = useNavigate();
  const { activeBusinessId } = useAuth();

  const buyersQuery = useBuyers(activeBusinessId, {
    limit: 200,
    offset: 0,
    includeArchived: true,
  });
  const invoiceQuery = useInvoice(activeBusinessId, invoiceId);
  const createInvoice = useCreateInvoice(activeBusinessId);
  const updateInvoice = useUpdateInvoice(activeBusinessId, invoiceId ?? "");

  const [buyerSearch, setBuyerSearch] = useState("");
  const [buyerId, setBuyerId] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [invoiceDate, setInvoiceDate] = useState("");
  const [poNumber, setPoNumber] = useState("");
  const [poDate, setPoDate] = useState("");
  const [contractDate, setContractDate] = useState("");
  const [supplyDate, setSupplyDate] = useState("");
  const [deliveryDate, setDeliveryDate] = useState("");
  const [activity, setActivity] = useState<"manufacturing" | "services" | "trading">(
    "manufacturing"
  );
  const [taxableValue, setTaxableValue] = useState("");
  const [gstAmount, setGstAmount] = useState("0.00");
  const [hasWrittenAgreement, setHasWrittenAgreement] = useState(false);
  const [agreedDays, setAgreedDays] = useState("");
  const [notes, setNotes] = useState("");

  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [savedTotal, setSavedTotal] = useState<string | null>(null);

  useEffect(() => {
    const inv = invoiceQuery.data;
    if (inv && isEdit) {
      setBuyerId(inv.buyer_id);
      setInvoiceNumber(inv.invoice_number);
      setInvoiceDate(inv.invoice_date);
      setPoNumber(inv.po_number ?? "");
      setPoDate(inv.po_date ?? "");
      setContractDate(inv.contract_date ?? "");
      setSupplyDate(inv.supply_date);
      setDeliveryDate(inv.delivery_date ?? "");
      setActivity(inv.activity as "manufacturing" | "services" | "trading");
      setTaxableValue(inv.taxable_value);
      setGstAmount(inv.gst_amount);
      setHasWrittenAgreement(inv.has_written_agreement);
      setAgreedDays(inv.agreed_days !== null && inv.agreed_days !== undefined ? String(inv.agreed_days) : "");
      setNotes(inv.notes ?? "");
      setSavedTotal(inv.total_amount);
    }
  }, [invoiceQuery.data, isEdit]);

  const buyers = useMemo(() => buyersQuery.data?.items ?? [], [buyersQuery.data]);
  const filteredBuyers = useMemo(() => {
    const q = buyerSearch.replace(/[.\s]+$/, "").trim().toLowerCase();
    if (!q) return buyers;
    return buyers.filter(
      (b) =>
        b.name.toLowerCase().includes(q) ||
        (b.gstin ?? "").toLowerCase().includes(q)
    );
  }, [buyers, buyerSearch]);

  const selectedBuyer = useMemo(
    () => buyers.find((b) => b.id === buyerId) ?? null,
    [buyers, buyerId]
  );

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setServerError(null);
    const errs: Record<string, string> = {};

    if (!buyerId) errs.buyer_id = t("invoices.buyer");
    if (!invoiceNumber.trim()) errs.invoice_number = t("invoices.invoiceNumber");
    if (!invoiceDate) errs.invoice_date = t("invoices.invoiceDate");
    if (!supplyDate) errs.supply_date = t("invoices.supplyDate");

    const normTaxable = normalizeMoneyInput(taxableValue);
    if (!MONEY_INPUT_RE.test(normTaxable) || normTaxable === "0" || normTaxable === "0.00") {
      errs.taxable_value = t("invoices.invalidMoney");
    }
    const normGst = normalizeMoneyInput(gstAmount || "0");
    if (!MONEY_INPUT_RE.test(normGst)) {
      errs.gst_amount = t("invoices.invalidMoney");
    }

    let parsedAgreedDays: number | null = null;
    if (hasWrittenAgreement) {
      const trimmedDays = agreedDays.trim();
      if (!trimmedDays) {
        errs.agreed_days = t("invoices.agreedDaysEmpty");
      } else if (!/^\d+$/.test(trimmedDays)) {
        errs.agreed_days = t("invoices.agreedDaysWholeNumber");
      } else {
        const d = parseInt(trimmedDays, 10);
        if (d < 0 || d > 365) {
          errs.agreed_days = t("invoices.agreedDaysWholeNumber");
        } else {
          parsedAgreedDays = d;
        }
      }
    }

    setFieldErrors(errs);
    if (Object.keys(errs).length > 0) return;

    // Never compute or send total_amount: server calculates it.
    const payload = {
      buyer_id: buyerId,
      invoice_number: invoiceNumber.trim(),
      invoice_date: invoiceDate,
      po_number: poNumber.trim() || null,
      po_date: poDate || null,
      contract_date: contractDate || null,
      supply_date: supplyDate,
      delivery_date: deliveryDate || null,
      activity,
      taxable_value: normTaxable,
      gst_amount: normGst,
      has_written_agreement: hasWrittenAgreement,
      agreed_days: hasWrittenAgreement ? parsedAgreedDays : null,
      notes: notes.trim() || null,
    };

    try {
      const res = isEdit
        ? await updateInvoice.mutateAsync(payload)
        : await createInvoice.mutateAsync(payload);
      setSavedTotal(res.total_amount);
      navigate(`/invoices/${res.id}`, { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 409) {
          setFieldErrors((prev) => ({ ...prev, invoice_number: err.message }));
        } else if (err.fieldErrors) {
          setFieldErrors(err.fieldErrors);
        } else {
          setServerError(err.message);
        }
      } else {
        setServerError(t("app.somethingWentWrong"));
      }
    }
  };

  return (
    <div className="max-w-3xl space-y-5">
      <Link
        to="/invoices"
        className="inline-flex min-h-11 items-center text-sm font-medium text-blue-700 hover:underline"
      >
        ← {t("invoices.backToList")}
      </Link>

      <h1 className="text-2xl font-bold text-slate-900">
        {isEdit ? t("invoices.editInvoice") : t("invoices.newInvoice")}
      </h1>

      <ErrorNotice message={serverError} />

      <form
        onSubmit={handleSubmit}
        noValidate
        className="rounded-xl border border-slate-200 bg-white p-5 space-y-4"
      >
        <div className="space-y-2">
          <label htmlFor="inv-buyer-search" className="block text-sm font-medium text-slate-700">
            {t("invoices.buyer")}
          </label>
          <input
            id="inv-buyer-search"
            type="search"
            value={buyerSearch}
            onChange={(e) => setBuyerSearch(e.target.value)}
            placeholder={t("buyers.searchPlaceholder")}
            className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <label htmlFor="inv-buyer" className="sr-only">
            {t("invoices.buyer")}
          </label>
          <select
            id="inv-buyer"
            value={buyerId}
            onChange={(e) => setBuyerId(e.target.value)}
            className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">-- {t("invoices.buyer")} --</option>
            {filteredBuyers.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name} {b.gstin ? `(${b.gstin})` : ""}
              </option>
            ))}
          </select>
          {buyerSearch.trim() !== "" && filteredBuyers.length === 0 && (
            <div className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
              <span>{t("invoices.noBuyerFound")}</span>
              <button
                type="button"
                onClick={() => setBuyerSearch("")}
                className="min-h-9 rounded border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-800 hover:bg-slate-100"
              >
                {t("common.clear")}
              </button>
            </div>
          )}
          {fieldErrors.buyer_id && (
            <p role="alert" className="text-xs text-red-700">
              {fieldErrors.buyer_id}
            </p>
          )}
          {selectedBuyer?.archived_at && (
            <p role="note" className="rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-900">
              {t("invoices.archivedBuyerWarning")}
            </p>
          )}
          {selectedBuyer && !selectedBuyer.ap_email && !selectedBuyer.ap_phone && (
            <p role="note" className="rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-900">
              {t("invoices.missingContactWarning")}
            </p>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="space-y-1">
            <label htmlFor="inv-number" className="block text-sm font-medium text-slate-700">
              {t("invoices.invoiceNumber")}
            </label>
            <input
              id="inv-number"
              type="text"
              value={invoiceNumber}
              onChange={(e) => setInvoiceNumber(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            {fieldErrors.invoice_number && (
              <p role="alert" className="text-xs text-red-700">
                {fieldErrors.invoice_number}
              </p>
            )}
          </div>

          <div className="space-y-1">
            <label htmlFor="inv-date" className="block text-sm font-medium text-slate-700">
              {t("invoices.invoiceDate")}
            </label>
            <input
              id="inv-date"
              type="date"
              value={invoiceDate}
              onChange={(e) => setInvoiceDate(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            {fieldErrors.invoice_date && (
              <p role="alert" className="text-xs text-red-700">
                {fieldErrors.invoice_date}
              </p>
            )}
          </div>

          <div className="space-y-1">
            <label htmlFor="inv-supply-date" className="block text-sm font-medium text-slate-700">
              {t("invoices.supplyDate")}
            </label>
            <input
              id="inv-supply-date"
              type="date"
              value={supplyDate}
              onChange={(e) => setSupplyDate(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            {fieldErrors.supply_date && (
              <p role="alert" className="text-xs text-red-700">
                {fieldErrors.supply_date}
              </p>
            )}
          </div>

          <div className="space-y-1">
            <label htmlFor="inv-delivery-date" className="block text-sm font-medium text-slate-700">
              {t("invoices.deliveryDate")}
            </label>
            <input
              id="inv-delivery-date"
              type="date"
              value={deliveryDate}
              onChange={(e) => setDeliveryDate(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div className="space-y-1">
            <label htmlFor="inv-po-number" className="block text-sm font-medium text-slate-700">
              {t("invoices.poNumber")}
            </label>
            <input
              id="inv-po-number"
              type="text"
              value={poNumber}
              onChange={(e) => setPoNumber(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div className="space-y-1">
            <label htmlFor="inv-po-date" className="block text-sm font-medium text-slate-700">
              {t("invoices.poDate")}
            </label>
            <input
              id="inv-po-date"
              type="date"
              value={poDate}
              onChange={(e) => setPoDate(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div className="space-y-1">
            <label htmlFor="inv-contract-date" className="block text-sm font-medium text-slate-700">
              {t("invoices.contractDate")}
            </label>
            <input
              id="inv-contract-date"
              type="date"
              value={contractDate}
              onChange={(e) => setContractDate(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div className="space-y-1">
            <label htmlFor="inv-activity" className="block text-sm font-medium text-slate-700">
              {t("invoices.activity")}
            </label>
            <select
              id="inv-activity"
              value={activity}
              onChange={(e) =>
                setActivity(e.target.value as "manufacturing" | "services" | "trading")
              }
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="manufacturing">{t("onboarding.activityManufacturing")}</option>
              <option value="services">{t("onboarding.activityServices")}</option>
              <option value="trading">{t("onboarding.activityTrading")}</option>
            </select>
          </div>

          <div className="space-y-1">
            <label htmlFor="inv-taxable" className="block text-sm font-medium text-slate-700">
              {t("invoices.taxableValue")}
            </label>
            <input
              id="inv-taxable"
              type="text"
              inputMode="decimal"
              value={taxableValue}
              onChange={(e) => setTaxableValue(e.target.value)}
              placeholder="1,00,000.00"
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            {fieldErrors.taxable_value && (
              <p role="alert" className="text-xs text-red-700">
                {fieldErrors.taxable_value}
              </p>
            )}
          </div>

          <div className="space-y-1">
            <label htmlFor="inv-gst" className="block text-sm font-medium text-slate-700">
              {t("invoices.gstAmount")}
            </label>
            <input
              id="inv-gst"
              type="text"
              inputMode="decimal"
              value={gstAmount}
              onChange={(e) => setGstAmount(e.target.value)}
              placeholder="0.00"
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            {fieldErrors.gst_amount && (
              <p role="alert" className="text-xs text-red-700">
                {fieldErrors.gst_amount}
              </p>
            )}
          </div>
        </div>

        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700">
          <p>{t("invoices.totalCalculatedByServer")}</p>
          {savedTotal && (
            <p className="mt-1 font-semibold">
              {t("invoices.serverTotal")}: <MoneyText value={savedTotal} />
            </p>
          )}
        </div>

        <div className="space-y-3">
          <label className="flex items-center gap-2 min-h-11 text-sm text-slate-800 cursor-pointer">
            <input
              type="checkbox"
              checked={hasWrittenAgreement}
              onChange={(e) => setHasWrittenAgreement(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300"
            />
            <span>{t("invoices.hasWrittenAgreement")}</span>
          </label>

          {hasWrittenAgreement && (
            <div className="max-w-xs space-y-1">
              <label htmlFor="inv-agreed-days" className="block text-sm font-medium text-slate-700">
                {t("invoices.agreedDays")}
              </label>
              <input
                id="inv-agreed-days"
                type="number"
                min={0}
                max={365}
                value={agreedDays}
                onChange={(e) => setAgreedDays(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
              <p className="text-xs text-slate-500">{t("invoices.agreedDaysHelper")}</p>
              {fieldErrors.agreed_days && (
                <p role="alert" className="text-xs text-red-700">
                  {fieldErrors.agreed_days}
                </p>
              )}
            </div>
          )}
        </div>

        <div className="space-y-1">
          <label htmlFor="inv-notes" className="block text-sm font-medium text-slate-700">
            {t("buyers.notes")}
          </label>
          <textarea
            id="inv-notes"
            rows={2}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        <button
          type="submit"
          disabled={createInvoice.isPending || updateInvoice.isPending}
          className="min-h-11 rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
        >
          {t("invoices.saveDraft")}
        </button>
      </form>
    </div>
  );
}
