import { useState } from "react";
import {
  Bell,
  Building2,
  FileText,
  IndianRupee,
  LayoutDashboard,
  LogOut,
  Mail,
  Scale,
  Settings,
  Users,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link, NavLink, Outlet } from "react-router-dom";

import {
  useMarkAllNotificationsRead,
  useMarkNotificationRead,
  useNotifications,
} from "../api/hooks";
import { useAuth } from "../auth/AuthContext";
import {
  setAppLanguage,
  UI_TRANSLATION_REVIEWED,
  type SupportedLanguage,
} from "../i18n";
import { formatDateTime } from "../lib/format";

export function AppShell() {
  const { t, i18n } = useTranslation();
  const {
    user,
    memberships,
    activeBusinessId,
    setActiveBusinessId,
    logout,
  } = useAuth();
  const [bellOpen, setBellOpen] = useState(false);

  const notifQuery = useNotifications(Boolean(user));
  const markRead = useMarkNotificationRead();
  const markAllRead = useMarkAllNotificationsRead();

  const notifications = notifQuery.data?.items ?? [];
  const unreadCount = notifications.filter((n) => !n.is_read).length;

  const currentLang = (
    i18n.language === "hi" || i18n.language === "gu" ? i18n.language : "en"
  ) as SupportedLanguage;
  const showUnreviewedNote = !UI_TRANSLATION_REVIEWED[currentLang];

  const navItems = [
    { to: "/dashboard", label: t("nav.dashboard"), icon: LayoutDashboard, enabled: true },
    { to: "/buyers", label: t("nav.buyers"), icon: Users, enabled: true },
    { to: "/invoices", label: t("nav.invoices"), icon: FileText, enabled: false },
    { to: "/payments", label: t("nav.payments"), icon: IndianRupee, enabled: false },
    { to: "/reminders", label: t("nav.reminders"), icon: Mail, enabled: false },
    { to: "/claims", label: t("nav.claims"), icon: Scale, enabled: false },
    { to: "/settings", label: t("nav.settings"), icon: Settings, enabled: true },
  ];

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white">
        <div className="max-w-7xl mx-auto px-3 sm:px-6 h-16 flex items-center justify-between gap-2">
          <div className="flex items-center gap-3 min-w-0">
            <Link
              to="/dashboard"
              className="font-bold text-base sm:text-lg text-slate-900 truncate min-h-11 flex items-center"
            >
              {t("app.name")}
            </Link>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {memberships.length > 1 && (
              <div className="flex items-center gap-1">
                <Building2 className="w-4 h-4 text-slate-500 hidden sm:block" aria-hidden="true" />
                <label htmlFor="business-switcher" className="sr-only">
                  {t("nav.switchBusiness")}
                </label>
                <select
                  id="business-switcher"
                  value={activeBusinessId ?? ""}
                  onChange={(e) => setActiveBusinessId(e.target.value)}
                  className="min-h-11 max-w-36 sm:max-w-48 rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-800"
                >
                  {memberships.map((m) => (
                    <option key={m.business_id} value={m.business_id}>
                      {m.business_name} ({m.role})
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div>
              <label htmlFor="language-switcher" className="sr-only">
                {t("nav.language")}
              </label>
              <select
                id="language-switcher"
                value={currentLang}
                onChange={(e) => setAppLanguage(e.target.value as SupportedLanguage)}
                className="min-h-11 rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-800"
              >
                <option value="en">EN</option>
                <option value="hi">हिन्दी</option>
                <option value="gu">ગુજરાતી</option>
              </select>
            </div>

            <div className="relative">
              <button
                type="button"
                aria-label={t("notifications.title")}
                aria-expanded={bellOpen}
                onClick={() => setBellOpen((prev) => !prev)}
                className="relative min-h-11 min-w-11 inline-flex items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
              >
                <Bell className="w-5 h-5" aria-hidden="true" />
                {unreadCount > 0 && (
                  <span className="absolute -top-1 -right-1 rounded-full bg-red-600 px-1.5 py-0.5 text-[11px] font-semibold text-white">
                    {unreadCount}
                  </span>
                )}
              </button>

              {bellOpen && (
                <div
                  className="absolute right-0 mt-2 w-80 max-w-[calc(100vw-1.5rem)] rounded-xl border border-slate-200 bg-white shadow-lg p-3 z-40"
                  role="region"
                  aria-label={t("notifications.title")}
                >
                  <div className="flex items-center justify-between pb-2 border-b border-slate-100">
                    <span className="text-sm font-semibold text-slate-900">
                      {t("notifications.title")}
                    </span>
                    {unreadCount > 0 && (
                      <button
                        type="button"
                        onClick={() => markAllRead.mutate()}
                        className="text-xs font-medium text-blue-700 hover:underline min-h-8 px-2"
                      >
                        {t("notifications.markAllRead")}
                      </button>
                    )}
                  </div>
                  <div className="max-h-72 overflow-y-auto divide-y divide-slate-100">
                    {notifications.length === 0 ? (
                      <p className="py-4 text-center text-sm text-slate-500">
                        {t("notifications.empty")}
                      </p>
                    ) : (
                      notifications.map((n) => (
                        <div
                          key={n.id}
                          className={`py-2.5 space-y-1 ${n.is_read ? "opacity-70" : ""}`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <p className="text-xs font-semibold text-slate-900">{n.title}</p>
                            {!n.is_read && (
                              <button
                                type="button"
                                onClick={() => markRead.mutate(n.id)}
                                className="text-xs text-blue-700 hover:underline shrink-0"
                              >
                                {t("notifications.markRead")}
                              </button>
                            )}
                          </div>
                          <p className="text-xs text-slate-600">{n.body}</p>
                          <p className="text-[11px] text-slate-400">
                            {formatDateTime(n.created_at)}
                          </p>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            <button
              type="button"
              onClick={() => void logout()}
              aria-label={t("nav.logout")}
              className="min-h-11 min-w-11 px-2.5 inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white text-sm font-medium text-slate-700 hover:bg-slate-100"
            >
              <LogOut className="w-4 h-4" aria-hidden="true" />
              <span className="hidden md:inline">{t("nav.logout")}</span>
            </button>
          </div>
        </div>

        {showUnreviewedNote && (
          <div className="bg-amber-50 border-t border-amber-200 px-4 py-1.5 text-xs text-amber-900 text-center">
            {t("app.translationUnreviewed")}
          </div>
        )}
      </header>

      <div className="flex-1 max-w-7xl w-full mx-auto flex flex-col md:flex-row">
        <aside className="hidden md:flex md:w-56 md:flex-col border-r border-slate-200 bg-white p-3 gap-1 shrink-0">
          {navItems.map((item) => {
            const Icon = item.icon;
            if (!item.enabled) {
              return (
                <div
                  key={item.to}
                  aria-disabled="true"
                  className="min-h-11 px-3 py-2 rounded-lg flex items-center justify-between text-sm text-slate-400 cursor-not-allowed"
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="w-4 h-4" aria-hidden="true" />
                    {item.label}
                  </span>
                  <span className="text-[11px] rounded bg-slate-100 px-1.5 py-0.5 text-slate-500">
                    {t("app.comingSoon")}
                  </span>
                </div>
              );
            }
            return (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  `min-h-11 px-3 py-2 rounded-lg flex items-center gap-2.5 text-sm font-medium ${
                    isActive
                      ? "bg-blue-50 text-blue-800"
                      : "text-slate-700 hover:bg-slate-100"
                  }`
                }
              >
                <Icon className="w-4 h-4" aria-hidden="true" />
                {item.label}
              </NavLink>
            );
          })}
        </aside>

        <main className="flex-1 min-w-0 p-3 sm:p-6 pb-24 md:pb-8">
          <Outlet />
        </main>
      </div>

      <nav
        aria-label="Mobile navigation"
        className="md:hidden fixed bottom-0 inset-x-0 z-30 border-t border-slate-200 bg-white grid grid-cols-3"
      >
        {navItems
          .filter((i) => i.enabled)
          .map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  `min-h-12 py-2 flex flex-col items-center justify-center gap-0.5 text-xs font-medium ${
                    isActive ? "text-blue-700" : "text-slate-600"
                  }`
                }
              >
                <Icon className="w-5 h-5" aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
      </nav>
    </div>
  );
}
