import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { ApiError } from "../api/client";
import { useBuyers } from "../api/hooks";
import { formatDate } from "../lib/format";
import { translateEnum } from "../lib/labels";
import {
  useBankAccounts,
  useCreatePaymentFromRow,
  useIgnoreStatementRow,
  useImportStatement,
  useMatchStatementRow,
  usePreviewStatement,
  usePurgeStatementFile,
  useRedactUnmatchedRows,
  useStatementRows,
  useStatements,
  useUnignoreStatementRow,
} from "../api/hooks/statements";
import type { StatementPreviewResponse, StatementRowResponse } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import {
  ConfirmDialog,
  DateText,
  Dialog,
  EmptyState,
  ErrorNotice,
  FileDropzone,
  MoneyText,
  StatusChip,
} from "../components/ui";
import { NoAccessPage } from "./NoAccessPage";

const MAX_STMT_BYTES = 2 * 1024 * 1024;
const PAGE_LIMIT = 20;

function inferModeFromRefs(row: StatementRowResponse): "upi" | "neft_rtgs" | "cheque" | "other" {
  const refs = (row.extracted_refs ?? []) as Array<{ kind?: string }>;
  const kinds = new Set(refs.map((r) => String(r.kind ?? "").toLowerCase()));
  if (kinds.has("upi")) return "upi";
  if (kinds.has("neft") || kinds.has("rtgs") || kinds.has("imps") || kinds.has("neft_rtgs")) {
    return "neft_rtgs";
  }
  if (kinds.has("cheque") || kinds.has("chq")) return "cheque";
  return "other";
}

export function StatementsPage() {
  const { activeBusinessId, activeRole } = useAuth();

  if (activeRole === "staff") {
    return <NoAccessPage />;
  }

  return <StatementsContent businessId={activeBusinessId} isOwner={activeRole === "owner"} />;
}

