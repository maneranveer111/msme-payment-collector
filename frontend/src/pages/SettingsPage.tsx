import { Eye, EyeOff } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  ApiError,
  apiRequest,
  setAccessToken,
  setStoredRefreshToken,
} from "../api/client";
import type { TokenResponse } from "../api/types";
import {
  useAddMember,
  useBusiness,
  useMembers,
  useRemoveMember,
  useUpdateBusiness,
} from "../api/hooks";
import { useAuth } from "../auth/AuthContext";
import { BankAccountsTab } from "../features/settings/BankAccountsTab";
import {
  setAppLanguage,
  type SupportedLanguage,
} from "../i18n";

type TabKey = "profile" | "members" | "bankAccounts" | "account";

export function SettingsPage() {
  const { t, i18n } = useTranslation();
  const { user, activeBusinessId, activeRole, refreshMe, logout } = useAuth();
  const [tab, setTab] = useState<TabKey>("profile");

  const isOwner = activeRole === "owner";
  const bizQuery = useBusiness(activeBusinessId);
  const updateBiz = useUpdateBusiness(activeBusinessId);
  const membersQuery = useMembers(activeBusinessId);
  const addMember = useAddMember(activeBusinessId);
  const removeMember = useRemoveMember(activeBusinessId);

  const [name, setName] = useState("");
  const [udyamNumber, setUdyamNumber] = useState("");
  const [udyamDate, setUdyamDate] = useState("");
  const [enterpriseClass, setEnterpriseClass] = useState("micro");
  const [activity, setActivity] = useState("manufacturing");
  const [contactEmail, setContactEmail] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [reminderLang, setReminderLang] = useState("en");
  const [profileMsg, setProfileMsg] = useState<string | null>(null);
  const [profileErr, setProfileErr] = useState<string | null>(null);

  const [newMemberEmail, setNewMemberEmail] = useState("");
  const [newMemberRole, setNewMemberRole] = useState<"staff" | "accountant">("staff");
  const [digestSaving, setDigestSaving] = useState(false);
  const [digestMsg, setDigestMsg] = useState<string | null>(null);
  const [digestErr, setDigestErr] = useState<string | null>(null);
  const [memberErr, setMemberErr] = useState<string | null>(null);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPasswords, setShowPasswords] = useState(false);
  const [pwSaving, setPwSaving] = useState(false);
  const [pwMsg, setPwMsg] = useState<string | null>(null);
  const [pwErr, setPwErr] = useState<string | null>(null);

  useEffect(() => {
    const b = bizQuery.data;
    if (b) {
      setName(b.name);
      setUdyamNumber(b.udyam_number ?? "");
      setUdyamDate(b.udyam_date ?? "");
      setEnterpriseClass(b.enterprise_class ?? "micro");
      setActivity(b.activity ?? "manufacturing");
      setContactEmail(b.contact_email ?? "");
      setContactPhone(b.contact_phone ?? "");
      setReminderLang(b.reminder_language ?? "en");
    }
  }, [bizQuery.data]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setProfileMsg(null);
    setProfileErr(null);
    const emailTrim = contactEmail.trim();
    if (emailTrim && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(emailTrim)) {
      setProfileErr(t("auth.invalidEmail"));
      return;
    }
    const phoneTrim = contactPhone.trim();
    if (phoneTrim && !/^\+?[0-9]{8,15}$/.test(phoneTrim)) {
      setProfileErr(t("settings.invalidPhone"));
      return;
    }
    try {
      await updateBiz.mutateAsync({
        name,
        udyam_number: udyamNumber || "",
        udyam_date: udyamDate || null,
        enterprise_class: enterpriseClass as "micro" | "small" | "medium",
        activity: activity as "manufacturing" | "services" | "trading",
        contact_email: emailTrim || null,
        contact_phone: phoneTrim || null,
        reminder_language: reminderLang as "en" | "hi" | "gu" | "mr",
      });
      await refreshMe();
      setProfileMsg(t("settings.profileSaved"));
    } catch (err) {
      setProfileErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleAddMember = async (e: React.FormEvent) => {
    e.preventDefault();
    setMemberErr(null);
    try {
      await addMember.mutateAsync({
        email: newMemberEmail.trim(),
        role: newMemberRole,
      });
      setNewMemberEmail("");
    } catch (err) {
      setMemberErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  const handleRemoveMember = async (userId: string) => {
    setMemberErr(null);
    try {
      await removeMember.mutateAsync(userId);
    } catch (err) {
      setMemberErr(err instanceof ApiError ? err.message : t("app.somethingWentWrong"));
    }
  };

  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-bold text-slate-900">{t("settings.title")}</h1>

      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2" role="tablist">
        {(
          [
            { key: "profile", label: t("settings.tabProfile"), show: true },
            { key: "members", label: t("settings.tabMembers"), show: true },
            {
              key: "bankAccounts",
              label: t("settings.tabBankAccounts"),
              show: activeRole === "owner" || activeRole === "accountant",
            },
            { key: "account", label: t("settings.tabAccount"), show: true },
          ] as const
        )
          .filter((tb) => tb.show)
          .map((tb) => (
          <button
            key={tb.key}
            type="button"
            role="tab"
            aria-selected={tab === tb.key}
            onClick={() => setTab(tb.key)}
            className={`min-h-11 rounded-lg px-4 py-2 text-sm font-medium ${
              tab === tb.key
                ? "bg-blue-700 text-white"
                : "bg-white text-slate-700 border border-slate-200 hover:bg-slate-50"
            }`}
          >
            {tb.label}
          </button>
        ))}
      </div>

      {tab === "profile" && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
          {profileMsg && (
            <div role="status" className="rounded-lg border border-emerald-300 bg-emerald-50 p-3 text-sm text-emerald-900">
              {profileMsg}
            </div>
          )}
          {profileErr && (
            <div role="alert" className="rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800">
              {profileErr}
            </div>
          )}

          <form onSubmit={handleSaveProfile} className="space-y-4" noValidate>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-1">
                <label htmlFor="set-biz-name" className="block text-sm font-medium text-slate-700">
                  {t("onboarding.businessName")}
                </label>
                <input
                  id="set-biz-name"
                  type="text"
                  disabled={!isOwner}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
                />
              </div>

              <div className="space-y-1">
                <label htmlFor="set-udyam" className="block text-sm font-medium text-slate-700">
                  {t("onboarding.udyamNumber")}
                </label>
                <input
                  id="set-udyam"
                  type="text"
                  disabled={!isOwner}
                  value={udyamNumber}
                  onChange={(e) => setUdyamNumber(e.target.value.toUpperCase())}
                  className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
                />
              </div>

              <div className="space-y-1">
                <label htmlFor="set-udyam-date" className="block text-sm font-medium text-slate-700">
                  {t("onboarding.udyamDate")}
                </label>
                <input
                  id="set-udyam-date"
                  type="date"
                  disabled={!isOwner}
                  value={udyamDate}
                  onChange={(e) => setUdyamDate(e.target.value)}
                  className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
                />
              </div>

              <div className="space-y-1">
                <label htmlFor="set-class" className="block text-sm font-medium text-slate-700">
                  {t("onboarding.enterpriseClass")}
                </label>
                <select
                  id="set-class"
                  disabled={!isOwner}
                  value={enterpriseClass}
                  onChange={(e) => setEnterpriseClass(e.target.value)}
                  className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm disabled:bg-slate-100"
                >
                  <option value="micro">{t("onboarding.classMicro")}</option>
                  <option value="small">{t("onboarding.classSmall")}</option>
                  <option value="medium">{t("onboarding.classMedium")}</option>
                </select>
              </div>

              <div className="space-y-1">
                <label htmlFor="set-activity" className="block text-sm font-medium text-slate-700">
                  {t("onboarding.activity")}
                </label>
                <select
                  id="set-activity"
                  disabled={!isOwner}
                  value={activity}
                  onChange={(e) => setActivity(e.target.value)}
                  className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm disabled:bg-slate-100"
                >
                  <option value="manufacturing">{t("onboarding.activityManufacturing")}</option>
                  <option value="services">{t("onboarding.activityServices")}</option>
                  <option value="trading">{t("onboarding.activityTrading")}</option>
                </select>
              </div>

              <div className="space-y-1">
                <label htmlFor="set-rem-lang" className="block text-sm font-medium text-slate-700">
                  {t("settings.reminderLanguage")}
                </label>
                <select
                  id="set-rem-lang"
                  disabled={!isOwner}
                  value={reminderLang}
                  onChange={(e) => setReminderLang(e.target.value)}
                  className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm disabled:bg-slate-100"
                >
                  <option value="en">English</option>
                  <option value="hi">हिन्दी</option>
                  <option value="gu">ગુજરાતી</option>
                  <option value="mr">मराठी</option>
                </select>
              </div>

              <div className="space-y-1">
                <label htmlFor="set-contact-email" className="block text-sm font-medium text-slate-700">
                  {t("settings.contactEmail")}
                </label>
                <input
                  id="set-contact-email"
                  type="email"
                  disabled={!isOwner}
                  value={contactEmail}
                  onChange={(e) => setContactEmail(e.target.value)}
                  className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
                />
              </div>

              <div className="space-y-1">
                <label htmlFor="set-contact-phone" className="block text-sm font-medium text-slate-700">
                  {t("settings.contactPhone")}
                </label>
                <input
                  id="set-contact-phone"
                  type="tel"
                  disabled={!isOwner}
                  value={contactPhone}
                  onChange={(e) => setContactPhone(e.target.value)}
                  className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
                />
              </div>
            </div>

            {isOwner && (
              <button
                type="submit"
                disabled={updateBiz.isPending}
                className="min-h-11 rounded-lg bg-blue-700 px-5 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
              >
                {t("settings.saveProfile")}
              </button>
            )}
          </form>
        </section>
      )}

      {tab === "members" && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-5">
          <h2 className="text-base font-semibold text-slate-900">
            {t("settings.membersTitle")}
          </h2>

          {memberErr && (
            <div role="alert" className="rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800">
              {memberErr}
            </div>
          )}

          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs text-slate-500">
                <tr>
                  <th className="py-2 pr-3">{t("auth.fullName")}</th>
                  <th className="py-2 pr-3">{t("auth.email")}</th>
                  <th className="py-2 pr-3">{t("settings.memberRole")}</th>
                  {isOwner && <th className="py-2 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(membersQuery.data ?? []).map((m) => (
                  <tr key={m.user_id}>
                    <td className="py-2.5 pr-3 font-medium">{m.full_name}</td>
                    <td className="py-2.5 pr-3">{m.email}</td>
                    <td className="py-2.5 pr-3 capitalize">{m.role}</td>
                    {isOwner && (
                      <td className="py-2.5 text-right">
                        <button
                          type="button"
                          onClick={() => void handleRemoveMember(m.user_id)}
                          className="min-h-11 rounded-lg border border-red-300 px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50"
                        >
                          {t("settings.removeMember")}
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {isOwner && (
            <form onSubmit={handleAddMember} className="border-t border-slate-200 pt-4 space-y-3">
              <h3 className="text-sm font-semibold text-slate-900">
                {t("settings.addMemberTitle")}
              </h3>
              <div className="flex flex-col sm:flex-row gap-3">
                <div className="flex-1">
                  <label htmlFor="member-email" className="sr-only">
                    {t("settings.memberEmail")}
                  </label>
                  <input
                    id="member-email"
                    type="email"
                    required
                    value={newMemberEmail}
                    onChange={(e) => setNewMemberEmail(e.target.value)}
                    placeholder={t("settings.memberEmail")}
                    className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="member-role" className="sr-only">
                    {t("settings.memberRole")}
                  </label>
                  <select
                    id="member-role"
                    value={newMemberRole}
                    onChange={(e) =>
                      setNewMemberRole(e.target.value as "staff" | "accountant")
                    }
                    className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  >
                    <option value="staff">{t("settings.roleStaff")}</option>
                    <option value="accountant">{t("settings.roleAccountant")}</option>
                  </select>
                </div>
                <button
                  type="submit"
                  disabled={addMember.isPending}
                  className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
                >
                  {t("settings.addMember")}
                </button>
              </div>
            </form>
          )}
        </section>
      )}

      {tab === "bankAccounts" &&
        activeBusinessId &&
        (activeRole === "owner" || activeRole === "accountant") && (
          <BankAccountsTab businessId={activeBusinessId} />
        )}

      {tab === "account" && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
          <h2 className="text-base font-semibold text-slate-900">
            {t("settings.accountTitle")}
          </h2>
          {user && (
            <p className="text-sm text-slate-700">
              {t("settings.signedInAs", { email: user.email })}
            </p>
          )}
          {digestMsg && (
            <p role="status" className="text-xs text-emerald-700">
              {digestMsg}
            </p>
          )}
          {digestErr && (
            <p role="alert" className="text-xs text-red-700">
              {digestErr}
            </p>
          )}
          {user && (
            <label className="flex items-center gap-3 min-h-11 cursor-pointer text-sm text-slate-800">
              <input
                type="checkbox"
                role="switch"
                checked={user.digest_enabled ?? true}
                disabled={digestSaving}
                onChange={async (e) => {
                  setDigestSaving(true);
                  setDigestMsg(null);
                  setDigestErr(null);
                  try {
                    await apiRequest("/me/preferences", {
                      method: "PATCH",
                      body: { digest_enabled: e.target.checked },
                    });
                    await refreshMe();
                    setDigestMsg(t("settings.dailyDigestSaved"));
                  } catch (err) {
                    setDigestErr(
                      err instanceof ApiError
                        ? err.message
                        : t("app.somethingWentWrong")
                    );
                  } finally {
                    setDigestSaving(false);
                  }
                }}
                className="h-5 w-5 rounded border-slate-300"
              />
              <span>{t("settings.dailyDigestLabel")}</span>
            </label>
          )}
          <div className="max-w-xs space-y-1">
            <label htmlFor="account-lang" className="block text-sm font-medium text-slate-700">
              {t("nav.language")}
            </label>
            <select
              id="account-lang"
              value={i18n.language}
              onChange={(e) => setAppLanguage(e.target.value as SupportedLanguage)}
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="en">English</option>
              <option value="hi">हिन्दी</option>
              <option value="gu">ગુજરાતી</option>
              <option value="mr">मराठी</option>
            </select>
          </div>
          <div className="border-t border-slate-200 pt-4 space-y-3 max-w-sm">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">
                {t("settings.changePasswordTitle")}
              </h3>
              <button
                type="button"
                onClick={() => setShowPasswords((prev) => !prev)}
                className="min-h-11 px-2 inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 hover:text-slate-900"
              >
                {showPasswords ? (
                  <EyeOff className="w-4 h-4" aria-hidden="true" />
                ) : (
                  <Eye className="w-4 h-4" aria-hidden="true" />
                )}
                {showPasswords ? t("auth.hidePassword") : t("auth.showPassword")}
              </button>
            </div>
            {pwMsg && (
              <div
                role="status"
                aria-live="polite"
                className="rounded-lg border border-emerald-300 bg-emerald-50 p-2.5 text-sm text-emerald-900"
              >
                {pwMsg}
              </div>
            )}
            {pwErr && (
              <div
                role="alert"
                aria-live="assertive"
                className="rounded-lg border border-red-300 bg-red-50 p-2.5 text-sm text-red-800"
              >
                {pwErr}
              </div>
            )}
            <form
              className="space-y-3"
              noValidate
              onSubmit={async (e) => {
                e.preventDefault();
                setPwMsg(null);
                setPwErr(null);
                if (newPassword.length < 10) {
                  setPwErr(t("auth.passwordMin"));
                  return;
                }
                if (newPassword !== confirmPassword) {
                  setPwErr(t("settings.passwordMismatch"));
                  return;
                }
                if (newPassword === currentPassword) {
                  setPwErr(t("settings.passwordSameAsCurrent"));
                  return;
                }
                setPwSaving(true);
                try {
                  const tokens = await apiRequest<TokenResponse>(
                    "/auth/change-password",
                    {
                      method: "POST",
                      body: {
                        current_password: currentPassword,
                        new_password: newPassword,
                      },
                    }
                  );
                  setAccessToken(tokens.access_token);
                  setStoredRefreshToken(tokens.refresh_token);
                  setCurrentPassword("");
                  setNewPassword("");
                  setConfirmPassword("");
                  setPwMsg(t("settings.passwordChanged"));
                } catch (err) {
                  setPwErr(
                    err instanceof ApiError
                      ? err.message
                      : t("app.somethingWentWrong")
                  );
                } finally {
                  setPwSaving(false);
                }
              }}
            >
              <div className="space-y-1">
                <label
                  htmlFor="pw-current"
                  className="block text-sm font-medium text-slate-700"
                >
                  {t("settings.currentPassword")}
                </label>
                <input
                  id="pw-current"
                  type={showPasswords ? "text" : "password"}
                  autoComplete="current-password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div className="space-y-1">
                <label
                  htmlFor="pw-new"
                  className="block text-sm font-medium text-slate-700"
                >
                  {t("settings.newPassword")}
                </label>
                <input
                  id="pw-new"
                  type={showPasswords ? "text" : "password"}
                  autoComplete="new-password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div className="space-y-1">
                <label
                  htmlFor="pw-confirm"
                  className="block text-sm font-medium text-slate-700"
                >
                  {t("settings.confirmNewPassword")}
                </label>
                <input
                  id="pw-confirm"
                  type={showPasswords ? "text" : "password"}
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <button
                type="submit"
                disabled={pwSaving}
                className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
              >
                {pwSaving ? t("app.saving") : t("settings.updatePassword")}
              </button>
            </form>
          </div>

          <button
            type="button"
            onClick={() => void logout()}
            className="min-h-11 rounded-lg border border-red-300 px-4 py-2 text-sm font-semibold text-red-700 hover:bg-red-50"
          >
            {t("nav.logout")}
          </button>
        </section>
      )}
    </div>
  );
}
