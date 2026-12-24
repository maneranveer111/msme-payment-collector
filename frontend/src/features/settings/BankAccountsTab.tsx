import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "../../api/client";
import {
  useArchiveBankAccount,
  useBankAccounts,
  useCreateBankAccount,
  useUpdateBankAccount,
} from "../../api/hooks/statements";
import type { BankAccountResponse } from "../../api/types";
import {
  ConfirmDialog,
  Dialog,
  EmptyState,
  ErrorNotice,
  StatusChip,
} from "../../components/ui";

export function BankAccountsTab({ businessId }: { businessId: string }) {
  const { t } = useTranslation();
  const accountsQuery = useBankAccounts(businessId, true, true);
  const createAcc = useCreateBankAccount(businessId);
  const archiveAcc = useArchiveBankAccount(businessId);

  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<BankAccountResponse | null>(null);
  const updateAcc = useUpdateBankAccount(businessId, editing?.id ?? "");

  const [label, setLabel] = useState("");
  const [bankName, setBankName] = useState("");
  const [last4, setLast4] = useState("");
  const [formErr, setFormErr] = useState<string | null>(null);
  const [archiveTarget, setArchiveTarget] = useState<BankAccountResponse | null>(null);

  const openCreate = () => {
    setEditing(null);
    setLabel("");
    setBankName("");
    setLast4("");
    setFormErr(null);
    setDialogOpen(true);
  };

  const openEdit = (acc: BankAccountResponse) => {
    setEditing(acc);
    setLabel(acc.label);
    setBankName(acc.bank_name ?? "");
    setLast4(acc.account_last4 ?? "");
    setFormErr(null);
    setDialogOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormErr(null);
    if (!label.trim()) {
      setFormErr(t("settings.accountLabel"));
      return;
    }
    const cleanLast4 = last4.trim();
    if (cleanLast4 && !/^\d{4}$/.test(cleanLast4)) {
      setFormErr(t("settings.accountLast4Error"));
      return;
    }
    const payload = {
      label: label.trim(),
      bank_name: bankName.trim() || null,
      account_last4: cleanLast4 || null,
    };
    try {
      if (editing) {
        await updateAcc.mutateAsync(payload);
      } else {
        await createAcc.mutateAsync(payload);
      }
      setDialogOpen(false);
    } catch (err) {
      setFormErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold text-slate-900">
          {t("settings.bankAccountsTitle")}
        </h2>
        <button
          type="button"
          onClick={openCreate}
          className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
        >
          {t("settings.addBankAccount")}
        </button>
      </div>

      {accountsQuery.isLoading ? (
        <p className="text-sm text-slate-600">{t("app.loading")}</p>
      ) : accountsQuery.isError ? (
        <ErrorNotice message={accountsQuery.error.message} />
      ) : (accountsQuery.data ?? []).length === 0 ? (
        <EmptyState message={t("settings.bankAccountsTitle")} />
      ) : (
        <ul className="divide-y divide-slate-100">
          {(accountsQuery.data ?? []).map((acc) => (
            <li
              key={acc.id}
              className="py-3 flex flex-wrap items-center justify-between gap-2 text-sm"
            >
              <div className="space-y-0.5">
                <div className="flex items-center gap-2">
                  <span className="font-medium text-slate-900">{acc.label}</span>
                  {acc.archived_at && (
                    <StatusChip label={t("buyers.archivedBadge")} tone="slate" />
                  )}
                </div>
                <p className="text-xs text-slate-500">
                  {acc.bank_name ?? "—"}
                  {acc.account_last4 ? ` · ****${acc.account_last4}` : ""}
                </p>
              </div>
              {!acc.archived_at && (
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => openEdit(acc)}
                    className="min-h-11 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium"
                  >
                    {t("common.edit")}
                  </button>
                  <button
                    type="button"
                    onClick={() => setArchiveTarget(acc)}
                    className="min-h-11 rounded-lg border border-red-300 px-3 py-1.5 text-xs font-medium text-red-700"
                  >
                    {t("buyers.archive")}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      <Dialog
        open={dialogOpen}
        title={editing ? t("common.edit") : t("settings.addBankAccount")}
        onClose={() => setDialogOpen(false)}
      >
        <form onSubmit={handleSave} className="space-y-3">
          <ErrorNotice message={formErr} />
          <div className="space-y-1">
            <label htmlFor="ba-label" className="block text-sm font-medium text-slate-700">
              {t("settings.accountLabel")}
            </label>
            <input
              id="ba-label"
              type="text"
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="space-y-1">
            <label htmlFor="ba-bank" className="block text-sm font-medium text-slate-700">
              {t("settings.bankName")}
            </label>
            <input
              id="ba-bank"
              type="text"
              value={bankName}
              onChange={(e) => setBankName(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="space-y-1">
            <label htmlFor="ba-last4" className="block text-sm font-medium text-slate-700">
              {t("settings.accountLast4")}
            </label>
            <input
              id="ba-last4"
              type="text"
              inputMode="numeric"
              maxLength={4}
              value={last4}
              onChange={(e) => setLast4(e.target.value.replace(/\D/g, "").slice(0, 4))}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <p className="text-xs text-amber-800">{t("settings.accountLast4Hint")}</p>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setDialogOpen(false)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm"
            >
              {t("common.cancel")}
            </button>
            <button
              type="submit"
              disabled={createAcc.isPending || updateAcc.isPending}
              className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white"
            >
              {t("common.save")}
            </button>
          </div>
        </form>
      </Dialog>

      <ConfirmDialog
        open={Boolean(archiveTarget)}
        title={t("buyers.archive")}
        description={t("settings.archiveAccountConfirm")}
        danger
        onCancel={() => setArchiveTarget(null)}
        onConfirm={() => {
          if (!archiveTarget) return;
          void archiveAcc
            .mutateAsync(archiveTarget.id)
            .then(() => setArchiveTarget(null));
        }}
      />
    </section>
  );
}
