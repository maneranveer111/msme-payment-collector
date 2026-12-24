import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { ApiError } from "../../api/client";
import {
  useCreateManualReminder,
  usePreviewInvoiceReminder,
  useReminders,
  useTemplateReview,
} from "../../api/hooks/reminders";
import {
  DateText,
  Dialog,
  EmptyState,
  ErrorNotice,
  MoneyText,
  StatusChip,
} from "../../components/ui";
import { reminderStatusTone } from "../../pages/RemindersPage";

interface Props {
  businessId: string;
  invoiceId: string;
  canCreate: boolean;
}

export function InvoiceRemindersTab({ businessId, invoiceId, canCreate }: Props) {
  const { t } = useTranslation();
  const remindersQuery = useReminders(businessId, { invoiceId, limit: 50 });
  const templateReviewQuery = useTemplateReview();
  const previewMut = usePreviewInvoiceReminder(businessId, invoiceId);
  const createMut = useCreateManualReminder(businessId, invoiceId);

  const [dialogOpen, setDialogOpen] = useState(false);
  const [tone, setTone] = useState<"POLITE" | "FIRM" | "FORMAL">("POLITE");
  const [language, setLanguage] = useState<"en" | "hi" | "gu">("en");
  const [channel, setChannel] = useState<"email" | "whatsapp">("email");
  const [previewData, setPreviewData] = useState<{ subject: string; text: string } | null>(
    null
  );
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const items = remindersQuery.data?.items ?? [];
  const showUnreviewed =
    (language === "hi" || language === "gu") &&
    templateReviewQuery.data?.[language] === false;

  const handlePreview = async () => {
    setErrMsg(null);
    try {
      const res = await previewMut.mutateAsync({ tone, language, channel });
      setPreviewData({ subject: res.subject, text: res.text });
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleCreate = async () => {
    setErrMsg(null);
    try {
      await createMut.mutateAsync({ tone, language, channel });
      setDialogOpen(false);
      setPreviewData(null);
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-base font-semibold text-slate-900">{t("reminders.title")}</h2>
        {canCreate && (
          <button
            type="button"
            onClick={() => {
              setPreviewData(null);
              setErrMsg(null);
              setDialogOpen(true);
            }}
            className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
          >
            {t("reminders.newReminder")}
          </button>
        )}
      </div>

      {remindersQuery.isLoading ? (
        <div className="py-6 text-center text-sm text-slate-600" role="status">
          {t("app.loading")}
        </div>
      ) : remindersQuery.isError ? (
        <ErrorNotice message={remindersQuery.error.message} />
      ) : items.length === 0 ? (
        <EmptyState message={t("reminders.noReminders")} />
      ) : (
        <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
          {items.map((r) => (
            <li key={r.id} className="p-4 flex flex-wrap items-center justify-between gap-3 text-sm">
              <div className="space-y-0.5">
                <Link
                  to={`/reminders/${r.id}`}
                  className="font-semibold text-blue-700 hover:underline"
                >
                  {r.step} · {r.tone} · {r.channel} ({r.language})
                </Link>
                <p className="text-xs text-slate-500">
                  <DateText value={r.as_of} /> · <MoneyText value={r.amount_due} />
                </p>
              </div>
              <StatusChip label={r.status} tone={reminderStatusTone(r.status)} />
            </li>
          ))}
        </ul>
      )}

      <Dialog
        open={dialogOpen}
        title={t("reminders.newReminder")}
        onClose={() => setDialogOpen(false)}
      >
        <div className="space-y-3 text-sm">
          <ErrorNotice message={errMsg} />

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <div>
              <label htmlFor="man-rem-tone" className="block text-xs font-medium mb-1">
                {t("reminders.tone")}
              </label>
              <select
                id="man-rem-tone"
                value={tone}
                onChange={(e) =>
                  setTone(e.target.value as "POLITE" | "FIRM" | "FORMAL")
                }
                className="min-h-11 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm"
              >
                <option value="POLITE">POLITE</option>
                <option value="FIRM">FIRM</option>
                <option value="FORMAL">FORMAL</option>
              </select>
            </div>
            <div>
              <label htmlFor="man-rem-lang" className="block text-xs font-medium mb-1">
                {t("reminders.language")}
              </label>
              <select
                id="man-rem-lang"
                value={language}
                onChange={(e) => setLanguage(e.target.value as "en" | "hi" | "gu")}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm"
              >
                <option value="en">en</option>
                <option value="hi">hi</option>
                <option value="gu">gu</option>
              </select>
            </div>
            <div>
              <label htmlFor="man-rem-chan" className="block text-xs font-medium mb-1">
                {t("reminders.channel")}
              </label>
              <select
                id="man-rem-chan"
                value={channel}
                onChange={(e) => setChannel(e.target.value as "email" | "whatsapp")}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm"
              >
                <option value="email">email</option>
                <option value="whatsapp">whatsapp</option>
              </select>
            </div>
          </div>

          {showUnreviewed && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
              {t("reminders.unreviewedTemplateBanner")}
            </div>
          )}

          {previewData && (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-1">
              {previewData.subject && (
                <p className="text-xs font-semibold text-slate-900">{previewData.subject}</p>
              )}
              <pre className="whitespace-pre-wrap font-sans text-xs text-slate-800">
                {previewData.text}
              </pre>
            </div>
          )}

          <div className="flex flex-wrap justify-end gap-2 pt-2">
            <button
              type="button"
              disabled={previewMut.isPending}
              onClick={() => void handlePreview()}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium"
            >
              {t("reminders.preview")}
            </button>
            <button
              type="button"
              disabled={createMut.isPending}
              onClick={() => void handleCreate()}
              className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white"
            >
              {t("reminders.createDraft")}
            </button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
