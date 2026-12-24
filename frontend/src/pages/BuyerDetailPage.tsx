import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import { ApiError } from "../api/client";
import { useBuyer } from "../api/hooks";
import { useBuyerOptIn } from "../api/hooks/reminders";
import { useAuth } from "../auth/AuthContext";
import { Dialog, ErrorNotice } from "../components/ui";
import { BuyerFormDialog } from "../features/buyers/BuyerFormDialog";

export function BuyerDetailPage() {
  const { t } = useTranslation();
  const { buyerId } = useParams();
  const { activeBusinessId, activeRole } = useAuth();
  const buyerQuery = useBuyer(activeBusinessId, buyerId);
  const optInMut = useBuyerOptIn(activeBusinessId, buyerId ?? "");
  const [editOpen, setEditOpen] = useState(false);
  const [optInOpen, setOptInOpen] = useState(false);
  const [optInNote, setOptInNote] = useState("");
  const [optInErr, setOptInErr] = useState<string | null>(null);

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

        <div className="flex flex-wrap gap-2">
          {buyer.reminders_opted_out &&
            (activeRole === "owner" || activeRole === "accountant") && (
              <button
                type="button"
                onClick={() => {
                  setOptInErr(null);
                  setOptInNote("");
                  setOptInOpen(true);
                }}
                className="min-h-11 rounded-lg border border-amber-400 bg-amber-50 px-4 py-2 text-sm font-medium text-amber-900 hover:bg-amber-100"
              >
                {t("buyers.optBackIn")}
              </button>
            )}
          <button
            type="button"
            onClick={() => setEditOpen(true)}
            className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
          >
            {t("buyers.editBuyer")}
          </button>
        </div>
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

      <Dialog
        open={optInOpen}
        title={t("buyers.optBackIn")}
        onClose={() => setOptInOpen(false)}
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!optInNote.trim()) return;
            setOptInErr(null);
            try {
              await optInMut.mutateAsync(optInNote.trim());
              setOptInOpen(false);
            } catch (err) {
              setOptInErr(
                err instanceof ApiError ? err.message : t("app.somethingWentWrong")
              );
            }
          }}
          className="space-y-3 text-sm"
        >
          <ErrorNotice message={optInErr} />
          <div>
            <label htmlFor="buyer-opt-in-note" className="block text-sm font-medium mb-1">
              {t("buyers.optBackInNote")}
            </label>
            <input
              id="buyer-opt-in-note"
              type="text"
              required
              value={optInNote}
              onChange={(e) => setOptInNote(e.target.value)}
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setOptInOpen(false)}
              className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm"
            >
              {t("common.cancel")}
            </button>
            <button
              type="submit"
              disabled={optInMut.isPending}
              className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white"
            >
              {t("common.save")}
            </button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
