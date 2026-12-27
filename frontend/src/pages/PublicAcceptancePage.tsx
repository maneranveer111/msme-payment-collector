import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router-dom";

import { ApiError } from "../api/client";
import {
  usePublicAcceptance,
  usePublicAcceptanceConfirm,
  usePublicAcceptanceObject,
} from "../api/hooks/acceptance";
import { DateText, ErrorNotice, MoneyText } from "../components/ui";
import { formatDate } from "../lib/format";
import {
  setAppLanguage,
  UI_TRANSLATION_REVIEWED,
  type SupportedLanguage,
} from "../i18n";

export function PublicAcceptancePage() {
  const { t, i18n } = useTranslation();
  const { token } = useParams();

  const viewQuery = usePublicAcceptance(token);
  const confirmMut = usePublicAcceptanceConfirm(token ?? "");
  const objectMut = usePublicAcceptanceObject(token ?? "");

  const [buyerName, setBuyerName] = useState("");
  const [note, setNote] = useState("");
  const [reason, setReason] = useState("");
  const [showObjection, setShowObjection] = useState(false);
  const [formErr, setFormErr] = useState<string | null>(null);
  const [doneKind, setDoneKind] = useState<"confirmed" | "objected" | null>(null);
  const [doneDate, setDoneDate] = useState<string | null>(null);

  useEffect(() => {
    const robots = document.createElement("meta");
    robots.name = "robots";
    robots.content = "noindex,nofollow";
    document.head.appendChild(robots);

    const referrer = document.createElement("meta");
    referrer.name = "referrer";
    referrer.content = "no-referrer";
    document.head.appendChild(referrer);

    return () => {
      robots.remove();
      referrer.remove();
    };
  }, []);

  const currentLang = (
    i18n.language === "hi" || i18n.language === "gu" || i18n.language === "mr"
      ? i18n.language
      : "en"
  ) as SupportedLanguage;
  const showUnreviewed = !UI_TRANSLATION_REVIEWED[currentLang];

  const mapPublicError = (err: unknown): string => {
    if (err instanceof ApiError) {
      if (err.status === 404) return t("publicAccept.invalidLink");
      if (err.status === 429) return t("publicAccept.rateLimited");
      return err.message;
    }
    return t("app.somethingWentWrong");
  };

  const handleConfirm = async () => {
    setFormErr(null);
    const nameTrim = buyerName.trim();
    if (nameTrim.length < 2 || nameTrim.length > 120) {
      setFormErr(t("publicAccept.nameValidation"));
      return;
    }
    try {
      const res = await confirmMut.mutateAsync({
        buyer_name: nameTrim,
        note: note.trim() || null,
      });
      setDoneKind("confirmed");
      setDoneDate(res.occurred_on);
    } catch (err) {
      setFormErr(mapPublicError(err));
    }
  };

  const handleObject = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormErr(null);
    const nameTrim = buyerName.trim();
    if (nameTrim.length < 2 || nameTrim.length > 120) {
      setFormErr(t("publicAccept.nameValidation"));
      return;
    }
    const reasonTrim = reason.trim();
    if (reasonTrim.length < 5 || reasonTrim.length > 2000) {
      setFormErr(t("publicAccept.reasonValidation"));
      return;
    }
    try {
      const res = await objectMut.mutateAsync({
        buyer_name: nameTrim,
        reason: reasonTrim,
      });
      setDoneKind("objected");
      setDoneDate(res.occurred_on);
    } catch (err) {
      setFormErr(mapPublicError(err));
    }
  };

  return (
    <main className="min-h-screen bg-slate-50 p-4 flex flex-col items-center justify-center">
      <div className="w-full max-w-lg rounded-xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm space-y-5">
        <div className="flex items-center justify-between gap-2">
          <h1 className="text-xl font-bold text-slate-900">{t("publicAccept.title")}</h1>
          <div>
            <label htmlFor="pub-lang" className="sr-only">
              {t("nav.language")}
            </label>
            <select
              id="pub-lang"
              value={currentLang}
              onChange={(e) => setAppLanguage(e.target.value as SupportedLanguage)}
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
            >
              <option value="en">EN</option>
              <option value="hi">हिन्दी</option>
              <option value="gu">ગુજરાતી</option>
              <option value="mr">मराठी</option>
            </select>
          </div>
        </div>

        {showUnreviewed && (
          <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900 text-center">
            {t("app.translationUnreviewed")}
          </div>
        )}

        {viewQuery.isLoading ? (
          <p className="py-8 text-center text-base text-slate-600" role="status">
            {t("app.loading")}
          </p>
        ) : viewQuery.isError ? (
          <ErrorNotice message={mapPublicError(viewQuery.error)} />
        ) : viewQuery.data ? (
          <>
            <dl className="rounded-xl border border-slate-200 bg-slate-50 p-4 grid grid-cols-1 sm:grid-cols-2 gap-3 text-base">
              <div>
                <dt className="text-xs text-slate-500">{t("publicAccept.supplier")}</dt>
                <dd className="font-semibold text-slate-900">{viewQuery.data.business_name}</dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">{t("publicAccept.buyerName")}</dt>
                <dd className="font-semibold text-slate-900">{viewQuery.data.buyer_name}</dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">{t("publicAccept.invoiceNumber")}</dt>
                <dd className="font-semibold text-slate-900">{viewQuery.data.invoice_number}</dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">{t("publicAccept.invoiceDate")}</dt>
                <dd className="font-medium text-slate-900">
                  <DateText value={viewQuery.data.invoice_date} />
                </dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="text-xs text-slate-500">{t("publicAccept.totalAmount")}</dt>
                <dd className="text-xl font-bold text-slate-900">
                  <MoneyText value={viewQuery.data.total_amount} />
                </dd>
              </div>
            </dl>

            <ErrorNotice message={formErr} />

            {doneKind && doneDate ? (
              <div
                role="status"
                className="rounded-xl border border-emerald-300 bg-emerald-50 p-4 space-y-1 text-emerald-950"
              >
                <p className="text-base font-semibold">
                  {doneKind === "confirmed"
                    ? t("publicAccept.confirmedTitle")
                    : t("publicAccept.objectedTitle")}
                </p>
                <p className="text-sm">
                  {doneKind === "confirmed"
                    ? t("publicAccept.confirmedDesc", { date: formatDate(doneDate) })
                    : t("publicAccept.objectedDesc", { date: formatDate(doneDate) })}
                </p>
              </div>
            ) : (
              <div className="space-y-4">
                <div className="space-y-1">
                  <label htmlFor="pub-buyer-name" className="block text-sm font-medium text-slate-700">
                    {t("publicAccept.yourName")}
                  </label>
                  <input
                    id="pub-buyer-name"
                    type="text"
                    value={buyerName}
                    onChange={(e) => setBuyerName(e.target.value)}
                    className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-base"
                  />
                </div>

                {!showObjection ? (
                  <div className="space-y-3">
                    <div className="space-y-1">
                      <label htmlFor="pub-note" className="block text-sm font-medium text-slate-700">
                        {t("publicAccept.noteOptional")}
                      </label>
                      <input
                        id="pub-note"
                        type="text"
                        value={note}
                        onChange={(e) => setNote(e.target.value)}
                        className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-base"
                      />
                    </div>
                    <div className="flex flex-col sm:flex-row gap-2">
                      <button
                        type="button"
                        disabled={confirmMut.isPending}
                        onClick={() => void handleConfirm()}
                        className="min-h-11 flex-1 rounded-lg bg-emerald-700 px-4 py-2.5 text-base font-semibold text-white hover:bg-emerald-800"
                      >
                        {t("publicAccept.confirmReceipt")}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setFormErr(null);
                          setShowObjection(true);
                        }}
                        className="min-h-11 rounded-lg border border-red-300 px-4 py-2.5 text-base font-medium text-red-700 hover:bg-red-50"
                      >
                        {t("publicAccept.raiseObjection")}
                      </button>
                    </div>
                  </div>
                ) : (
                  <form onSubmit={handleObject} className="space-y-3">
                    <div className="space-y-1">
                      <label htmlFor="pub-reason" className="block text-sm font-medium text-slate-700">
                        {t("publicAccept.objectionReason")}
                      </label>
                      <textarea
                        id="pub-reason"
                        rows={3}
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-base"
                      />
                    </div>
                    <div className="flex flex-col sm:flex-row gap-2">
                      <button
                        type="submit"
                        disabled={objectMut.isPending}
                        className="min-h-11 flex-1 rounded-lg bg-red-600 px-4 py-2.5 text-base font-semibold text-white hover:bg-red-700"
                      >
                        {t("publicAccept.submitObjection")}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setFormErr(null);
                          setShowObjection(false);
                        }}
                        className="min-h-11 rounded-lg border border-slate-300 px-4 py-2.5 text-base font-medium text-slate-700"
                      >
                        {t("common.cancel")}
                      </button>
                    </div>
                  </form>
                )}
              </div>
            )}
          </>
        ) : null}
      </div>
    </main>
  );
}
