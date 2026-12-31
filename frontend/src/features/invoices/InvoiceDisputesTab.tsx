import { useState } from "react";
import { useTranslation } from "react-i18next";

import { translateEnum } from "../../lib/labels";

import { ApiError } from "../../api/client";
import {
  useCreateDispute,
  useInvoiceDisputes,
  useResolveDispute,
  useUpdateDispute,
} from "../../api/hooks/disputes";
import type { DisputeResponse } from "../../api/types";
import {
  DateText,
  Dialog,
  EmptyState,
  ErrorNotice,
  MoneyText,
  StatusChip,
} from "../../components/ui";

export function InvoiceDisputesTab({
  businessId,
  invoiceId,
  canResolve,
  isConfirmed,
}: {
  businessId: string;
  invoiceId: string;
  canResolve: boolean;
  isConfirmed: boolean;
}) {
  const { t } = useTranslation();
  const disputesQuery = useInvoiceDisputes(businessId, invoiceId, true);
  const createDispute = useCreateDispute(businessId, invoiceId);
  const updateDispute = useUpdateDispute(businessId, invoiceId);
  const resolveDispute = useResolveDispute(businessId, invoiceId);

  const [openedOn, setOpenedOn] = useState("");
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [formErr, setFormErr] = useState<string | null>(null);

  const [editing, setEditing] = useState<DisputeResponse | null>(null);
  const [editAmount, setEditAmount] = useState("");
  const [editReason, setEditReason] = useState("");

  const [resolving, setResolving] = useState<DisputeResponse | null>(null);
  const [resolution, setResolution] = useState<
    "settled" | "credit_note" | "withdrawn" | "escalated"
  >("settled");
  const [resolvedOn, setResolvedOn] = useState("");
  const [resolutionNote, setResolutionNote] = useState("");

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormErr(null);
    const normAmt = amount.replace(/,/g, "").trim();
    if (!openedOn || !/^\d+(?:\.\d{1,2})?$/.test(normAmt) || !reason.trim()) {
      setFormErr(t("invoices.invalidMoney"));
      return;
    }
    try {
      await createDispute.mutateAsync({
        opened_on: openedOn,
        disputed_amount: normAmt,
        reason: reason.trim(),
      });
      setOpenedOn("");
      setAmount("");
      setReason("");
    } catch (err) {
      setFormErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    setFormErr(null);
    try {
      await updateDispute.mutateAsync({
        disputeId: editing.id,
        payload: {
          disputed_amount: editAmount.replace(/,/g, "").trim(),
          reason: editReason.trim(),
        },
      });
      setEditing(null);
    } catch (err) {
      setFormErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleResolve = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!resolving) return;
    setFormErr(null);
    try {
      await resolveDispute.mutateAsync({
        disputeId: resolving.id,
        payload: {
          resolution,
          resolved_on: resolvedOn,
          note: resolutionNote.trim() || null,
        },
      });
      setResolving(null);
      setResolvedOn("");
      setResolutionNote("");
    } catch (err) {
      setFormErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  return (
    <div className="space-y-5">
      <ErrorNotice message={formErr} />

      {isConfirmed && (
        <form
          onSubmit={handleCreate}
          className="rounded-xl border border-slate-200 bg-white p-4 space-y-3"
        >
          <h3 className="text-sm font-semibold text-slate-900">
            {t("invoices.addDispute")}
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label htmlFor="disp-date" className="block text-xs font-medium text-slate-700">
                {t("common.date")}
              </label>
              <input
                id="disp-date"
                type="date"
                value={openedOn}
                onChange={(e) => setOpenedOn(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="disp-amt" className="block text-xs font-medium text-slate-700">
                {t("common.amount")}
              </label>
              <input
                id="disp-amt"
                type="text"
                inputMode="decimal"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>
          <div className="space-y-1">
            <label htmlFor="disp-reason" className="block text-xs font-medium text-slate-700">
              {t("common.reason")}
            </label>
            <input
              id="disp-reason"
              type="text"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={createDispute.isPending}
            className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
          >
            {t("invoices.addDispute")}
          </button>
        </form>
      )}

      {disputesQuery.isLoading ? (
        <p className="text-sm text-slate-600">{t("app.loading")}</p>
      ) : disputesQuery.isError ? (
        <ErrorNotice message={disputesQuery.error.message} />
      ) : (disputesQuery.data ?? []).length === 0 ? (
        <EmptyState message={t("invoices.noDisputes")} />
      ) : (
        <ul className="rounded-xl border border-slate-200 bg-white divide-y divide-slate-100">
          {(disputesQuery.data ?? []).map((d) => (
            <li key={d.id} className="p-4 flex flex-wrap items-center justify-between gap-2 text-sm">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusChip
                    label={translateEnum(t, "disputeStatus", d.status)}
                    tone={d.status === "open" ? "amber" : "green"}
                  />
                  <span className="text-xs text-slate-500">
                    {translateEnum(t, "disputeSource", d.source)}
                  </span>
                  <MoneyText value={d.disputed_amount} className="font-semibold" />
                </div>
                <p className="text-slate-700">{d.reason}</p>
                <p className="text-xs text-slate-500">
                  <DateText value={d.opened_on} />
                  {d.resolution
                    ? ` · ${translateEnum(t, "disputeResolution", d.resolution)}`
                    : ""}
                </p>
              </div>
              {d.status === "open" && (
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setEditing(d);
                      setEditAmount(d.disputed_amount);
                      setEditReason(d.reason);
                    }}
                    className="min-h-11 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium"
                  >
                    {t("common.edit")}
                  </button>
                  {canResolve && (
                    <button
                      type="button"
                      onClick={() => setResolving(d)}
                      className="min-h-11 rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white"
                    >
                      {t("invoices.resolveDispute")}
                    </button>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      <Dialog
        open={Boolean(editing)}
        title={t("invoices.editDispute")}
        onClose={() => setEditing(null)}
      >
        <form onSubmit={handleEdit} className="space-y-3">
          <div className="space-y-1">
            <label htmlFor="edit-disp-amt" className="block text-sm font-medium">
              {t("common.amount")}
            </label>
            <input
              id="edit-disp-amt"
              type="text"
              value={editAmount}
              onChange={(e) => setEditAmount(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="space-y-1">
            <label htmlFor="edit-disp-reason" className="block text-sm font-medium">
              {t("common.reason")}
            </label>
            <input
              id="edit-disp-reason"
              type="text"
              value={editReason}
              onChange={(e) => setEditReason(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white"
          >
            {t("common.save")}
          </button>
        </form>
      </Dialog>

      <Dialog
        open={Boolean(resolving)}
        title={t("invoices.resolveDispute")}
        onClose={() => setResolving(null)}
      >
        <form onSubmit={handleResolve} className="space-y-3">
          <div className="space-y-1">
            <label htmlFor="res-kind" className="block text-sm font-medium">
              {t("invoices.resolution")}
            </label>
            <select
              id="res-kind"
              value={resolution}
              onChange={(e) => setResolution(e.target.value as typeof resolution)}
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="settled">settled</option>
              <option value="credit_note">credit_note</option>
              <option value="withdrawn">withdrawn</option>
              <option value="escalated">escalated</option>
            </select>
          </div>
          <div className="space-y-1">
            <label htmlFor="res-date" className="block text-sm font-medium">
              {t("common.date")}
            </label>
            <input
              id="res-date"
              type="date"
              value={resolvedOn}
              onChange={(e) => setResolvedOn(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="space-y-1">
            <label htmlFor="res-note" className="block text-sm font-medium">
              {t("common.note")}
            </label>
            <input
              id="res-note"
              type="text"
              value={resolutionNote}
              onChange={(e) => setResolutionNote(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            className="min-h-11 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white"
          >
            {t("invoices.resolveDispute")}
          </button>
        </form>
      </Dialog>
    </div>
  );
}
