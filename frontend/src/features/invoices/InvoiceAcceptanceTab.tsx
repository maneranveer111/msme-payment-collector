import { useState } from "react";
import { useTranslation } from "react-i18next";

import { translateEnum } from "../../lib/labels";

import { ApiError } from "../../api/client";
import {
  useAcceptanceEvents,
  useCreateAcceptanceEvent,
  useCreateAcceptanceLink,
  useRevokeAcceptanceLinks,
} from "../../api/hooks/acceptance";
import type { AcceptanceLinkResponse } from "../../api/types";
import {
  ConfirmDialog,
  CopyButton,
  DateText,
  Dialog,
  EmptyState,
  ErrorNotice,
  StatusChip,
} from "../../components/ui";

export function InvoiceAcceptanceTab({
  businessId,
  invoiceId,
  invoiceNumber,
  isConfirmed,
}: {
  businessId: string;
  invoiceId: string;
  invoiceNumber: string;
  isConfirmed: boolean;
}) {
  const { t } = useTranslation();
  const eventsQuery = useAcceptanceEvents(businessId, invoiceId, true);
  const createEvent = useCreateAcceptanceEvent(businessId, invoiceId);
  const createLink = useCreateAcceptanceLink(businessId, invoiceId);
  const revokeLinks = useRevokeAcceptanceLinks(businessId, invoiceId);

  const [kind, setKind] = useState<
    "delivery_recorded" | "buyer_confirmed" | "objection_raised" | "objection_removed"
  >("delivery_recorded");
  const [occurredOn, setOccurredOn] = useState("");
  const [buyerName, setBuyerName] = useState("");
  const [note, setNote] = useState("");
  const [formErr, setFormErr] = useState<string | null>(null);

  // One-time ephemeral link state (never cached in React Query or localStorage)
  const [onceLink, setOnceLink] = useState<AcceptanceLinkResponse | null>(null);
  const [revokeOpen, setRevokeOpen] = useState(false);

  const handleRecordEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormErr(null);
    if (!occurredOn) {
      setFormErr(t("common.date"));
      return;
    }
    try {
      await createEvent.mutateAsync({
        kind,
        occurred_on: occurredOn,
        buyer_name: buyerName.trim() || null,
        note: note.trim() || null,
      });
      setOccurredOn("");
      setBuyerName("");
      setNote("");
    } catch (err) {
      setFormErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleCreateLink = async () => {
    setFormErr(null);
    try {
      const res = await createLink.mutateAsync();
      setOnceLink(res);
    } catch (err) {
      setFormErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const fullUrl = onceLink ? `${window.location.origin}${onceLink.path}` : "";
  const waHref = fullUrl
    ? `https://wa.me/?text=${encodeURIComponent(
        t("invoices.whatsAppMessage", { number: invoiceNumber, url: fullUrl })
      )}`
    : "#";

  return (
    <div className="space-y-5">
      <ErrorNotice message={formErr} />

      {isConfirmed && (
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={createLink.isPending}
            onClick={() => void handleCreateLink()}
            className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
          >
            {t("invoices.createBuyerLink")}
          </button>
          <button
            type="button"
            onClick={() => setRevokeOpen(true)}
            className="min-h-11 rounded-lg border border-red-300 px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-50"
          >
            {t("invoices.revokeLinks")}
          </button>
        </div>
      )}

      {isConfirmed && (
        <form
          onSubmit={handleRecordEvent}
          className="rounded-xl border border-slate-200 bg-white p-4 space-y-3"
        >
          <h3 className="text-sm font-semibold text-slate-900">
            {t("invoices.recordEvent")}
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="space-y-1">
              <label htmlFor="acc-kind" className="block text-xs font-medium text-slate-700">
                {t("invoices.eventKind")}
              </label>
              <select
                id="acc-kind"
                value={kind}
                onChange={(e) => setKind(e.target.value as typeof kind)}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="delivery_recorded">delivery_recorded</option>
                <option value="buyer_confirmed">buyer_confirmed</option>
                <option value="objection_raised">objection_raised</option>
                <option value="objection_removed">objection_removed</option>
              </select>
            </div>
            <div className="space-y-1">
              <label htmlFor="acc-date" className="block text-xs font-medium text-slate-700">
                {t("common.date")}
              </label>
              <input
                id="acc-date"
                type="date"
                value={occurredOn}
                onChange={(e) => setOccurredOn(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="acc-buyer-name" className="block text-xs font-medium text-slate-700">
                {t("invoices.buyerName")}
              </label>
              <input
                id="acc-buyer-name"
                type="text"
                value={buyerName}
                onChange={(e) => setBuyerName(e.target.value)}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>
          <div className="space-y-1">
            <label htmlFor="acc-note" className="block text-xs font-medium text-slate-700">
              {t("common.note")}
            </label>
            <input
              id="acc-note"
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={createEvent.isPending}
            className="min-h-11 rounded-lg bg-slate-800 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-900"
          >
            {t("invoices.recordEvent")}
          </button>
        </form>
      )}

      <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
        <h3 className="text-base font-semibold text-slate-900">
          {t("invoices.acceptanceEvents")}
        </h3>
        {eventsQuery.isLoading ? (
          <p className="text-sm text-slate-600">{t("app.loading")}</p>
        ) : eventsQuery.isError ? (
          <ErrorNotice message={eventsQuery.error.message} />
        ) : (eventsQuery.data ?? []).length === 0 ? (
          <EmptyState message={t("invoices.noEvents")} />
        ) : (
          <ul className="divide-y divide-slate-100">
            {(eventsQuery.data ?? []).map((ev) => (
              <li key={ev.id} className="py-2.5 flex flex-wrap items-center justify-between gap-2 text-sm">
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    <StatusChip
                      label={translateEnum(t, "acceptanceEventKind", ev.kind)}
                      tone="blue"
                    />
                    <span className="text-xs text-slate-500">
                      {translateEnum(t, "acceptanceSource", ev.source)}
                    </span>
                  </div>
                  {ev.buyer_name && (
                    <p className="text-xs text-slate-700">{ev.buyer_name}</p>
                  )}
                  {ev.note && <p className="text-xs text-slate-600">{ev.note}</p>}
                </div>
                <DateText value={ev.occurred_on} className="text-xs text-slate-500" />
              </li>
            ))}
          </ul>
        )}
      </section>

      <Dialog
        open={Boolean(onceLink)}
        title={t("invoices.buyerLinkOnceTitle")}
        onClose={() => setOnceLink(null)}
      >
        {onceLink && (
          <div className="space-y-4">
            <p className="text-xs text-amber-900 bg-amber-50 border border-amber-200 rounded-lg p-2.5">
              {t("invoices.buyerLinkOnceDesc")}
            </p>
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs break-all font-mono">
              {fullUrl}
            </div>
            <p className="text-xs text-slate-600">
              {t("invoices.expiresAt")}: <DateText value={onceLink.expires_at} withTime />
            </p>
            <div className="flex flex-wrap gap-2">
              <CopyButton text={fullUrl} />
              <a
                href={waHref}
                target="_blank"
                rel="noopener noreferrer"
                className="min-h-11 inline-flex items-center rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800"
              >
                {t("invoices.shareWhatsApp")}
              </a>
            </div>
          </div>
        )}
      </Dialog>

      <ConfirmDialog
        open={revokeOpen}
        title={t("invoices.revokeConfirmTitle")}
        description={t("invoices.revokeConfirmDesc")}
        danger
        isPending={revokeLinks.isPending}
        onCancel={() => setRevokeOpen(false)}
        onConfirm={() => {
          void revokeLinks.mutateAsync().then(() => setRevokeOpen(false));
        }}
      />
    </div>
  );
}
