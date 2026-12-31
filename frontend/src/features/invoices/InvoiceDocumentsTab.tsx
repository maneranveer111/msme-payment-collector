import { useState } from "react";
import { useTranslation } from "react-i18next";

import { translateEnum } from "../../lib/labels";

import { ApiError } from "../../api/client";
import {
  downloadDocumentBlob,
  useDeleteDocument,
  useEvidenceManifest,
  useInvoiceDocuments,
  useUploadDocument,
} from "../../api/hooks/documents";
import {
  CopyButton,
  DateText,
  Dialog,
  EmptyState,
  ErrorNotice,
  FileDropzone,
} from "../../components/ui";

const MAX_BYTES = 5 * 1024 * 1024;
const ALLOWED_MIME_OR_EXT = [
  "application/pdf",
  "image/jpeg",
  "image/png",
  "image/webp",
];

const DOC_KINDS = [
  "invoice_copy",
  "purchase_order",
  "challan",
  "e_way_bill",
  "transport_receipt",
  "buyer_email",
  "payment_proof",
  "cheque_image",
  "cash_receipt",
  "dispute_letter",
  "other",
];

export function InvoiceDocumentsTab({
  businessId,
  invoiceId,
  isOwner,
  isCancelled,
}: {
  businessId: string;
  invoiceId: string;
  isOwner: boolean;
  isCancelled: boolean;
}) {
  const { t } = useTranslation();
  const [includeDeleted, setIncludeDeleted] = useState(false);
  const [kind, setKind] = useState("invoice_copy");
  const [uploadErr, setUploadErr] = useState<string | null>(null);
  const [manifestOpen, setManifestOpen] = useState(false);
  const [deleteTargetId, setDeleteTargetId] = useState<string | null>(null);
  const [deleteReason, setDeleteReason] = useState("");
  const [deleteErr, setDeleteErr] = useState<string | null>(null);

  const docsQuery = useInvoiceDocuments(businessId, invoiceId, includeDeleted, true);
  const manifestQuery = useEvidenceManifest(businessId, invoiceId, manifestOpen);
  const uploadDoc = useUploadDocument(businessId, invoiceId);
  const deleteDoc = useDeleteDocument(businessId, invoiceId);

  const handleFile = async (file: File) => {
    setUploadErr(null);
    if (file.size > MAX_BYTES) {
      setUploadErr(t("invoices.fileTooLarge"));
      return;
    }
    const lowerName = file.name.toLowerCase();
    const extOk =
      lowerName.endsWith(".pdf") ||
      lowerName.endsWith(".jpg") ||
      lowerName.endsWith(".jpeg") ||
      lowerName.endsWith(".png") ||
      lowerName.endsWith(".webp");
    if (!ALLOWED_MIME_OR_EXT.includes(file.type) && !extOk) {
      setUploadErr(t("invoices.invalidFileType"));
      return;
    }

    try {
      await uploadDoc.mutateAsync({ file, kind });
    } catch (err) {
      setUploadErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleDownload = async (docId: string, filename: string) => {
    setUploadErr(null);
    try {
      const blob = await downloadDocumentBlob(businessId, docId);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setUploadErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleDelete = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!deleteTargetId) return;
    if (!deleteReason.trim()) {
      setDeleteErr(t("invoices.deleteReasonRequired"));
      return;
    }
    setDeleteErr(null);
    try {
      await deleteDoc.mutateAsync({ docId: deleteTargetId, reason: deleteReason.trim() });
      setDeleteTargetId(null);
      setDeleteReason("");
    } catch (err) {
      setDeleteErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  return (
    <div className="space-y-5">
      <ErrorNotice message={uploadErr} />

      {!isCancelled && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
          <div className="max-w-xs space-y-1">
            <label htmlFor="doc-kind" className="block text-xs font-medium text-slate-700">
              {t("invoices.documentKind")}
            </label>
            <select
              id="doc-kind"
              value={kind}
              onChange={(e) => setKind(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              {DOC_KINDS.map((k) => (
                <option key={k} value={k}>
                  {k}
                </option>
              ))}
            </select>
          </div>
          <FileDropzone
            id="doc-upload-input"
            accept=".pdf,.jpg,.jpeg,.png,.webp"
            label={t("invoices.dropzoneLabel")}
            buttonLabel={t("invoices.chooseFile")}
            onFileSelected={(f) => void handleFile(f)}
          />
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        {isOwner && (
          <label className="min-h-11 inline-flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={includeDeleted}
              onChange={(e) => setIncludeDeleted(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300"
            />
            <span>{t("invoices.includeDeleted")}</span>
          </label>
        )}
        <button
          type="button"
          onClick={() => setManifestOpen((p) => !p)}
          className="min-h-11 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-medium text-slate-800 hover:bg-slate-50"
        >
          {t("invoices.evidenceManifest")}
        </button>
      </div>

      {manifestOpen && (
        <section className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-2">
          {manifestQuery.isLoading ? (
            <p className="text-xs text-slate-600">{t("app.loading")}</p>
          ) : manifestQuery.data ? (
            <>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-semibold">{t("invoices.manifestHash")}:</span>
                <code className="rounded bg-white px-2 py-1 border border-slate-200 break-all">
                  {manifestQuery.data.manifest_sha256}
                </code>
                <CopyButton text={manifestQuery.data.manifest_sha256} />
              </div>
              <ul className="text-xs text-slate-700 space-y-1">
                {manifestQuery.data.documents.map((d) => (
                  <li key={d.id}>
                    {d.kind} — {d.original_filename} ({d.sha256.slice(0, 12)}…)
                  </li>
                ))}
              </ul>
            </>
          ) : null}
        </section>
      )}

      {docsQuery.isLoading ? (
        <p className="text-sm text-slate-600">{t("app.loading")}</p>
      ) : docsQuery.isError ? (
        <ErrorNotice message={docsQuery.error.message} />
      ) : (docsQuery.data ?? []).length === 0 ? (
        <EmptyState message={t("invoices.noDocuments")} />
      ) : (
        <ul className="rounded-xl border border-slate-200 bg-white divide-y divide-slate-100">
          {(docsQuery.data ?? []).map((doc) => (
            <li key={doc.id} className="p-3.5 flex flex-wrap items-center justify-between gap-2 text-sm">
              <div className="space-y-0.5 min-w-0">
                <p className={`font-medium ${doc.deleted_at ? "line-through text-slate-400" : "text-slate-900"}`}>
                  {doc.original_filename}{" "}
                  <span className="text-xs text-slate-500">
                    ({translateEnum(t, "documentKind", doc.kind)})
                  </span>
                </p>
                <p className="text-xs text-slate-500">
                  {doc.size_bytes} B · SHA-256: {doc.sha256.slice(0, 12)}… · <DateText value={doc.uploaded_at} />
                </p>
                {doc.deleted_reason && (
                  <p className="text-xs text-red-700">{doc.deleted_reason}</p>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <CopyButton text={doc.sha256} label="SHA-256" />
                {!doc.deleted_at && (
                  <button
                    type="button"
                    onClick={() => void handleDownload(doc.id, doc.original_filename)}
                    className="min-h-11 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    {t("common.download")}
                  </button>
                )}
                {isOwner && !doc.deleted_at && (
                  <button
                    type="button"
                    onClick={() => setDeleteTargetId(doc.id)}
                    className="min-h-11 rounded-lg border border-red-300 px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50"
                  >
                    {t("common.delete")}
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}

      <Dialog
        open={Boolean(deleteTargetId)}
        title={t("invoices.deleteDocTitle")}
        onClose={() => setDeleteTargetId(null)}
      >
        <form onSubmit={handleDelete} className="space-y-3">
          <ErrorNotice message={deleteErr} />
          <div className="space-y-1">
            <label htmlFor="doc-del-reason" className="block text-sm font-medium text-slate-700">
              {t("common.reason")}
            </label>
            <input
              id="doc-del-reason"
              type="text"
              value={deleteReason}
              onChange={(e) => setDeleteReason(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setDeleteTargetId(null)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm"
            >
              {t("common.cancel")}
            </button>
            <button
              type="submit"
              disabled={deleteDoc.isPending}
              className="min-h-11 rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-700"
            >
              {t("common.delete")}
            </button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
