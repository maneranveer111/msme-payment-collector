import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import { useBuyer } from "../api/hooks";
import { useAuth } from "../auth/AuthContext";
import { BuyerFormDialog } from "../features/buyers/BuyerFormDialog";

export function BuyerDetailPage() {
  const { t } = useTranslation();
  const { buyerId } = useParams();
  const { activeBusinessId } = useAuth();
  const buyerQuery = useBuyer(activeBusinessId, buyerId);
  const [editOpen, setEditOpen] = useState(false);

  if (buyerQuery.isLoading) {
    return (
      <div className="py-10 text-center text-sm text-slate-600" role="status">
        {t("app.loading")}
      </div>
    );
  }

  if (buyerQuery.isError) {
    return (
      <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
        {buyerQuery.error.message}
      </div>
    );
  }

  const buyer = buyerQuery.data;
  if (!buyer) return null;

  return (
    <div className="space-y-4">
      <Link to="/buyers" className="inline-flex min-h-11 items-center text-sm font-medium text-blue-700 hover:underline">
        ← {t("buyers.backToList")}
      </Link>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <h1 className="text-2xl font-bold text-slate-900">{buyer.name}</h1>
          <div className="flex flex-wrap gap-2">
            {buyer.reminders_opted_out && (
              <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-medium text-amber-800">
                {t("buyers.optedOutBadge")}
              </span>
            )}
            {buyer.archived_at && (
              <span className="rounded-full bg-slate-200 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                {t("buyers.archivedBadge")}
              </span>
            )}
            {buyer.relationship_sensitive && (
              <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-medium text-amber-800">
                {t("dashboard.sensitive")}
              </span>
            )}
          </div>
        </div>

        <button
          type="button"
          onClick={() => setEditOpen(true)}
          className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
        >
          {t("buyers.editBuyer")}
        </button>
      </div>

      <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
        <h2 className="text-base font-semibold text-slate-900">
          {t("buyers.contactDetails")}
        </h2>
        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
          <div>
            <dt className="text-xs text-slate-500">{t("buyers.gstin")}</dt>
            <dd className="font-medium text-slate-900">{buyer.gstin ?? "—"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">{t("buyers.buyerType")}</dt>
            <dd className="font-medium text-slate-900">{buyer.buyer_type}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">{t("buyers.apEmail")}</dt>
            <dd className="font-medium text-slate-900">{buyer.ap_email ?? "—"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">{t("buyers.apPhone")}</dt>
            <dd className="font-medium text-slate-900">{buyer.ap_phone ?? "—"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">{t("buyers.purchasingName")}</dt>
            <dd className="font-medium text-slate-900">
              {buyer.purchasing_contact_name ?? "—"}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">{t("buyers.purchasingEmail")}</dt>
            <dd className="font-medium text-slate-900">{buyer.purchasing_email ?? "—"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">{t("buyers.purchasingPhone")}</dt>
            <dd className="font-medium text-slate-900">{buyer.purchasing_phone ?? "—"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">{t("buyers.notes")}</dt>
            <dd className="font-medium text-slate-900">{buyer.notes ?? "—"}</dd>
          </div>
        </dl>
      </section>

      {editOpen && activeBusinessId && (
        <BuyerFormDialog
          businessId={activeBusinessId}
          initialBuyer={buyer}
          onClose={() => setEditOpen(false)}
        />
      )}
    </div>
  );
}
