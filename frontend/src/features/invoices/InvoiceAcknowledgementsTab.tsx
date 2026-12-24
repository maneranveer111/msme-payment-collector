import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "../../api/client";
import { useInvoiceDocuments } from "../../api/hooks/documents";
import {
  useCreateAcknowledgement,
  useInvoiceAcknowledgements,
} from "../../api/hooks/reminders";
import {
  DateText,
  Dialog,
  EmptyState,
  ErrorNotice,
} from "../../components/ui";

interface Props {
  businessId: string;
  invoiceId: string;
  isConfirmed: boolean;
}

export function InvoiceAcknowledgementsTab({
  businessId,
  invoiceId,
  isConfirmed,
}: Props) {
  const { t } = useTranslation();
  const acksQuery = useInvoiceAcknowledgements(businessId, invoiceId);
  const docsQuery = useInvoiceDocuments(businessId, invoiceId, false, isConfirmed);
  const createMut = useCreateAcknowledgement(businessId, invoiceId);

  const [addOpen, setAddOpen] = useState(false);
  const [acknowledgedOn, setAcknowledgedOn] = useState(() =>
    new Date().toISOString().slice(0, 10)
  );
  const [kind, setKind] = useState<
    "email" | "letter" | "signed_statement" | "part_payment_letter" | "other"
  >("email");
  const [documentId, setDocumentId] = useState("");
  const [note, setNote] = useState("");
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const items = acksQuery.data ?? [];

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrMsg(null);
    try {
      await createMut.mutateAsync({
        acknowledged_on: acknowledgedOn,
        kind,
        document_id: documentId || null,
        note: note.trim() || null,
      });
      setAddOpen(false);
      setDocumentId("");
      setNote("");
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-base font-semibold text-slate-900">
          {t("acknowledgements.title")}
        </h2>
        {isConfirmed && (
          <button
            type="button"
            onClick={() => {
              setErrMsg(null);
              setAddOpen(true);
            }}
            className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
          >
            {t("acknowledgements.addAcknowledgement")}
          </button>
        )}
      </div>

      <div
        role="note"
        className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-2.5 text-xs text-blue-900"
      >
        {t("acknowledgements.infoNote")}
      </div>

      <ErrorNotice message={errMsg} />

      {acksQuery.isLoading ? (
        <div className="py-6 text-center text-sm text-slate-600" role="status">
          {t("app.loading")}
        </div>
      ) : acksQuery.isError ? (
        <ErrorNotice message={acksQuery.error.message} />
      ) : items.length === 0 ? (
        <EmptyState message={t("acknowledgements.noAcknowledgements")} />
      ) : (
        <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
          {items.map((a) => (
            <li key={a.id} className="p-4 text-sm space-y-0.5">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-slate-900">{a.kind}</span>
                <span className="text-xs text-slate-600">
                  <DateText value={a.acknowledged_on} />
                </span>
              </div>
              {a.note && <p className="text-xs text-slate-600">{a.note}</p>}
            </li>
          ))}
        </ul>
      )}

      <Dialog
        open={addOpen}
        title={t("acknowledgements.addAcknowledgement")}
        onClose={() => setAddOpen(false)}
      >
        <form onSubmit={handleCreate} className="space-y-3 text-sm">
          <div>
            <label htmlFor="ack-date" className="block text-sm font-medium mb-1">
              {t("acknowledgements.acknowledgedOn")}
            </label>
            <input
              id="ack-date"
              type="date"
              required
              value={acknowledgedOn}
              onChange={(e) => setAcknowledgedOn(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="ack-kind" className="block text-sm font-medium mb-1">
              {t("acknowledgements.kind")}
            </label>
            <select
              id="ack-kind"
              value={kind}
              onChange={(e) =>
                setKind(
                  e.target.value as
                    | "email"
                    | "letter"
                    | "signed_statement"
                    | "part_payment_letter"
                    | "other"
                )
              }
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="email">email</option>
              <option value="letter">letter</option>
              <option value="signed_statement">signed_statement</option>
              <option value="part_payment_letter">part_payment_letter</option>
              <option value="other">other</option>
            </select>
          </div>
          <div>
            <label htmlFor="ack-doc" className="block text-sm font-medium mb-1">
              {t("acknowledgements.document")}
            </label>
            <select
              id="ack-doc"
              value={documentId}
              onChange={(e) => setDocumentId(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">—</option>
              {(docsQuery.data ?? []).map((d) => (
                <option key={d.id} value={d.id}>
                  {d.original_filename ?? d.kind}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="ack-note" className="block text-sm font-medium mb-1">
              {t("buyers.notes")}
            </label>
            <input
              id="ack-note"
              type="text"
              maxLength={500}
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
    </div>
  );
}
