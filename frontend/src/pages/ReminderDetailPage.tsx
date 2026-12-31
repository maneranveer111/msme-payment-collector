import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import { ApiError } from "../api/client";
import { useInvoiceDocuments } from "../api/hooks/documents";
import {
  useApproveReminder,
  useCancelReminder,
  useEditReminder,
  useMarkWhatsappSent,
  useRegenerateReminder,
  useReminder,
  useTemplateReview,
} from "../api/hooks/reminders";
import { useAuth } from "../auth/AuthContext";
import { translateEnum } from "../lib/labels";
import {
  DateText,
  ErrorNotice,
  MoneyText,
  StatusChip,
} from "../components/ui";
import { maskRecipient, reminderStatusTone } from "./RemindersPage";

const FIVE_MINUTES_MS = 5 * 60 * 1000;

export function ReminderDetailPage() {
  const { t } = useTranslation();
  const { reminderId } = useParams();
  const { activeBusinessId, activeRole } = useAuth();

  const [isVisible, setIsVisible] = useState<boolean>(() =>
    typeof document === "undefined" ? true : document.visibilityState === "visible"
  );
  const [pollStart, setPollStart] = useState<number | null>(null);
  const [pollTimedOut, setPollTimedOut] = useState(false);

  const [editing, setEditing] = useState(false);
  const [subjectDraft, setSubjectDraft] = useState("");
  const [bodyDraft, setBodyDraft] = useState("");
  const [proofDocId, setProofDocId] = useState<string>("");
  const [actionErr, setActionErr] = useState<string | null>(null);
  const [balanceChanged409, setBalanceChanged409] = useState(false);

  useEffect(() => {
    const onVis = () => setIsVisible(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", onVis);
    return () => document.removeEventListener("visibilitychange", onVis);
  }, []);

  const initialQuery = useReminder(activeBusinessId, reminderId, false);
  const currentStatus = initialQuery.data?.status;
  const isEmailPollingStatus =
    initialQuery.data?.channel === "email" &&
    (currentStatus === "approved" || currentStatus === "sending");

  useEffect(() => {
    if (isEmailPollingStatus && pollStart === null) {
      setPollStart(Date.now());
      setPollTimedOut(false);
    }
    if (!isEmailPollingStatus) {
      setPollStart(null);
      setPollTimedOut(false);
    }
  }, [isEmailPollingStatus, pollStart]);

  useEffect(() => {
    if (pollStart === null) return;
    const elapsed = Date.now() - pollStart;
    if (elapsed >= FIVE_MINUTES_MS) {
      setPollTimedOut(true);
      return;
    }
    const timer = window.setTimeout(() => setPollTimedOut(true), FIVE_MINUTES_MS - elapsed);
    return () => window.clearTimeout(timer);
  }, [pollStart]);

  const refetchMs: number | false =
    isEmailPollingStatus && isVisible && !pollTimedOut ? 15_000 : false;

  const reminderQuery = useReminder(activeBusinessId, reminderId, refetchMs);
  const templateReviewQuery = useTemplateReview();
  const docsQuery = useInvoiceDocuments(
    activeBusinessId,
    reminderQuery.data?.invoice_id,
    false,
    reminderQuery.data?.channel === "whatsapp"
  );

  const editMut = useEditReminder(activeBusinessId, reminderId ?? "");
  const approveMut = useApproveReminder(activeBusinessId, reminderId ?? "");
  const regenMut = useRegenerateReminder(activeBusinessId, reminderId ?? "");
  const cancelMut = useCancelReminder(activeBusinessId, reminderId ?? "");
  const markSentMut = useMarkWhatsappSent(activeBusinessId, reminderId ?? "");

  if (reminderQuery.isLoading) {
    return (
      <div className="py-10 text-center text-sm text-slate-600" role="status">
        {t("app.loading")}
      </div>
    );
  }

  if (reminderQuery.isError) {
    return (
      <div className="space-y-4">
        <Link
          to="/reminders"
          className="inline-flex min-h-11 items-center text-sm font-medium text-blue-700 hover:underline"
        >
          ← {t("reminders.title")}
        </Link>
        <ErrorNotice message={reminderQuery.error.message} />
      </div>
    );
  }

  const r = reminderQuery.data;
  if (!r || !activeBusinessId) return null;

  const canApproveOrCancel = activeRole === "owner" || activeRole === "accountant";
  const isDraft = r.status === "draft";
  const showUnreviewed =
    (r.language === "hi" || r.language === "gu") &&
    templateReviewQuery.data?.[r.language] === false;

  const startEdit = () => {
    setSubjectDraft(r.subject);
    setBodyDraft(r.body_text);
    setEditing(true);
    setActionErr(null);
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionErr(null);
    try {
      await editMut.mutateAsync({ subject: subjectDraft, body_text: bodyDraft });
      setEditing(false);
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleApprove = async () => {
    setActionErr(null);
    setBalanceChanged409(false);
    try {
      await approveMut.mutateAsync();
    } catch (err) {
      if (err instanceof ApiError) {
        setActionErr(err.message);
        if (err.status === 409) {
          setBalanceChanged409(true);
        }
      } else {
        setActionErr(t("app.somethingWentWrong"));
      }
    }
  };

  const handleRegenerate = async () => {
    setActionErr(null);
    setBalanceChanged409(false);
    try {
      await regenMut.mutateAsync();
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleCancel = async () => {
    setActionErr(null);
    try {
      await cancelMut.mutateAsync();
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleMarkSent = async () => {
    setActionErr(null);
    try {
      await markSentMut.mutateAsync(proofDocId || null);
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  return (
    <div className="space-y-5">
      <Link
        to="/reminders"
        className="inline-flex min-h-11 items-center text-sm font-medium text-blue-700 hover:underline"
      >
        ← {t("reminders.title")}
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold text-slate-900">
              {translateEnum(t, "reminderStep", r.step)}
            </h1>
            <StatusChip
              label={translateEnum(t, "reminderStatus", r.status)}
              tone={reminderStatusTone(r.status)}
            />
          </div>
          <p className="text-xs text-slate-600">
            <Link to={`/invoices/${r.invoice_id}`} className="text-blue-700 hover:underline">
              {t("invoices.invoiceNumber")}
            </Link>{" "}
            · <DateText value={r.as_of} />
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {isDraft && !editing && (
            <button
              type="button"
              onClick={startEdit}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
            >
              {t("reminders.editDraft")}
            </button>
          )}
          {isDraft && canApproveOrCancel && (
            <>
              <button
                type="button"
                disabled={approveMut.isPending}
                onClick={() => void handleApprove()}
                className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
              >
                {t("reminders.approve")}
              </button>
              <button
                type="button"
                disabled={regenMut.isPending}
                onClick={() => void handleRegenerate()}
                className="min-h-11 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
              >
                {t("reminders.regenerate")}
              </button>
            </>
          )}
          {canApproveOrCancel && r.status !== "sent" && r.status !== "cancelled" && (
            <button
              type="button"
              disabled={cancelMut.isPending}
              onClick={() => void handleCancel()}
              className="min-h-11 rounded-lg border border-red-300 px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-50"
            >
              {t("reminders.cancelReminder")}
            </button>
          )}
        </div>
      </div>

      {showUnreviewed && (
        <div
          role="note"
          className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900"
        >
          {t("reminders.unreviewedTemplateBanner")}
        </div>
      )}

      <ErrorNotice message={actionErr} />

      {balanceChanged409 && canApproveOrCancel && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <span>{actionErr}</span>
          <button
            type="button"
            disabled={regenMut.isPending}
            onClick={() => void handleRegenerate()}
            className="min-h-11 rounded-lg bg-amber-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-800"
          >
            {t("reminders.regenerate")}
          </button>
        </div>
      )}

      {r.channel === "email" && (r.status === "approved" || r.status === "sending") && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-900"
        >
          {t("reminders.queuedForSending")}
        </div>
      )}

      {r.channel === "whatsapp" && r.status === "approved" && (
        <section className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 space-y-3 text-sm">
          <p className="text-xs text-emerald-900">{t("reminders.whatsappManualNote")}</p>
          <div className="flex flex-wrap items-end gap-3">
            {r.wa_link && (
              <a
                href={r.wa_link}
                target="_blank"
                rel="noopener noreferrer"
                className="min-h-11 inline-flex items-center rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800"
              >
                {t("reminders.openWhatsapp")}
              </a>
            )}
            {canApproveOrCancel && (
              <>
                <div>
                  <label htmlFor="wa-proof-doc" className="block text-xs font-medium text-emerald-900 mb-1">
                    {t("reminders.proofDocument")}
                  </label>
                  <select
                    id="wa-proof-doc"
                    value={proofDocId}
                    onChange={(e) => setProofDocId(e.target.value)}
                    className="min-h-11 rounded-lg border border-emerald-300 bg-white px-3 py-2 text-sm"
                  >
                    <option value="">—</option>
                    {(docsQuery.data ?? []).map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.original_filename ?? d.kind}
                      </option>
                    ))}
                  </select>
                </div>
                <button
                  type="button"
                  disabled={markSentMut.isPending}
                  onClick={() => void handleMarkSent()}
                  className="min-h-11 rounded-lg border border-emerald-700 bg-white px-4 py-2 text-sm font-semibold text-emerald-800 hover:bg-emerald-100"
                >
                  {t("reminders.iSentIt")}
                </button>
              </>
            )}
          </div>
        </section>
      )}

      <section className="rounded-xl border border-slate-200 bg-white p-5 grid grid-cols-2 sm:grid-cols-4 gap-4 text-sm">
        <div>
          <p className="text-xs text-slate-500">{t("reminders.tone")}</p>
          <p className="font-medium">{r.tone}</p>
        </div>
        <div>
          <p className="text-xs text-slate-500">{t("reminders.language")}</p>
          <p className="font-medium">{r.language}</p>
        </div>
        <div>
          <p className="text-xs text-slate-500">{t("reminders.channel")}</p>
          <p className="font-medium">{r.channel}</p>
        </div>
        <div>
          <p className="text-xs text-slate-500">{t("reminders.recipient")}</p>
          <p className="font-medium">{maskRecipient(r.recipient)}</p>
        </div>
        <div>
          <p className="text-xs text-slate-500">{t("invoices.balanceDue")}</p>
          <p className="font-semibold">
            <MoneyText value={r.amount_due} />
          </p>
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
        {editing && isDraft ? (
          <form onSubmit={handleSaveEdit} className="space-y-3">
            <div>
              <label htmlFor="rem-edit-subject" className="block text-sm font-medium mb-1">
                Subject
              </label>
              <input
                id="rem-edit-subject"
                type="text"
                value={subjectDraft}
                onChange={(e) => setSubjectDraft(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label htmlFor="rem-edit-body" className="block text-sm font-medium mb-1">
                Message
              </label>
              <textarea
                id="rem-edit-body"
                rows={8}
                value={bodyDraft}
                onChange={(e) => setBodyDraft(e.target.value)}
                className="w-full rounded-lg border border-slate-300 p-3 text-sm"
              />
            </div>
            <div className="flex gap-2">
              <button
                type="submit"
                disabled={editMut.isPending}
                className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white"
              >
                {t("common.save")}
              </button>
              <button
                type="button"
                onClick={() => setEditing(false)}
                className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm"
              >
                {t("common.cancel")}
              </button>
            </div>
          </form>
        ) : (
          <div className="space-y-2">
            {r.subject && (
              <p className="text-sm font-semibold text-slate-900">{r.subject}</p>
            )}
            <pre className="whitespace-pre-wrap font-sans text-sm text-slate-800">
              {r.body_text}
            </pre>
          </div>
        )}
      </section>

      {r.events && r.events.length > 0 && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-2">
          <h2 className="text-sm font-semibold text-slate-900">
            {t("reminders.eventsTitle")}
          </h2>
          <ul className="divide-y divide-slate-100 text-xs">
            {r.events.map((ev) => (
              <li key={ev.id} className="py-2 flex items-center justify-between gap-2">
                <span className="font-medium text-slate-800">
                  {translateEnum(t, "reminderEventKind", ev.kind)}
                </span>
                <span className="text-slate-500">
                  <DateText value={ev.created_at} />
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
