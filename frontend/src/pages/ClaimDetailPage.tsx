import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import { ApiError } from "../api/client";
import {
  downloadClaimPackBlob,
  useAddClaimEvent,
  useClaim,
  useCloseClaim,
  useGenerateClaimPack,
  useMarkClaimFiled,
} from "../api/hooks/claims";
import { useAuth } from "../auth/AuthContext";
import {
  DateText,
  Dialog,
  ErrorNotice,
  MoneyText,
  StatusChip,
} from "../components/ui";
import { translateEnum } from "../lib/labels";
import { claimStatusTone } from "./ClaimsPage";
import { NoAccessPage } from "./NoAccessPage";

const THREE_MINUTES_MS = 3 * 60 * 1000;

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

export function ClaimDetailPage() {
  const { t } = useTranslation();
  const { claimId } = useParams();
  const { activeBusinessId, activeRole } = useAuth();

  const isStaff = activeRole === "staff";
  const effectiveBizId = isStaff ? null : activeBusinessId;

  const [isVisible, setIsVisible] = useState<boolean>(() =>
    typeof document === "undefined" ? true : document.visibilityState === "visible"
  );
  const [pollStart, setPollStart] = useState<number | null>(null);
  const [pollTimedOut, setPollTimedOut] = useState(false);

  const [errMsg, setErrMsg] = useState<string | null>(null);
  const [filedOpen, setFiledOpen] = useState(false);
  const [filedOn, setFiledOn] = useState(todayIso);
  const [portalRef, setPortalRef] = useState("");
  const [councilName, setCouncilName] = useState("");

  const [eventOpen, setEventOpen] = useState(false);
  const [eventKind, setEventKind] = useState<"status_update" | "hearing" | "note">(
    "hearing"
  );
  const [eventDate, setEventDate] = useState(todayIso);
  const [eventNote, setEventNote] = useState("");

  const [closeOpen, setCloseOpen] = useState(false);
  const [closedOn, setClosedOn] = useState(todayIso);
  const [closedReason, setClosedReason] = useState<
    "settled" | "withdrawn" | "award_received" | "other"
  >("settled");
  const [closedNote, setClosedNote] = useState("");

  useEffect(() => {
    const onVis = () => setIsVisible(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", onVis);
    return () => document.removeEventListener("visibilitychange", onVis);
  }, []);

  const initialQuery = useClaim(effectiveBizId, claimId, false);
  const isGenerating = initialQuery.data?.status === "generating";

  useEffect(() => {
    if (isGenerating && pollStart === null) {
      setPollStart(Date.now());
      setPollTimedOut(false);
    }
    if (!isGenerating) {
      setPollStart(null);
      setPollTimedOut(false);
    }
  }, [isGenerating, pollStart]);

  useEffect(() => {
    if (pollStart === null) return;
    const elapsed = Date.now() - pollStart;
    if (elapsed >= THREE_MINUTES_MS) {
      setPollTimedOut(true);
      return;
    }
    const timer = window.setTimeout(() => setPollTimedOut(true), THREE_MINUTES_MS - elapsed);
    return () => window.clearTimeout(timer);
  }, [pollStart]);

  const refetchMs: number | false =
    isGenerating && isVisible && !pollTimedOut ? 5000 : false;

  const claimQuery = useClaim(effectiveBizId, claimId, refetchMs);
  const generateMut = useGenerateClaimPack(effectiveBizId, claimId ?? "");
  const filedMut = useMarkClaimFiled(effectiveBizId, claimId ?? "");
  const addEventMut = useAddClaimEvent(effectiveBizId, claimId ?? "");
  const closeMut = useCloseClaim(effectiveBizId, claimId ?? "");
  const claimStatus = claimQuery.data?.status;

  useEffect(() => {
    setErrMsg(null);
  }, [claimStatus]);

  if (isStaff) {
    return <NoAccessPage />;
  }

  if (claimQuery.isLoading) {
    return (
      <div className="py-10 text-center text-sm text-slate-600" role="status">
        {t("app.loading")}
      </div>
    );
  }

  if (claimQuery.isError) {
    return (
      <div className="space-y-4">
        <Link
          to="/claims"
          className="inline-flex min-h-11 items-center text-sm font-medium text-blue-700 hover:underline"
        >
          ← {t("claims.title")}
        </Link>
        <ErrorNotice message={claimQuery.error.message} />
      </div>
    );
  }

  const claim = claimQuery.data;

  if (!claim || !activeBusinessId) return null;

  const snap = claim.snapshot ?? {};
  const hasUnverifiedRates = Boolean(snap.has_unverified_rates || snap.unverified_rates);
  const isOwner = activeRole === "owner";
  const canGenerate = claim.status === "draft" || claim.status === "failed";
  const canDownload = Boolean(claim.pack_storage_key);
  const canMarkFiled = isOwner && claim.status === "ready";
  const canAddEvent = claim.status === "filed";
  const canClose = isOwner && claim.status !== "closed";

  const handleGenerate = async () => {
    setErrMsg(null);
    try {
      await generateMut.mutateAsync();
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleDownload = async () => {
    setErrMsg(null);
    try {
      const blob = await downloadClaimPackBlob(activeBusinessId, claim.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `claim-${claim.id}.zip`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleFiled = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrMsg(null);
    try {
      await filedMut.mutateAsync({
        filed_on: filedOn,
        portal_reference: portalRef.trim() || null,
        council_name: councilName.trim() || null,
      });
      setFiledOpen(false);
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleAddEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrMsg(null);
    try {
      await addEventMut.mutateAsync({
        kind: eventKind,
        occurred_on: eventDate,
        detail: eventNote.trim() ? { note: eventNote.trim() } : {},
      });
      setEventOpen(false);
      setEventNote("");
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleClose = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrMsg(null);
    try {
      await closeMut.mutateAsync({
        closed_on: closedOn,
        closed_reason: closedReason,
        note: closedNote.trim() || null,
      });
      setCloseOpen(false);
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  return (
    <div className="space-y-5">
      <Link
        to="/claims"
        className="inline-flex min-h-11 items-center text-sm font-medium text-blue-700 hover:underline"
      >
        ← {t("claims.title")}
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold text-slate-900">
              {t("claims.title")} #{claim.id.slice(0, 8)}
            </h1>
            <StatusChip
              label={translateEnum(t, "claimStatus", claim.status)}
              tone={claimStatusTone(claim.status)}
            />
          </div>
          <p className="text-xs text-slate-600">
            {t("invoices.asOfDate")}: <DateText value={claim.as_of} />
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {canGenerate && (
            <button
              type="button"
              disabled={generateMut.isPending}
              onClick={() => void handleGenerate()}
              className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
            >
              {t("claims.generatePack")}
            </button>
          )}
          {canDownload && (
            <button
              type="button"
              onClick={() => void handleDownload()}
              className="min-h-11 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800"
            >
              {t("claims.downloadPack")}
            </button>
          )}
          {canMarkFiled && (
            <button
              type="button"
              onClick={() => setFiledOpen(true)}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
            >
              {t("claims.markFiled")}
            </button>
          )}
          {canAddEvent && (
            <button
              type="button"
              onClick={() => setEventOpen(true)}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
            >
              {t("claims.addEvent")}
            </button>
          )}
          {canClose && (
            <button
              type="button"
              onClick={() => setCloseOpen(true)}
              className="min-h-11 rounded-lg border border-red-300 px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-50"
            >
              {t("claims.closeClaim")}
            </button>
          )}
        </div>
      </div>

      <div
        role="note"
        className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900"
      >
        {t("claims.disclaimer")}
      </div>

      {hasUnverifiedRates && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-900"
        >
          {t("claims.unverifiedRatesWarning")}
        </div>
      )}

      {claim.status === "generating" && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-900"
        >
          {pollTimedOut ? t("claims.takingLonger") : t("claims.buildingPack")}
        </div>
      )}

      {claim.generation_error && <ErrorNotice message={claim.generation_error} />}
      <ErrorNotice message={errMsg} />

      <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-2 text-sm">
        <h2 className="font-semibold text-slate-900">{t("claims.snapshotSummary")}</h2>
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs text-slate-700">
          <div>
            <span className="text-slate-500">{t("claims.invoiceCount")}: </span>
            <span className="font-medium">
              {(snap.totals as { invoice_count?: number } | undefined)?.invoice_count ??
                (Array.isArray(snap.invoices)
                  ? snap.invoices.length
                  : claim.claim_invoices?.length ?? 0)}
            </span>
          </div>
          <div>
            <span className="text-slate-500">{t("claims.totalBalanceDue")}: </span>
            <span className="font-medium">
              {(snap.totals as { total_balance_due?: string } | undefined)?.total_balance_due ? (
                <MoneyText
                  value={
                    (snap.totals as { total_balance_due: string }).total_balance_due
                  }
                />
              ) : (
                "—"
              )}
            </span>
          </div>
          <div>
            <span className="text-slate-500">{t("claims.interestTotal")}: </span>
            <span className="font-medium">
              {(snap.totals as { total_interest_unpaid?: string } | undefined)?.total_interest_unpaid ? (
                <MoneyText
                  value={
                    (snap.totals as { total_interest_unpaid: string }).total_interest_unpaid
                  }
                />
              ) : (
                "—"
              )}
            </span>
          </div>
          <div>
            <span className="text-slate-500">{t("claims.asOfDate")}: </span>
            <span className="font-medium">
              <DateText value={claim.as_of} />
            </span>
          </div>
          <div>
            <span className="text-slate-500">{t("claims.portalReference")}: </span>
            <span className="font-medium">{claim.portal_reference ?? "—"}</span>
          </div>
          <div>
            <span className="text-slate-500">{t("claims.councilName")}: </span>
            <span className="font-medium">{claim.council_name ?? "—"}</span>
          </div>
          <div>
            <span className="text-slate-500">{t("claims.filedOn")}: </span>
            <span className="font-medium">
              {claim.filed_on ? <DateText value={claim.filed_on} /> : "—"}
            </span>
          </div>
        </div>
        {claim.manifest_sha256 && (
          <p className="text-xs text-slate-600 break-all">
            {t("invoices.manifestHash")}: <code>{claim.manifest_sha256}</code>
          </p>
        )}
      </section>

      {claim.events && claim.events.length > 0 && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-2">
          <h2 className="text-sm font-semibold text-slate-900">
            {t("claims.eventsTimeline")}
          </h2>
          <ul className="divide-y divide-slate-100 text-xs">
            {claim.events.map((ev) => (
              <li key={ev.id} className="py-2 flex items-center justify-between gap-2">
                <span className="font-medium text-slate-800">
                  {translateEnum(t, "claimEventKind", ev.kind)}
                </span>
                <span className="text-slate-500">
                  <DateText value={ev.occurred_on} />
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <Dialog
        open={filedOpen}
        title={t("claims.markFiled")}
        onClose={() => setFiledOpen(false)}
      >
        <form onSubmit={handleFiled} className="space-y-3 text-sm">
          <div>
            <label htmlFor="filed-on" className="block text-sm font-medium mb-1">
              {t("claims.filedOn")}
            </label>
            <input
              id="filed-on"
              type="date"
              required
              value={filedOn}
              onChange={(e) => setFiledOn(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="filed-ref" className="block text-sm font-medium mb-1">
              {t("claims.portalReference")}
            </label>
            <input
              id="filed-ref"
              type="text"
              value={portalRef}
              onChange={(e) => setPortalRef(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="filed-council" className="block text-sm font-medium mb-1">
              {t("claims.councilName")}
            </label>
            <input
              id="filed-council"
              type="text"
              value={councilName}
              onChange={(e) => setCouncilName(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={filedMut.isPending}
            className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white"
          >
            {t("common.save")}
          </button>
        </form>
      </Dialog>

      <Dialog
        open={eventOpen}
        title={t("claims.addEvent")}
        onClose={() => setEventOpen(false)}
      >
        <form onSubmit={handleAddEvent} className="space-y-3 text-sm">
          <div>
            <label htmlFor="ev-kind" className="block text-sm font-medium mb-1">
              {t("claims.eventKind")}
            </label>
            <select
              id="ev-kind"
              value={eventKind}
              onChange={(e) =>
                setEventKind(e.target.value as "status_update" | "hearing" | "note")
              }
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="hearing">hearing</option>
              <option value="status_update">status_update</option>
              <option value="note">note</option>
            </select>
          </div>
          <div>
            <label htmlFor="ev-date" className="block text-sm font-medium mb-1">
              {t("invoices.asOfDate")}
            </label>
            <input
              id="ev-date"
              type="date"
              required
              value={eventDate}
              onChange={(e) => setEventDate(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="ev-note" className="block text-sm font-medium mb-1">
              {t("buyers.notes")}
            </label>
            <input
              id="ev-note"
              type="text"
              value={eventNote}
              onChange={(e) => setEventNote(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={addEventMut.isPending}
            className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white"
          >
            {t("common.save")}
          </button>
        </form>
      </Dialog>

      <Dialog
        open={closeOpen}
        title={t("claims.closeClaim")}
        onClose={() => setCloseOpen(false)}
      >
        <form onSubmit={handleClose} className="space-y-3 text-sm">
          <p className="text-slate-700">{t("claims.closeConfirmDesc")}</p>
          <div>
            <label htmlFor="close-on" className="block text-sm font-medium mb-1">
              {t("claims.closedOn")}
            </label>
            <input
              id="close-on"
              type="date"
              required
              value={closedOn}
              onChange={(e) => setClosedOn(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="close-reason" className="block text-sm font-medium mb-1">
              {t("claims.closedReason")}
            </label>
            <select
              id="close-reason"
              value={closedReason}
              onChange={(e) =>
                setClosedReason(
                  e.target.value as "settled" | "withdrawn" | "award_received" | "other"
                )
              }
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="settled">settled</option>
              <option value="withdrawn">withdrawn</option>
              <option value="award_received">award_received</option>
              <option value="other">other</option>
            </select>
          </div>
          <div>
            <label htmlFor="close-note" className="block text-sm font-medium mb-1">
              {t("buyers.notes")}
            </label>
            <input
              id="close-note"
              type="text"
              value={closedNote}
              onChange={(e) => setClosedNote(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={closeMut.isPending}
            className="min-h-11 rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white"
          >
            {t("claims.closeClaim")}
          </button>
        </form>
      </Dialog>
    </div>
  );
}
