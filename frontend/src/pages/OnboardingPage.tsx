import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { z } from "zod";

import { ApiError } from "../api/client";
import { useCreateBusiness } from "../api/hooks";
import { useAuth } from "../auth/AuthContext";

const UDYAM_REGEX = /^UDYAM-[A-Z]{2}-\d{2}-\d{7}$/;

export function OnboardingPage() {
  const { t } = useTranslation();
  const { refreshMe, setActiveBusinessId } = useAuth();
  const createBiz = useCreateBusiness();
  const navigate = useNavigate();
  const [serverError, setServerError] = useState<string | null>(null);

  const schema = z.object({
    name: z.string().trim().min(1, t("onboarding.nameRequired")),
    udyam_number: z
      .string()
      .trim()
      .transform((v) => v.toUpperCase())
      .refine((v) => v === "" || UDYAM_REGEX.test(v), t("onboarding.udyamFormatError")),
    udyam_date: z.string().optional(),
    enterprise_class: z.enum(["micro", "small", "medium"]),
    activity: z.enum(["manufacturing", "services", "trading"]),
  });
  type FormValues = z.infer<typeof schema>;

  const {
    register,
    handleSubmit,
    watch,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: "",
      udyam_number: "",
      udyam_date: "",
      enterprise_class: "micro",
      activity: "manufacturing",
    },
  });

  const watchedClass = watch("enterprise_class");
  const watchedActivity = watch("activity");
  const showIneligibleWarning =
    watchedClass === "medium" || watchedActivity === "trading";

  const onSubmit = async (values: FormValues) => {
    setServerError(null);
    try {
      const created = await createBiz.mutateAsync({
        name: values.name,
        udyam_number: values.udyam_number || "",
        udyam_date: values.udyam_date ? values.udyam_date : null,
        enterprise_class: values.enterprise_class,
        activity: values.activity,
      });
      await refreshMe();
      setActiveBusinessId(created.id);
      navigate("/dashboard", { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        setServerError(err.message);
      } else {
        setServerError(t("app.somethingWentWrong"));
      }
    }
  };

  return (
    <main className="min-h-screen flex items-center justify-center bg-slate-50 p-4">
      <div className="w-full max-w-lg rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-5">
        <div className="space-y-1">
          <h1 className="text-xl font-bold text-slate-900">{t("onboarding.title")}</h1>
          <p className="text-sm text-slate-600">{t("onboarding.subtitle")}</p>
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
            <label htmlFor="biz-name" className="block text-sm font-medium text-slate-700">
              {t("onboarding.businessName")}
            </label>
            <input
              id="biz-name"
              type="text"
              {...register("name")}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            {errors.name && (
              <p role="alert" aria-live="polite" className="text-xs text-red-700">
                {errors.name.message}
              </p>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="space-y-1">
              <label htmlFor="biz-udyam" className="block text-sm font-medium text-slate-700">
                {t("onboarding.udyamNumber")}
              </label>
              <input
                id="biz-udyam"
                type="text"
                placeholder="UDYAM-MH-01-0000123"
                {...register("udyam_number")}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm uppercase"
              />
              <p className="text-xs text-slate-500">{t("onboarding.udyamHint")}</p>
              {errors.udyam_number && (
                <p role="alert" aria-live="polite" className="text-xs text-red-700">
                  {errors.udyam_number.message}
                </p>
              )}
            </div>

            <div className="space-y-1">
              <label htmlFor="biz-udyam-date" className="block text-sm font-medium text-slate-700">
                {t("onboarding.udyamDate")}
              </label>
              <input
                id="biz-udyam-date"
                type="date"
                {...register("udyam_date")}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="space-y-1">
              <label htmlFor="biz-class" className="block text-sm font-medium text-slate-700">
                {t("onboarding.enterpriseClass")}
              </label>
              <select
                id="biz-class"
                {...register("enterprise_class")}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="micro">{t("onboarding.classMicro")}</option>
                <option value="small">{t("onboarding.classSmall")}</option>
                <option value="medium">{t("onboarding.classMedium")}</option>
              </select>
            </div>

            <div className="space-y-1">
              <label htmlFor="biz-activity" className="block text-sm font-medium text-slate-700">
                {t("onboarding.activity")}
              </label>
              <select
                id="biz-activity"
                {...register("activity")}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="manufacturing">{t("onboarding.activityManufacturing")}</option>
                <option value="services">{t("onboarding.activityServices")}</option>
                <option value="trading">{t("onboarding.activityTrading")}</option>
              </select>
            </div>
          </div>

          {showIneligibleWarning && (
            <div
              role="note"
              className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
            >
              {t("onboarding.ineligibleWarning")}
            </div>
          )}

          <button
            type="submit"
            disabled={isSubmitting}
            className="min-h-11 w-full rounded-lg bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
          >
            {isSubmitting ? t("onboarding.submitting") : t("onboarding.submit")}
          </button>
        </form>
      </div>
    </main>
  );
}
