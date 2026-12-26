import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { apiRequest } from "../api/client";
import {
  useMarkAllNotificationsRead,
  useMarkNotificationRead,
} from "../api/hooks";
import type { NotificationListResponse } from "../api/types";
import { DateText, EmptyState, ErrorNotice } from "../components/ui";

const PAGE_SIZE = 20;

export function NotificationsPage() {
  const { t } = useTranslation();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [offset, setOffset] = useState(0);

  const listQuery = useQuery({
    queryKey: ["notifications", "page", { unreadOnly, offset }],
    queryFn: () => {
      const qs = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String(offset),
      });
      if (unreadOnly) qs.set("unread", "true");
      return apiRequest<NotificationListResponse>(`/notifications?${qs.toString()}`);
    },
  });

  const markOne = useMarkNotificationRead();
  const markAll = useMarkAllNotificationsRead();

  const items = listQuery.data?.items ?? [];
  const total = listQuery.data?.total ?? 0;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-slate-900">
          {t("notifications.title")}
        </h1>
        <div className="flex flex-wrap items-center gap-3">
          <label className="min-h-11 flex items-center gap-2 text-sm cursor-pointer">
            <input
              type="checkbox"
              checked={unreadOnly}
              onChange={(e) => {
                setUnreadOnly(e.target.checked);
                setOffset(0);
              }}
              className="h-4 w-4 rounded border-slate-300"
            />
            <span>{t("notifications.unreadOnly")}</span>
          </label>
          <button
            type="button"
            disabled={markAll.isPending}
            onClick={() => void markAll.mutateAsync()}
            className="min-h-11 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
          >
            {t("notifications.markAllRead")}
          </button>
        </div>
      </div>

      {listQuery.isLoading ? (
        <div className="py-10 text-center text-sm text-slate-600" role="status">
          {t("app.loading")}
        </div>
      ) : listQuery.isError ? (
        <ErrorNotice message={listQuery.error.message} />
      ) : items.length === 0 ? (
        <EmptyState message={t("notifications.empty")} />
      ) : (
        <>
          <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
            {items.map((n) => (
              <li
                key={n.id}
                className={`p-4 flex flex-wrap items-start justify-between gap-3 text-sm ${
                  n.is_read ? "bg-white" : "bg-blue-50/40"
                }`}
              >
                <div className="space-y-1">
                  <div className="font-semibold text-slate-900">
                    {n.link ? (
                      <Link to={n.link} className="inline-flex min-h-11 min-w-11 items-center text-blue-700 hover:underline">
                        {n.title}
                      </Link>
                    ) : (
                      n.title
                    )}
                  </div>
                  <p className="text-xs text-slate-700">{n.body}</p>
                  <p className="text-[11px] text-slate-500">
                    <DateText value={n.created_at} />
                  </p>
                </div>
                {!n.is_read && (
                  <button
                    type="button"
                    disabled={markOne.isPending}
                    onClick={() => void markOne.mutateAsync(n.id)}
                    className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50"
                  >
                    {t("notifications.markRead")}
                  </button>
                )}
              </li>
            ))}
          </ul>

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
