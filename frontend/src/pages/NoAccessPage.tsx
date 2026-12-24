import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

export function NoAccessPage() {
  const { t } = useTranslation();
  return (
    <div className="max-w-md mx-auto my-12 rounded-xl border border-slate-200 bg-white p-6 text-center space-y-4">
      <h1 className="text-xl font-bold text-slate-900">{t("app.noAccessTitle")}</h1>
      <p className="text-sm text-slate-600">{t("app.noAccessDesc")}</p>
      <Link
        to="/dashboard"
        className="inline-flex min-h-11 items-center justify-center rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
      >
        {t("app.goDashboard")}
      </Link>
    </div>
  );
}
