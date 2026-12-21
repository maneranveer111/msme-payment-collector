import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { ApiError } from "../api/client";
import {
  downloadInvoiceImportTemplate,
  useImportInvoices,
} from "../api/hooks/imports";
import type { InvoiceImportResponse } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { ErrorNotice, FileDropzone, StatusChip } from "../components/ui";

const MAX_CSV_BYTES = 1024 * 1024;
const MAX_CSV_ROWS = 500;

export function InvoiceImportPage() {
  const { t } = useTranslation();
  const { activeBusinessId } = useAuth();
  const importMutation = useImportInvoices(activeBusinessId);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dryRunResult, setDryRunResult] = useState<InvoiceImportResponse | null>(null);
  const [committedCount, setCommittedCount] = useState<number | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleTemplateDownload = async () => {
    if (!activeBusinessId) return;
    setErrorMsg(null);
    try {
      const blob = await downloadInvoiceImportTemplate(activeBusinessId);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "invoice-import-template.csv";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleFile = async (file: File) => {
    setErrorMsg(null);
    setDryRunResult(null);
    setCommittedCount(null);

    if (file.size > MAX_CSV_BYTES) {
      setErrorMsg(t("invoices.csvTooLarge"));
      setSelectedFile(null);
      return;
    }

    const text = await new Response(file).text();
    const nonEmptyLines = text.split(/\r?\n/).filter((l) => l.trim().length > 0);
    if (nonEmptyLines.length - 1 > MAX_CSV_ROWS) {
      setErrorMsg(t("invoices.csvTooManyRows"));
      setSelectedFile(null);
      return;
    }

    setSelectedFile(file);
  };

  const runDryRun = async () => {
    if (!selectedFile) return;
    setErrorMsg(null);
    setCommittedCount(null);
    try {
      const res = await importMutation.mutateAsync({ file: selectedFile, dryRun: true });
      setDryRunResult(res);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const runCommit = async () => {
    if (!selectedFile || !dryRunResult || dryRunResult.error_rows > 0) return;
    setErrorMsg(null);
    try {
      const res = await importMutation.mutateAsync({ file: selectedFile, dryRun: false });
      setCommittedCount(res.imported_count);
      setDryRunResult(res);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const canImport =
    Boolean(selectedFile) &&
    Boolean(dryRunResult) &&
    dryRunResult?.dry_run === true &&
    dryRunResult?.error_rows === 0 &&
    !importMutation.isPending;

  return (
    <div className="max-w-4xl space-y-5">
      <Link
        to="/invoices"
        className="inline-flex min-h-11 items-center text-sm font-medium text-blue-700 hover:underline"
      >
        ← {t("invoices.backToList")}
      </Link>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold text-slate-900">{t("invoices.importTitle")}</h1>
        <button
          type="button"
          onClick={() => void handleTemplateDownload()}
          className="min-h-11 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
        >
          {t("invoices.downloadTemplate")}
        </button>
      </div>

      <p className="rounded-lg border border-blue-200 bg-blue-50 p-3 text-sm text-blue-900">
        {t("invoices.importBuyersNote")}
      </p>

      <ErrorNotice message={errorMsg} />

      <FileDropzone
        id="csv-import-input"
        accept=".csv,text/csv"
        label={t("invoices.csvDropzone")}
        buttonLabel={t("invoices.chooseFile")}
        onFileSelected={(f) => void handleFile(f)}
      />

      {selectedFile && (
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-sm font-medium text-slate-800">{selectedFile.name}</span>
          <button
            type="button"
            disabled={importMutation.isPending}
            onClick={() => void runDryRun()}
            className="min-h-11 rounded-lg bg-slate-800 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-900"
          >
            {t("invoices.runDryRun")}
          </button>
          <button
            type="button"
            disabled={!canImport}
            onClick={() => void runCommit()}
            className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
          >
            {t("invoices.importConfirm")}
          </button>
        </div>
      )}

      {committedCount !== null && (
        <div
          role="status"
          className="rounded-xl border border-emerald-300 bg-emerald-50 p-4 text-sm text-emerald-900 space-y-2"
        >
          <p className="font-semibold">
            {t("invoices.importSuccess", { count: committedCount })}
          </p>
          <Link
            to="/invoices?status=DRAFT"
            className="inline-block font-medium text-blue-800 underline"
          >
            {t("invoices.viewDrafts")}
          </Link>
        </div>
      )}

      {dryRunResult && (
        <section className="rounded-xl border border-slate-200 bg-white overflow-hidden">
          <div className="border-b border-slate-200 px-4 py-3 text-sm font-semibold text-slate-900">
            {t("invoices.dryRunSummary", {
              total: dryRunResult.total_rows,
              valid: dryRunResult.valid_rows,
              errors: dryRunResult.error_rows,
            })}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-600">
                <tr>
                  <th className="px-4 py-2">Row</th>
                  <th className="px-4 py-2">{t("common.status")}</th>
                  <th className="px-4 py-2">Errors</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {dryRunResult.results.map((r) => (
                  <tr key={r.row}>
                    <td className="px-4 py-2 font-medium">{r.row}</td>
                    <td className="px-4 py-2">
                      <StatusChip
                        label={r.ok ? "OK" : "Error"}
                        tone={r.ok ? "green" : "red"}
                      />
                    </td>
                    <td className="px-4 py-2 text-xs text-red-700">
                      {r.errors.join("; ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
