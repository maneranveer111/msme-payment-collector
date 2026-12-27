import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { useBuyers } from "../api/hooks";
import { useClaims } from "../api/hooks/claims";
import type { ClaimResponse } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { translateEnum } from "../lib/labels";
import {
  DateText,
  EmptyState,
  ErrorNotice,
  ResponsiveTable,
  StatusChip,
  type ChipTone,
} from "../components/ui";
import { NoAccessPage } from "./NoAccessPage";

export function claimStatusTone(status: string): ChipTone {
  if (status === "ready" || status === "filed") return "green";
  if (status === "generating") return "blue";
  if (status === "failed") return "red";
  if (status === "closed") return "slate";
  return "amber";
}

const PAGE_SIZE = 20;

export function ClaimsPage() {
  const { t } = useTranslation();
  const { activeBusinessId, activeRole } = useAuth();

  const [status, setStatus] = useState("");
  const [buyerId, setBuyerId] = useState("");
  const [offset, setOffset] = useState(0);

  const isStaff = activeRole === "staff";
  const effectiveBizId = isStaff ? null : activeBusinessId;

  const buyersQuery = useBuyers(effectiveBizId, { limit: 100 });
  const claimsQuery = useClaims(effectiveBizId, {
    status: status || undefined,
    buyerId: buyerId || undefined,
    limit: PAGE_SIZE,
    offset,
  });

  if (isStaff) {
    return <NoAccessPage />;
  }

  const buyerNameMap = new Map(
    (buyersQuery.data?.items ?? []).map((b) => [b.id, b.name])
  );

  const items = claimsQuery.data?.items ?? [];
  const total = claimsQuery.data?.total ?? 0;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-slate-900">{t("claims.title")}</h1>
        <Link
          to="/claims/new"
          className="min-h-11 inline-flex items-center rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
        >
          {t("claims.newClaim")}
        </Link>
      </div>

      <div
        role="note"
        className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900"
      >
        {t("claims.disclaimer")}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="claims-filter-status" className="block text-xs font-medium text-slate-600 mb-1">
            {t("common.status")}
          </label>
          <select
            id="claims-filter-status"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setOffset(0);
            }}
            className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">{t("invoices.allStatuses")}</option>
            <option value="draft">draft</option>
            <option value="generating">generating</option>
            <option value="ready">ready</option>
            <option value="failed">failed</option>
            <option value="filed">filed</option>
            <option value="closed">closed</option>
          </select>
        </div>

        <div>
          <label htmlFor="claims-filter-buyer" className="block text-xs font-medium text-slate-600 mb-1">
            {t("invoices.buyer")}
          </label>
          <select
            id="claims-filter-buyer"
            value={buyerId}
            onChange={(e) => {
              setBuyerId(e.target.value);
              setOffset(0);
            }}
            className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">{t("invoices.allBuyers")}</option>
            {(buyersQuery.data?.items ?? []).map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {claimsQuery.isLoading ? (
        <div className="py-10 text-center text-sm text-slate-600" role="status">
          {t("app.loading")}
        </div>
      ) : claimsQuery.isError ? (
        <ErrorNotice message={claimsQuery.error.message} />
      ) : items.length === 0 ? (
        <EmptyState message={t("claims.noClaims")} />
      ) : (
        <>
          <ResponsiveTable<ClaimResponse>
            rows={items}
            getKey={(c) => c.id}
            columns={[
              {
                key: "buyer",
                header: t("invoices.buyer"),
                render: (c) => (
                  <Link
                    to={`/claims/${c.id}`}
                    className="inline-flex min-h-11 min-w-11 items-center font-semibold text-blue-700 hover:underline"
                  >
                    {buyerNameMap.get(c.buyer_id) ?? c.buyer_id.slice(0, 8)}
                  </Link>
                ),
              },
              {
                key: "status",
                header: t("common.status"),
                render: (c) => (
                  <StatusChip
                    label={translateEnum(t, "claimStatus", c.status)}
                    tone={claimStatusTone(c.status)}
                  />
                ),
              },
              {
                key: "asOf",
                header: t("invoices.asOfDate"),
                render: (c) => <DateText value={c.as_of} />,
              },
              {
                key: "portalRef",
                header: t("claims.portalReference"),
                render: (c) => c.portal_reference ?? "—",
              },
            ]}
            renderMobileCard={(c) => (
              <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-2 text-sm">
                <div className="flex items-center justify-between gap-2">
                  <Link
                    to={`/claims/${c.id}`}
                    className="inline-flex min-h-11 min-w-11 items-center font-semibold text-blue-700 hover:underline"
                  >
                    {buyerNameMap.get(c.buyer_id) ?? c.buyer_id.slice(0, 8)}
                  </Link>
                  <StatusChip
                    label={translateEnum(t, "claimStatus", c.status)}
                    tone={claimStatusTone(c.status)}
                  />
                </div>
                <p className="text-xs text-slate-600">
                  <DateText value={c.as_of} />
                  {c.portal_reference ? ` · ${c.portal_reference}` : ""}
                </p>
              </div>
            )}
          />

          <div className="flex items-center justify-between text-xs text-slate-600">
            <span>
              {t("common.pageInfo", {
                from: total === 0 ? 0 : offset + 1,
                to: Math.min(offset + PAGE_SIZE, total),
                total,
              })}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 py-1.5 disabled:opacity-40"
              >
                {t("common.prev")}
              </button>
              <button
                type="button"
                disabled={offset + PAGE_SIZE >= total}
                onClick={() => setOffset(offset + PAGE_SIZE)}
                className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 py-1.5 disabled:opacity-40"
              >
                {t("common.next")}
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
