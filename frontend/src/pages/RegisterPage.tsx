import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { z } from "zod";

import { ApiError, apiRequest } from "../api/client";
import { useAuth } from "../auth/AuthContext";

export function RegisterPage() {
  const { t } = useTranslation();
  const { register: registerUser, login } = useAuth();
  const navigate = useNavigate();
  const [serverError, setServerError] = useState<string | null>(null);
  const [inviteRequired, setInviteRequired] = useState(false);

  useEffect(() => {
    let cancelled = false;
    apiRequest<{ mode: string; invite_required: boolean }>(
      "/auth/registration-info",
      { skipAuth: true }
    )
      .then((info) => {
        if (!cancelled) {
          setInviteRequired(Boolean(info.invite_required));
        }
      })
      .catch(() => {
        // Default to false if info endpoint is unreachable; server enforces anyway.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const schema = z.object({
    full_name: z.string().trim().min(1, t("auth.fullNameRequired")),
    email: z.string().trim().email(t("auth.invalidEmail")),
    password: z.string().min(10, t("auth.passwordMin")),
    invite_code: z.string().optional(),
  });
  type FormValues = z.infer<typeof schema>;

  const {
    register,
    handleSubmit,
    watch,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  const passwordValue = watch("password", "");

  const onSubmit = async (values: FormValues) => {
    setServerError(null);
    if (inviteRequired && !(values.invite_code ?? "").trim()) {
      setServerError(t("auth.inviteCodeRequired"));
      return;
    }
    try {
      await registerUser({
        full_name: values.full_name,
        email: values.email,
        password: values.password,
        ...(inviteRequired
          ? { invite_code: (values.invite_code ?? "").trim() }
          : {}),
      });
      await login({ email: values.email, password: values.password });
      navigate("/onboarding", { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 403) {
          setServerError(t("auth.inviteOnlyError"));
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
          <h1 className="text-xl font-bold text-slate-900">{t("auth.registerTitle")}</h1>
        </div>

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
            <label htmlFor="reg-name" className="block text-sm font-medium text-slate-700">
              {t("auth.fullName")}
            </label>
            <input
              id="reg-name"
              type="text"
              autoComplete="name"
              {...register("full_name")}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            {errors.full_name && (
              <p role="alert" aria-live="polite" className="text-xs text-red-700">
                {errors.full_name.message}
              </p>
            )}
          </div>

          <div className="space-y-1">
            <label htmlFor="reg-email" className="block text-sm font-medium text-slate-700">
              {t("auth.email")}
            </label>
            <input
              id="reg-email"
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
            <label htmlFor="reg-password" className="block text-sm font-medium text-slate-700">
              {t("auth.password")}
            </label>
            <input
              id="reg-password"
              type="password"
              autoComplete="new-password"
              {...register("password")}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <p
              className={`text-xs ${
                passwordValue.length >= 10 ? "text-emerald-700" : "text-slate-500"
              }`}
            >
              {t("auth.passwordHint")} ({passwordValue.length}/10)
            </p>
            {errors.password && (
              <p role="alert" aria-live="polite" className="text-xs text-red-700">
                {errors.password.message}
              </p>
            )}
          </div>

          {inviteRequired && (
            <div className="space-y-1">
              <label htmlFor="reg-invite" className="block text-sm font-medium text-slate-700">
                {t("auth.inviteCode")}
              </label>
              <input
                id="reg-invite"
                type="text"
                autoComplete="off"
                {...register("invite_code")}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          )}

          <button
            type="submit"
            disabled={isSubmitting}
            className="min-h-11 w-full rounded-lg bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
          >
            {isSubmitting ? t("auth.creatingAccount") : t("auth.createAccount")}
          </button>
        </form>

        <p className="text-sm text-center text-slate-600">
          {t("auth.haveAccount")}{" "}
          <Link to="/login" className="font-medium text-blue-700 hover:underline">
            {t("auth.loginLink")}
          </Link>
        </p>
      </div>
    </main>
  );
}
