import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router-dom";

import { ApiError } from "../api/client";
import {
  usePublicUnsubscribe,
  usePublicUnsubscribeConfirm,
} from "../api/hooks/reminders";
import { ErrorNotice } from "../components/ui";

export function PublicUnsubscribePage() {
  const { t, i18n } = useTranslation();
  const { token } = useParams();

  const [confirmed, setConfirmed] = useState(false);
  const [actionErr, setActionErr] = useState<string | null>(null);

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

  const infoQuery = usePublicUnsubscribe(token);
  const confirmMut = usePublicUnsubscribeConfirm(token ?? "");

  const mapPublicErr = (err: unknown): string => {
    if (err instanceof ApiError) {
      if (err.status === 429) return t("publicUnsubscribe.rateLimited");
      if (err.status === 404) return t("publicUnsubscribe.invalidLink");
      return err.message;
    }
    return t("app.somethingWentWrong");
  };

  const handleConfirm = async () => {
    setActionErr(null);
    try {
      await confirmMut.mutateAsync();
      setConfirmed(true);
    } catch (err) {
      setActionErr(mapPublicErr(err));
    }
  };

  return (
    <main className="min-h-screen bg-slate-50 px-4 py-8 flex items-start justify-center">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-sm space-y-5">
        <div className="flex items-center justify-between gap-2">
          <h1 className="text-lg font-bold text-slate-900">
            {t("publicUnsubscribe.title")}
          </h1>
          <select
            aria-label={t("nav.language")}
            value={i18n.language}
            onChange={(e) => void i18n.changeLanguage(e.target.value)}
            className="min-h-11 rounded-lg border border-slate-300 bg-white px-2 text-xs"
          >
            <option value="en">EN</option>
            <option value="hi">हिन्दी</option>
            <option value="gu">ગુજરાતી</option>
            <option value="mr">मराठी</option>
          </select>
        </div>

        {infoQuery.isLoading ? (
          <div className="py-6 text-center text-sm text-slate-600" role="status">
            {t("app.loading")}
          </div>
        ) : infoQuery.isError ? (
          <ErrorNotice message={mapPublicErr(infoQuery.error)} />
        ) : confirmed ? (
          <div
            role="status"
            aria-live="polite"
            className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900"
          >
            {t("publicUnsubscribe.successMessage")}
          </div>
        ) : (
          <div className="space-y-4 text-sm">
            <ErrorNotice message={actionErr} />
            <p className="font-medium text-slate-900">
              {t("publicUnsubscribe.stopRemindersFrom", {
                business: infoQuery.data?.business_name ?? "",
              })}
            </p>
            <p className="text-xs text-slate-600">{infoQuery.data?.buyer_name}</p>
            <button
              type="button"
              disabled={confirmMut.isPending}
              onClick={() => void handleConfirm()}
              className="min-h-11 w-full rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
            >
              {t("common.confirm")}
            </button>
          </div>
        )}
      </div>
    </main>
  );
}
