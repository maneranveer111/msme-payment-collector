import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import { ApiError } from "../../api/client";
import { useCreateBuyer, useUpdateBuyer } from "../../api/hooks";
import type { BuyerResponse } from "../../api/types";

const GSTIN_REGEX = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;

interface Props {
  businessId: string;
  initialBuyer?: BuyerResponse | null;
  onClose: () => void;
}

export function BuyerFormDialog({ businessId, initialBuyer, onClose }: Props) {
  const { t } = useTranslation();
  const createBuyer = useCreateBuyer(businessId);
  const updateBuyer = useUpdateBuyer(businessId, initialBuyer?.id ?? "");
  const [serverError, setServerError] = useState<string | null>(null);

  const schema = z.object({
    name: z.string().trim().min(1, t("buyers.name")),
    gstin: z
      .string()
      .trim()
      .transform((v) => v.toUpperCase())
      .refine((v) => v === "" || GSTIN_REGEX.test(v), t("buyers.gstinInvalid")),
    buyer_type: z.enum([
      "company",
      "llp",
      "partnership",
      "proprietorship",
      "other",
      "unknown",
    ]),
    ap_email: z.string().trim().email(t("auth.invalidEmail")).or(z.literal("")),
    ap_phone: z.string().trim(),
    purchasing_contact_name: z.string().trim(),
    purchasing_email: z.string().trim().email(t("auth.invalidEmail")).or(z.literal("")),
    purchasing_phone: z.string().trim(),
    relationship_sensitive: z.boolean(),
    notes: z.string().trim(),
  });
  type FormValues = z.infer<typeof schema>;

  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: initialBuyer?.name ?? "",
      gstin: initialBuyer?.gstin ?? "",
      buyer_type:
        (initialBuyer?.buyer_type as FormValues["buyer_type"] | undefined) ?? "unknown",
      ap_email: initialBuyer?.ap_email ?? "",
      ap_phone: initialBuyer?.ap_phone ?? "",
      purchasing_contact_name: initialBuyer?.purchasing_contact_name ?? "",
      purchasing_email: initialBuyer?.purchasing_email ?? "",
      purchasing_phone: initialBuyer?.purchasing_phone ?? "",
      relationship_sensitive: initialBuyer?.relationship_sensitive ?? false,
      notes: initialBuyer?.notes ?? "",
    },
  });

  useEffect(() => {
    reset({
      name: initialBuyer?.name ?? "",
      gstin: initialBuyer?.gstin ?? "",
      buyer_type:
        (initialBuyer?.buyer_type as FormValues["buyer_type"] | undefined) ?? "unknown",
      ap_email: initialBuyer?.ap_email ?? "",
      ap_phone: initialBuyer?.ap_phone ?? "",
      purchasing_contact_name: initialBuyer?.purchasing_contact_name ?? "",
      purchasing_email: initialBuyer?.purchasing_email ?? "",
      purchasing_phone: initialBuyer?.purchasing_phone ?? "",
      relationship_sensitive: initialBuyer?.relationship_sensitive ?? false,
      notes: initialBuyer?.notes ?? "",
    });
  }, [initialBuyer, reset]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  const onSubmit = async (values: FormValues) => {
    setServerError(null);
    const payload = {
      name: values.name,
      gstin: values.gstin || null,
      buyer_type: values.buyer_type,
      ap_email: values.ap_email || null,
      ap_phone: values.ap_phone || null,
      purchasing_contact_name: values.purchasing_contact_name || null,
      purchasing_email: values.purchasing_email || null,
      purchasing_phone: values.purchasing_phone || null,
      relationship_sensitive: values.relationship_sensitive,
      notes: values.notes || null,
    };

    try {
      if (initialBuyer) {
        await updateBuyer.mutateAsync(payload);
      } else {
        await createBuyer.mutateAsync(payload);
      }
      onClose();
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 409 && err.message.toLowerCase().includes("gstin")) {
          setError("gstin", { message: err.message });
        } else {
          setServerError(err.message);
        }
      } else {
        setServerError(t("app.somethingWentWrong"));
      }
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-3"
      role="dialog"
      aria-modal="true"
      aria-labelledby="buyer-dialog-title"
    >
      <div className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-xl bg-white p-5 shadow-xl space-y-4">
        <h2 id="buyer-dialog-title" className="text-lg font-bold text-slate-900">
          {initialBuyer ? t("buyers.editBuyer") : t("buyers.addBuyer")}
        </h2>

        {serverError && (
          <div
            role="alert"
            aria-live="assertive"
            className="rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800"
          >
            {serverError}
          </div>
        )}

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-3" noValidate>
          <div className="space-y-1">
            <label htmlFor="buyer-name" className="block text-sm font-medium text-slate-700">
              {t("buyers.name")}
            </label>
            <input
              id="buyer-name"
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

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label htmlFor="buyer-gstin" className="block text-sm font-medium text-slate-700">
                {t("buyers.gstin")}
              </label>
              <input
                id="buyer-gstin"
                type="text"
                placeholder="27AABCU9603R1ZM"
                {...register("gstin")}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm uppercase"
              />
              <p className="text-[11px] text-slate-500">{t("buyers.gstinHint")}</p>
              {errors.gstin && (
                <p role="alert" aria-live="polite" className="text-xs text-red-700">
                  {errors.gstin.message}
                </p>
              )}
            </div>

            <div className="space-y-1">
              <label htmlFor="buyer-type" className="block text-sm font-medium text-slate-700">
                {t("buyers.buyerType")}
              </label>
              <select
                id="buyer-type"
                {...register("buyer_type")}
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="company">{t("buyers.typeCompany")}</option>
                <option value="llp">{t("buyers.typeLlp")}</option>
                <option value="partnership">{t("buyers.typePartnership")}</option>
                <option value="proprietorship">{t("buyers.typeProprietorship")}</option>
                <option value="other">{t("buyers.typeOther")}</option>
                <option value="unknown">{t("buyers.typeUnknown")}</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label htmlFor="buyer-ap-email" className="block text-sm font-medium text-slate-700">
                {t("buyers.apEmail")}
              </label>
              <input
                id="buyer-ap-email"
                type="email"
                {...register("ap_email")}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
              {errors.ap_email && (
                <p role="alert" aria-live="polite" className="text-xs text-red-700">
                  {errors.ap_email.message}
                </p>
              )}
            </div>

            <div className="space-y-1">
              <label htmlFor="buyer-ap-phone" className="block text-sm font-medium text-slate-700">
                {t("buyers.apPhone")}
              </label>
              <input
                id="buyer-ap-phone"
                type="tel"
                {...register("ap_phone")}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="space-y-1">
              <label htmlFor="buyer-purch-name" className="block text-sm font-medium text-slate-700">
                {t("buyers.purchasingName")}
              </label>
              <input
                id="buyer-purch-name"
                type="text"
                {...register("purchasing_contact_name")}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="buyer-purch-email" className="block text-sm font-medium text-slate-700">
                {t("buyers.purchasingEmail")}
              </label>
              <input
                id="buyer-purch-email"
                type="email"
                {...register("purchasing_email")}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="buyer-purch-phone" className="block text-sm font-medium text-slate-700">
                {t("buyers.purchasingPhone")}
              </label>
              <input
                id="buyer-purch-phone"
                type="tel"
                {...register("purchasing_phone")}
                className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <label className="flex items-center gap-2 min-h-11 text-sm text-slate-800 cursor-pointer">
            <input
              type="checkbox"
              {...register("relationship_sensitive")}
              className="h-4 w-4 rounded border-slate-300"
            />
            <span>{t("buyers.relationshipSensitive")}</span>
          </label>

          <div className="space-y-1">
            <label htmlFor="buyer-notes" className="block text-sm font-medium text-slate-700">
              {t("buyers.notes")}
            </label>
            <textarea
              id="buyer-notes"
              rows={2}
              {...register("notes")}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              {t("buyers.cancel")}
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
            >
              {isSubmitting ? t("buyers.saving") : t("buyers.save")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
