import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

export function NotFoundPage() {
  const { t } = useTranslation();
  return (
    <main className="min-h-screen flex items-center justify-center bg-slate-50 p-4">
      <div className="max-w-md w-full rounded-xl border border-slate-200 bg-white p-6 text-center shadow-sm space-y-4">
        <h1 className="text-xl font-bold text-slate-900">{t("app.notFoundTitle")}</h1>
        <p className="text-sm text-slate-600">{t("app.notFoundDesc")}</p>
        <Link
          to="/dashboard"
          className="inline-flex min-h-11 items-center justify-center rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
        >
          {t("app.goDashboard")}
        </Link>
      </div>
    </main>
  );
}
