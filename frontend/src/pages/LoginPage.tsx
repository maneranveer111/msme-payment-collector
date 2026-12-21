import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { z } from "zod";

import { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";

export function LoginPage() {
  const { t } = useTranslation();
  const { login, sessionExpiredMessage, clearSessionExpiredMessage } = useAuth();
  const navigate = useNavigate();
  const [serverError, setServerError] = useState<string | null>(null);

  const schema = z.object({
    email: z.string().trim().email(t("auth.invalidEmail")),
    password: z.string().min(10, t("auth.passwordMin")),
  });
  type FormValues = z.infer<typeof schema>;

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  const onSubmit = async (values: FormValues) => {
    setServerError(null);
    clearSessionExpiredMessage();
    try {
      const me = await login(values);
      navigate(me.memberships.length > 0 ? "/dashboard" : "/onboarding", {
        replace: true,
      });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 429) {
          setServerError(t("app.tooManyAttempts"));
        } else {
          setServerError(err.message);
        }
      } else {
        setServerError(t("app.somethingWentWrong"));
      }
    }
  };

  return (
    <main className="min-h-screen flex items-center justify-center bg-slate-50 p-4">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-5">
        <div className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-wide text-blue-700">
            {t("app.name")}
          </p>
          <h1 className="text-xl font-bold text-slate-900">{t("auth.loginTitle")}</h1>
        </div>

        {sessionExpiredMessage && (
          <div
            role="alert"
            aria-live="polite"
            className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
          >
            {t("app.sessionExpired")}
          </div>
        )}

        {serverError && (
          <div
            role="alert"
            aria-live="assertive"
            className="rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800"
          >
            {serverError}
          </div>
        )}

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
          <div className="space-y-1">
            <label htmlFor="login-email" className="block text-sm font-medium text-slate-700">
              {t("auth.email")}
            </label>
            <input
              id="login-email"
              type="email"
              autoComplete="email"
              {...register("email")}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            {errors.email && (
              <p role="alert" aria-live="polite" className="text-xs text-red-700">
                {errors.email.message}
              </p>
            )}
          </div>

          <div className="space-y-1">
            <label htmlFor="login-password" className="block text-sm font-medium text-slate-700">
              {t("auth.password")}
            </label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              {...register("password")}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            {errors.password && (
              <p role="alert" aria-live="polite" className="text-xs text-red-700">
                {errors.password.message}
              </p>
            )}
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="min-h-11 w-full rounded-lg bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
          >
            {isSubmitting ? t("auth.signingIn") : t("auth.signIn")}
          </button>
        </form>

        <p className="text-sm text-center text-slate-600">
          {t("auth.noAccount")}{" "}
          <Link to="/register" className="font-medium text-blue-700 hover:underline">
            {t("auth.registerLink")}
          </Link>
        </p>
      </div>
    </main>
  );
}