function StatementsContent({
  businessId,
  isOwner,
}: {
  businessId: string | null;
  isOwner: boolean;
}) {
  const { t } = useTranslation();
  const bankAccountsQuery = useBankAccounts(businessId, false, true);
  const uploadsQuery = useStatements(businessId, true);
  const buyersQuery = useBuyers(businessId, { limit: 200, offset: 0, includeArchived: false });
  const previewMut = usePreviewStatement(businessId);
  const importMut = useImportStatement(businessId);
  const purgeMut = usePurgeStatementFile(businessId);
  const redactMut = useRedactUnmatchedRows(businessId);

  const [selectedAccountId, setSelectedAccountId] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewData, setPreviewData] = useState<StatementPreviewResponse | null>(null);
  const [importBanner, setImportBanner] = useState<string | null>(null);
  const [uploadErr, setUploadErr] = useState<string | null>(null);

  const [activeUploadId, setActiveUploadId] = useState<string | null>(null);
  const [dirFilter, setDirFilter] = useState("");
  const [stateFilter, setStateFilter] = useState("");
  const [searchFilter, setSearchFilter] = useState("");
  const [offset, setOffset] = useState(0);

  const rowsQuery = useStatementRows(
    businessId,
    activeUploadId ?? undefined,
    {
      direction: dirFilter || undefined,
      state: stateFilter || undefined,
      search: searchFilter || undefined,
      limit: PAGE_LIMIT,
      offset,
    },
    Boolean(activeUploadId)
  );

  const matchMut = useMatchStatementRow(businessId, activeUploadId ?? "");
  const createPmtMut = useCreatePaymentFromRow(businessId, activeUploadId ?? "");
  const ignoreMut = useIgnoreStatementRow(businessId, activeUploadId ?? "");
  const unignoreMut = useUnignoreStatementRow(businessId, activeUploadId ?? "");

  const [rowErr, setRowErr] = useState<string | null>(null);
  const [matchTarget, setMatchTarget] = useState<{
    rowId: string;
    paymentId: string;
  } | null>(null);
  const [matchNote, setMatchNote] = useState("");

  const [createTarget, setCreateTarget] = useState<StatementRowResponse | null>(null);
  const [createBuyerId, setCreateBuyerId] = useState("");
  const [createMode, setCreateMode] = useState<
    "cash" | "cheque" | "upi" | "neft_rtgs" | "other"
  >("other");
  const [createAllocate, setCreateAllocate] = useState<"none" | "auto">("auto");

  const [ignoreTarget, setIgnoreTarget] = useState<StatementRowResponse | null>(null);
  const [ignoreReason, setIgnoreReason] = useState("");

  const [purgeOpen, setPurgeOpen] = useState(false);
  const [purgeReason, setPurgeReason] = useState("");
  const [redactOpen, setRedactOpen] = useState(false);

  const handleFileSelected = (file: File) => {
    setUploadErr(null);
    setPreviewData(null);
    setImportBanner(null);
    if (file.size > MAX_STMT_BYTES) {
      setUploadErr(t("statements.csvTooLarge"));
      setSelectedFile(null);
      return;
    }
    if (!file.name.toLowerCase().endsWith(".csv") && file.type !== "text/csv") {
      setUploadErr(t("statements.csvOnly"));
      setSelectedFile(null);
      return;
    }
    setSelectedFile(file);
  };

  const handlePreview = async () => {
    if (!selectedFile) return;
    setUploadErr(null);
    try {
      const res = await previewMut.mutateAsync(selectedFile);
      setPreviewData(res);
    } catch (err) {
      setUploadErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleImport = async () => {
    if (!selectedFile || !selectedAccountId || !previewData) return;
    setUploadErr(null);
    try {
      const res = await importMut.mutateAsync({
        file: selectedFile,
        bankAccountId: selectedAccountId,
      });
      setImportBanner(
        t("statements.importSummary", {
          newCount: res.rows_new,
          dupCount: res.rows_duplicate,
          warnCount: res.rows_warning,
        })
      );
      setActiveUploadId(res.id);
      setSelectedFile(null);
      setPreviewData(null);
    } catch (err) {
      setUploadErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const activeUpload = (uploadsQuery.data ?? []).find((u) => u.id === activeUploadId);
  const rows = rowsQuery.data?.items ?? [];
  const totalRows = rowsQuery.data?.total ?? 0;

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-slate-900">{t("statements.title")}</h1>

      <p className="rounded-lg border border-blue-200 bg-blue-50 p-3 text-sm text-blue-900">
        {t("statements.privacyNote")}
      </p>

      <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-4">
        <ErrorNotice message={uploadErr} />
        {importBanner && (
          <div role="status" className="rounded-lg border border-emerald-300 bg-emerald-50 p-3 text-sm text-emerald-900">
            {importBanner}
          </div>
        )}

        <div className="max-w-sm space-y-1">
          <label htmlFor="stmt-account" className="block text-sm font-medium text-slate-700">
            {t("statements.selectBankAccount")}
          </label>
          <select
            id="stmt-account"
            value={selectedAccountId}
            onChange={(e) => setSelectedAccountId(e.target.value)}
            className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">-- {t("statements.selectBankAccount")} --</option>
            {(bankAccountsQuery.data ?? []).map((ba) => (
              <option key={ba.id} value={ba.id}>
                {ba.label} {ba.account_last4 ? `(****${ba.account_last4})` : ""}
              </option>
            ))}
          </select>
        </div>

        <FileDropzone
          id="stmt-csv-input"
          accept=".csv,text/csv"
          label={t("statements.chooseCsv")}
          buttonLabel={t("invoices.chooseFile")}
          onFileSelected={handleFileSelected}
        />

        {selectedFile && (
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-sm font-medium">{selectedFile.name}</span>
            <button
              type="button"
              disabled={previewMut.isPending}
              onClick={() => void handlePreview()}
              className="min-h-11 rounded-lg bg-slate-800 px-4 py-2 text-sm font-semibold text-white"
            >
              {t("statements.preview")}
            </button>
            <button
              type="button"
              disabled={!previewData || !selectedAccountId || importMut.isPending}
              onClick={() => void handleImport()}
              className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
            >
              {t("statements.import")}
            </button>
          </div>
        )}

        {previewData && (
          <div className="space-y-3 border-t border-slate-200 pt-3 text-xs">
            <p className="font-semibold text-slate-900">
              {t("statements.detectedMapping")}:{" "}
              {Object.entries(
                previewData.detected_mapping as Record<string, unknown>
              )
                .map(([k, v]) => `${k} → ${String(v)}`)
                .join(", ")}
            </p>
            {previewData.warnings.length > 0 && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-amber-900">
                <p className="font-semibold">{t("statements.warnings")}:</p>
                <ul className="list-disc list-inside">
                  {previewData.warnings.map((w, i) => (
                    <li key={i}>{String(w)}</li>
                  ))}
                </ul>
              </div>
            )}
            <div className="overflow-x-auto">
              <table className="w-full text-left">
                <thead className="bg-slate-50 border-b border-slate-200">
                  <tr>
                    <th className="px-2 py-1.5">{t("common.date")}</th>
                    <th className="px-2 py-1.5">Narration</th>
                    <th className="px-2 py-1.5">Debit</th>
                    <th className="px-2 py-1.5">Credit</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {previewData.rows.slice(0, 20).map((r, i) => (
                    <tr key={i}>
                      <td className="px-2 py-1.5">
                        {r.txn_date ? formatDate(String(r.txn_date)) : "—"}
                      </td>
                      <td className="px-2 py-1.5">{String(r.narration ?? "")}</td>
                      <td className="px-2 py-1.5"><MoneyText value={String(r.debit ?? "0.00")} /></td>
                      <td className="px-2 py-1.5"><MoneyText value={String(r.credit ?? "0.00")} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
        <h2 className="text-base font-semibold text-slate-900">
          {t("statements.uploadsTitle")}
        </h2>
        {uploadsQuery.isLoading ? (
          <p className="text-sm text-slate-600">{t("app.loading")}</p>
        ) : (uploadsQuery.data ?? []).length === 0 ? (
          <EmptyState message={t("statements.noUploads")} />
        ) : (
          <ul className="divide-y divide-slate-100">
            {(uploadsQuery.data ?? []).map((u) => (
              <li key={u.id} className="py-2.5 flex flex-wrap items-center justify-between gap-2 text-sm">
                <div>
                  <button
                    type="button"
                    onClick={() => {
                      setActiveUploadId(u.id);
                      setOffset(0);
                    }}
                    className={`inline-flex min-h-11 min-w-11 items-center font-semibold hover:underline ${
                      activeUploadId === u.id ? "text-blue-800" : "text-slate-900"
                    }`}
                  >
                    {u.filename}
                  </button>
                  <p className="text-xs text-slate-500">
                    <DateText value={u.created_at} /> · +{u.rows_new} / dup {u.rows_duplicate} / warn {u.rows_warning}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setActiveUploadId(u.id);
                    setOffset(0);
                  }}
                  className="min-h-11 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium"
                >
                  {u.rows_total} rows
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {activeUpload && (
        <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-bold text-slate-900">{activeUpload.filename}</h2>
            <div className="flex flex-wrap gap-2">
              {!activeUpload.file_purged_at && (
                <button
                  type="button"
                  onClick={() => setPurgeOpen(true)}
                  className="min-h-11 rounded-lg border border-red-300 px-3 py-1.5 text-xs font-medium text-red-700"
                >
                  {t("statements.purgeFile")}
                </button>
              )}
              {isOwner && (
                <button
                  type="button"
                  onClick={() => setRedactOpen(true)}
                  className="min-h-11 rounded-lg border border-amber-400 px-3 py-1.5 text-xs font-medium text-amber-900"
                >
                  {t("statements.redactUnmatched")}
                </button>
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <select
              aria-label={t("statements.directionAll")}
              value={dirFilter}
              onChange={(e) => {
                setDirFilter(e.target.value);
                setOffset(0);
              }}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="">{t("statements.directionAll")}</option>
              <option value="credit">{t("statements.directionCredit")}</option>
              <option value="debit">{t("statements.directionDebit")}</option>
            </select>
            <select
              aria-label={t("statements.stateAll")}
              value={stateFilter}
              onChange={(e) => {
                setStateFilter(e.target.value);
                setOffset(0);
              }}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="">{t("statements.stateAll")}</option>
              <option value="unmatched">{t("statements.stateUnmatched")}</option>
              <option value="matched">{t("statements.stateMatched")}</option>
              <option value="ignored">{t("statements.stateIgnored")}</option>
            </select>
            <input
              type="search"
              value={searchFilter}
              onChange={(e) => {
                setSearchFilter(e.target.value);
                setOffset(0);
              }}
              placeholder={t("statements.searchNarration")}
              className="min-h-11 rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <ErrorNotice message={rowErr} />

          {rowsQuery.isLoading ? (
            <p className="text-sm text-slate-600">{t("app.loading")}</p>
          ) : rows.length === 0 ? (
            <EmptyState message={t("statements.noRows")} />
          ) : (
            <ul className="divide-y divide-slate-200">
              {rows.map((row) => {
                const isCredit = row.credit !== "0.00" && row.credit !== "0";
                const suggestions = (row.suggestions ?? []) as Array<{
                  payment_id: string;
                  score: number;
                  reasons?: string[];
                  ambiguous?: boolean;
                  buyer_name?: string;
                }>;
                const hasAmbiguous = suggestions.some((s) => s.ambiguous);

                return (
                  <li key={row.id} className="py-3.5 space-y-2 text-sm">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="space-y-0.5">
                        <p className="font-medium text-slate-900">
                          <DateText value={row.txn_date} /> — {row.narration}
                        </p>
                        <p className="text-xs text-slate-600">
                          {isCredit ? (
                            <span className="font-semibold text-emerald-700">
                              +<MoneyText value={row.credit} />
                            </span>
                          ) : (
                            <span className="text-slate-600">
                              -<MoneyText value={row.debit} /> ({t("statements.notApplicable")})
                            </span>
                          )}
                        </p>
                      </div>
                      <StatusChip
                        label={translateEnum(t, "statementRowState", row.state)}
                        tone={
                          row.state === "matched"
                            ? "green"
                            : row.state === "ignored"
                              ? "slate"
                              : "amber"
                        }
                      />
                    </div>

                    {row.matched_payment_id && (
                      <p className="text-xs">
                        {t("statements.matchedTo")}:{" "}
                        <Link
                          to={`/payments/${row.matched_payment_id}`}
                          className="text-blue-700 underline"
                        >
                          {row.matched_payment_id}
                        </Link>
                      </p>
                    )}

                    {isCredit && row.state === "unmatched" && (
                      <div className="space-y-2 pl-2 border-l-2 border-slate-200">
                        {hasAmbiguous && (
                          <p role="note" className="text-xs font-medium text-amber-800">
                            {t("statements.ambiguousWarning")}
                          </p>
                        )}
                        {suggestions.map((sug) => (
                          <div
                            key={sug.payment_id}
                            className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-50 p-2 text-xs"
                          >
                            <div className="space-y-0.5">
                              <div className="flex items-center gap-1.5">
                                <StatusChip label={`${sug.score}%`} tone="blue" />
                                {sug.ambiguous && (
                                  <StatusChip
                                    label={t("statements.ambiguousBadge")}
                                    tone="amber"
                                  />
                                )}
                                {sug.buyer_name && (
                                  <span className="font-medium">{sug.buyer_name}</span>
                                )}
                              </div>
                              {sug.reasons && (
                                <p className="text-slate-600">{sug.reasons.join("; ")}</p>
                              )}
                            </div>
                            <button
                              type="button"
                              onClick={() => {
                                setMatchNote("");
                                setMatchTarget({ rowId: row.id, paymentId: sug.payment_id });
                              }}
                              className="min-h-11 rounded-lg bg-blue-700 px-3 py-1.5 font-semibold text-white"
                            >
                              {t("statements.matchThisPayment")}
                            </button>
                          </div>
                        ))}

                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              setCreateTarget(row);
                              setCreateMode(inferModeFromRefs(row));
                            }}
                            className="min-h-11 rounded-lg border border-blue-700 px-3 py-1.5 text-xs font-semibold text-blue-700"
                          >
                            {t("statements.createPayment")}
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setIgnoreReason("");
                              setIgnoreTarget(row);
                            }}
                            className="min-h-11 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                          >
                            {t("statements.ignoreRow")}
                          </button>
                        </div>
                      </div>
                    )}

                    {isCredit && row.state === "ignored" && (
                      <button
                        type="button"
                        onClick={() => void unignoreMut.mutateAsync(row.id)}
                        className="min-h-11 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                      >
                        {t("statements.unignoreRow")}
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          )}

          <div className="flex items-center justify-between text-xs text-slate-600 pt-2 border-t border-slate-200">
            <span>
              {t("common.pageInfo", {
                from: totalRows === 0 ? 0 : offset + 1,
                to: Math.min(offset + PAGE_LIMIT, totalRows),
                total: totalRows,
              })}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_LIMIT))}
                className="min-h-11 rounded-lg border border-slate-300 px-3 py-1.5 disabled:opacity-50"
              >
                {t("common.prev")}
              </button>
              <button
                type="button"
                disabled={offset + PAGE_LIMIT >= totalRows}
                onClick={() => setOffset(offset + PAGE_LIMIT)}
                className="min-h-11 rounded-lg border border-slate-300 px-3 py-1.5 disabled:opacity-50"
              >
                {t("common.next")}
              </button>
            </div>
          </div>
        </section>
      )}

      <Dialog
        open={Boolean(matchTarget)}
        title={t("statements.matchThisPayment")}
        onClose={() => setMatchTarget(null)}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!matchTarget) return;
            setRowErr(null);
            void matchMut
              .mutateAsync({
                rowId: matchTarget.rowId,
                paymentId: matchTarget.paymentId,
                note: matchNote.trim() || null,
              })
              .then(() => setMatchTarget(null))
              .catch((err) => {
                setMatchTarget(null);
                setRowErr(
                  err instanceof ApiError ? err.message : t("app.somethingWentWrong")
                );
              });
          }}
          className="space-y-3"
        >
          <div className="space-y-1">
            <label htmlFor="stmt-match-note" className="block text-sm font-medium">
              {t("statements.matchNote")}
            </label>
            <input
              id="stmt-match-note"
              type="text"
              value={matchNote}
              onChange={(e) => setMatchNote(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white"
          >
            {t("common.confirm")}
          </button>
        </form>
      </Dialog>

      <Dialog
        open={Boolean(createTarget)}
        title={t("statements.createPayment")}
        onClose={() => setCreateTarget(null)}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!createTarget || !createBuyerId) return;
            setRowErr(null);
            void createPmtMut
              .mutateAsync({
                rowId: createTarget.id,
                buyerId: createBuyerId,
                mode: createMode,
                allocate: createAllocate,
              })
              .then(() => setCreateTarget(null))
              .catch((err) => {
                setCreateTarget(null);
                setRowErr(
                  err instanceof ApiError ? err.message : t("app.somethingWentWrong")
                );
              });
          }}
          className="space-y-3"
        >
          <div className="space-y-1">
            <label htmlFor="cp-buyer" className="block text-sm font-medium">
              {t("invoices.buyer")}
            </label>
            <select
              id="cp-buyer"
              value={createBuyerId}
              onChange={(e) => setCreateBuyerId(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="">-- {t("invoices.buyer")} --</option>
              {(buyersQuery.data?.items ?? []).map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          </div>
          <div className="space-y-1">
            <label htmlFor="cp-mode" className="block text-sm font-medium">
              {t("payments.mode")}
            </label>
            <select
              id="cp-mode"
              value={createMode}
              onChange={(e) => setCreateMode(e.target.value as typeof createMode)}
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="upi">upi</option>
              <option value="neft_rtgs">neft_rtgs</option>
              <option value="cheque">cheque</option>
              <option value="cash">cash</option>
              <option value="other">other</option>
            </select>
          </div>
          <div className="space-y-1">
            <label htmlFor="cp-alloc" className="block text-sm font-medium">
              {t("payments.allocate")}
            </label>
            <select
              id="cp-alloc"
              value={createAllocate}
              onChange={(e) => setCreateAllocate(e.target.value as "none" | "auto")}
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="auto">auto</option>
              <option value="none">none</option>
            </select>
          </div>
          <button
            type="submit"
            className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white"
          >
            {t("statements.createPayment")}
          </button>
        </form>
      </Dialog>

      <Dialog
        open={Boolean(ignoreTarget)}
        title={t("statements.ignoreRow")}
        onClose={() => setIgnoreTarget(null)}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!ignoreTarget || !ignoreReason.trim()) return;
            void ignoreMut
              .mutateAsync({ rowId: ignoreTarget.id, reason: ignoreReason.trim() })
              .then(() => setIgnoreTarget(null));
          }}
          className="space-y-3"
        >
          <div className="space-y-1">
            <label htmlFor="ign-reason" className="block text-sm font-medium">
              {t("statements.ignoreReason")}
            </label>
            <input
              id="ign-reason"
              type="text"
              value={ignoreReason}
              onChange={(e) => setIgnoreReason(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            className="min-h-11 rounded-lg bg-slate-800 px-4 py-2 text-sm font-semibold text-white"
          >
            {t("statements.ignoreRow")}
          </button>
        </form>
      </Dialog>

      <Dialog
        open={purgeOpen}
        title={t("statements.purgeFile")}
        onClose={() => setPurgeOpen(false)}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!activeUploadId || !purgeReason.trim()) return;
            void purgeMut
              .mutateAsync({ uploadId: activeUploadId, reason: purgeReason.trim() })
              .then(() => {
                setPurgeOpen(false);
                setPurgeReason("");
              });
          }}
          className="space-y-3"
        >
          <p className="text-xs text-slate-600">{t("statements.purgeFileDesc")}</p>
          <div className="space-y-1">
            <label htmlFor="purge-reason" className="block text-sm font-medium">
              {t("common.reason")}
            </label>
            <input
              id="purge-reason"
              type="text"
              value={purgeReason}
              onChange={(e) => setPurgeReason(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={!purgeReason.trim()}
            className="min-h-11 rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
          >
            {t("statements.purgeFile")}
          </button>
        </form>
      </Dialog>

      <ConfirmDialog
        open={redactOpen}
        title={t("statements.redactConfirmTitle")}
        description={t("statements.redactConfirmDesc")}
        danger
        onCancel={() => setRedactOpen(false)}
        onConfirm={() => {
          if (!activeUploadId) return;
          void redactMut.mutateAsync(activeUploadId).then(() => setRedactOpen(false));
        }}
      />
    </div>
  );
}
