import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { useArchiveBuyer, useBuyers } from "../api/hooks";
import type { BuyerResponse } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { BuyerFormDialog } from "../features/buyers/BuyerFormDialog";

const PAGE_LIMIT = 20;

export function BuyersPage() {
  const { t } = useTranslation();
  const { activeBusinessId, activeRole } = useAuth();
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [includeArchived, setIncludeArchived] = useState(false);
  const [offset, setOffset] = useState(0);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingBuyer, setEditingBuyer] = useState<BuyerResponse | null>(null);
  const [confirmArchiveBuyer, setConfirmArchiveBuyer] = useState<BuyerResponse | null>(
    null
  );

  useEffect(() => {
    const id = window.setTimeout(() => {
      setDebouncedSearch(searchInput);
      setOffset(0);
    }, 250);
    return () => window.clearTimeout(id);
  }, [searchInput]);

  const buyersQuery = useBuyers(activeBusinessId, {
    search: debouncedSearch,
    includeArchived,
    limit: PAGE_LIMIT,
    offset,
  });
  const archiveBuyer = useArchiveBuyer(activeBusinessId);

  const items = buyersQuery.data?.items ?? [];
  const total = buyersQuery.data?.total ?? 0;
  const fromIdx = total === 0 ? 0 : offset + 1;
  const toIdx = Math.min(offset + PAGE_LIMIT, total);
  const isOwner = activeRole === "owner";

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-slate-900">{t("buyers.title")}</h1>
        <button
          type="button"
          onClick={() => {
            setEditingBuyer(null);
            setDialogOpen(true);
          }}
          className="min-h-11 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
        >
          {t("buyers.addBuyer")}
        </button>
      </div>

      <div className="flex flex-col sm:flex-row sm:items-center gap-3">
        <div className="flex-1">
          <label htmlFor="buyer-search" className="sr-only">
            {t("buyers.searchPlaceholder")}
          </label>
          <input
            id="buyer-search"
            type="search"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder={t("buyers.searchPlaceholder")}
            className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          />
        </div>

        <label className="min-h-11 inline-flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
          <input
            type="checkbox"
            checked={includeArchived}
            onChange={(e) => {
              setIncludeArchived(e.target.checked);
              setOffset(0);
            }}
            className="h-4 w-4 rounded border-slate-300"
          />
          <span>{t("buyers.includeArchived")}</span>
        </label>
      </div>

      {buyersQuery.isLoading ? (
        <div className="py-10 text-center text-sm text-slate-600" role="status">
          {t("app.loading")}
        </div>
      ) : buyersQuery.isError ? (
        <div
          role="alert"
          className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800"
        >
          {buyersQuery.error.message}
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
          {t("buyers.empty")}
        </div>
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-600">
                <tr>
                  <th className="px-4 py-3">{t("buyers.name")}</th>
                  <th className="px-4 py-3">{t("buyers.gstin")}</th>
                  <th className="px-4 py-3">{t("buyers.apEmail")}</th>
                  <th className="px-4 py-3">{t("buyers.apPhone")}</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((buyer) => (
                  <tr key={buyer.id}>
                    <td className="px-4 py-3 font-medium">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Link
                          to={`/buyers/${buyer.id}`}
                          className="text-blue-700 hover:underline"
                        >
                          {buyer.name}
                        </Link>
                        {buyer.reminders_opted_out && (
                          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-800">
                            {t("buyers.optedOutBadge")}
                          </span>
                        )}
                        {buyer.archived_at && (
                          <span className="rounded-full bg-slate-200 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                            {t("buyers.archivedBadge")}
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-slate-700">{buyer.gstin ?? "—"}</td>
                    <td className="px-4 py-3 text-slate-700">{buyer.ap_email ?? "—"}</td>
                    <td className="px-4 py-3 text-slate-700">{buyer.ap_phone ?? "—"}</td>
                    <td className="px-4 py-3 text-right space-x-2 whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => {
                          setEditingBuyer(buyer);
                          setDialogOpen(true);
                        }}
                        className="min-h-11 px-3 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        {t("buyers.editBuyer")}
                      </button>
                      {isOwner && !buyer.archived_at && (
                        <button
                          type="button"
                          onClick={() => setConfirmArchiveBuyer(buyer)}
                          className="min-h-11 px-3 py-1.5 rounded-lg border border-red-300 text-xs font-medium text-red-700 hover:bg-red-50"
                        >
                          {t("buyers.archive")}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 px-4 py-3 text-xs text-slate-600">
            <span>{t("buyers.pageInfo", { from: fromIdx, to: toIdx, total })}</span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_LIMIT))}
                className="min-h-11 rounded-lg border border-slate-300 px-3 py-1.5 font-medium disabled:opacity-50"
              >
                {t("buyers.prevPage")}
              </button>
              <button
                type="button"
                disabled={offset + PAGE_LIMIT >= total}
                onClick={() => setOffset(offset + PAGE_LIMIT)}
                className="min-h-11 rounded-lg border border-slate-300 px-3 py-1.5 font-medium disabled:opacity-50"
              >
                {t("buyers.nextPage")}
              </button>
            </div>
          </div>
        </div>
      )}

      {dialogOpen && activeBusinessId && (
        <BuyerFormDialog
          businessId={activeBusinessId}
          initialBuyer={editingBuyer}
          onClose={() => setDialogOpen(false)}
        />
      )}

      {confirmArchiveBuyer && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-3"
          role="dialog"
          aria-modal="true"
          aria-labelledby="archive-confirm-title"
        >
          <div className="w-full max-w-sm rounded-xl bg-white p-5 shadow-xl space-y-4">
            <h2 id="archive-confirm-title" className="text-lg font-bold text-slate-900">
              {t("buyers.archiveConfirmTitle")}
            </h2>
            <p className="text-sm text-slate-600">
              {t("buyers.archiveConfirmDesc", { name: confirmArchiveBuyer.name })}
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmArchiveBuyer(null)}
                className="min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700"
              >
                {t("buyers.cancel")}
              </button>
              <button
                type="button"
                onClick={async () => {
                  await archiveBuyer.mutateAsync(confirmArchiveBuyer.id);
                  setConfirmArchiveBuyer(null);
                }}
                className="min-h-11 rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-700"
              >
                {t("buyers.confirmArchive")}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
