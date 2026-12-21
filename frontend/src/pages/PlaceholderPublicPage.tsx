import { useTranslation } from "react-i18next";

export function PlaceholderPublicPage() {
  const { t } = useTranslation();
  return (
    <main className="min-h-screen flex items-center justify-center bg-slate-50 p-4">
      <div className="max-w-md w-full rounded-xl border border-slate-200 bg-white p-6 text-center shadow-sm space-y-2">
        <h1 className="text-lg font-bold text-slate-900">{t("app.name")}</h1>
        <p className="text-sm text-slate-600">{t("app.comingSoon")}</p>
      </div>
    </main>
  );
}
