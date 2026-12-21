import { useEffect, useState } from "react";
import { QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError, apiRequest } from "./client";
import type {
  BusinessCreate,
  BusinessResponse,
  BusinessUpdate,
  BuyerCreate,
  BuyerListResponse,
  BuyerResponse,
  BuyerUpdate,
  DashboardResponse,
  MemberCreate,
  MemberResponse,
  NotificationListResponse,
} from "./types";

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: (failureCount, error) => {
          if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
            return false;
          }
          return failureCount < 1;
        },
        staleTime: 30_000,
        refetchOnWindowFocus: false,
      },
      mutations: {
        retry: false,
      },
    },
  });
}

export function useDashboard(businessId: string | null, asOf?: string) {
  const qs = asOf ? `?as_of=${encodeURIComponent(asOf)}` : "";
  return useQuery({
    queryKey: ["dashboard", businessId, asOf ?? "today"],
    queryFn: () => apiRequest<DashboardResponse>(`/businesses/${businessId}/dashboard${qs}`),
    enabled: Boolean(businessId),
  });
}

export interface BuyerListParams {
  search?: string;
  includeArchived?: boolean;
  limit?: number;
  offset?: number;
}

export function useBuyers(businessId: string | null, params: BuyerListParams = {}) {
  const limit = params.limit ?? 20;
  const offset = params.offset ?? 0;
  const search = params.search?.trim() ?? "";
  const includeArchived = Boolean(params.includeArchived);

  const qs = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
    include_archived: String(includeArchived),
  });
  if (search) {
    qs.set("search", search);
  }

  return useQuery({
    queryKey: ["buyers", businessId, { limit, offset, search, includeArchived }],
    queryFn: () =>
      apiRequest<BuyerListResponse>(`/businesses/${businessId}/buyers?${qs.toString()}`),
    enabled: Boolean(businessId),
  });
}

export function useBuyer(businessId: string | null, buyerId: string | undefined) {
  return useQuery({
    queryKey: ["buyer", businessId, buyerId],
    queryFn: () => apiRequest<BuyerResponse>(`/businesses/${businessId}/buyers/${buyerId}`),
    enabled: Boolean(businessId && buyerId),
  });
}

export function useCreateBuyer(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: BuyerCreate) =>
      apiRequest<BuyerResponse>(`/businesses/${businessId}/buyers`, {
        method: "POST",
        body: payload,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["buyers", businessId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useUpdateBuyer(businessId: string | null, buyerId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: BuyerUpdate) =>
      apiRequest<BuyerResponse>(`/businesses/${businessId}/buyers/${buyerId}`, {
        method: "PATCH",
        body: payload,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["buyers", businessId] });
      void qc.invalidateQueries({ queryKey: ["buyer", businessId, buyerId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useArchiveBuyer(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (buyerId: string) =>
      apiRequest<void>(`/businesses/${businessId}/buyers/${buyerId}`, {
        method: "DELETE",
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["buyers", businessId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useBusiness(businessId: string | null) {
  return useQuery({
    queryKey: ["business", businessId],
    queryFn: () => apiRequest<BusinessResponse>(`/businesses/${businessId}`),
    enabled: Boolean(businessId),
  });
}

export function useCreateBusiness() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: BusinessCreate) =>
      apiRequest<BusinessResponse>("/businesses", {
        method: "POST",
        body: payload,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["businesses"] });
    },
  });
}

export function useUpdateBusiness(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: BusinessUpdate) =>
      apiRequest<BusinessResponse>(`/businesses/${businessId}`, {
        method: "PATCH",
        body: payload,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["business", businessId] });
    },
  });
}

export function useMembers(businessId: string | null) {
  return useQuery({
    queryKey: ["members", businessId],
    queryFn: () => apiRequest<MemberResponse[]>(`/businesses/${businessId}/members`),
    enabled: Boolean(businessId),
  });
}

export function useAddMember(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: MemberCreate) =>
      apiRequest<MemberResponse>(`/businesses/${businessId}/members`, {
        method: "POST",
        body: payload,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["members", businessId] });
    },
  });
}

export function useRemoveMember(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (userId: string) =>
      apiRequest<void>(`/businesses/${businessId}/members/${userId}`, {
        method: "DELETE",
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["members", businessId] });
    },
  });
}

function useWindowVisible(): boolean {
  const [visible, setVisible] = useState(() =>
    typeof document === "undefined" ? true : document.visibilityState !== "hidden"
  );
  useEffect(() => {
    const onVis = () => setVisible(document.visibilityState !== "hidden");
    const onFocus = () => setVisible(true);
    const onBlur = () => setVisible(false);
    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("focus", onFocus);
    window.addEventListener("blur", onBlur);
    return () => {
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("focus", onFocus);
      window.removeEventListener("blur", onBlur);
    };
  }, []);
  return visible;
}

export function useNotifications(enabled: boolean) {
  const isFocusedAndVisible = useWindowVisible();
  return useQuery({
    queryKey: ["notifications"],
    queryFn: () => apiRequest<NotificationListResponse>("/notifications?limit=20&offset=0"),
    enabled,
    // Poll ONLY when focused/visible and at most every 5 minutes (300_000 ms)
    refetchInterval: isFocusedAndVisible ? 300_000 : false,
  });
}

export function useMarkNotificationRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (notificationId: string) =>
      apiRequest<void>(`/notifications/${notificationId}/read`, { method: "POST" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["notifications"] });
    },
  });
}

export function useMarkAllNotificationsRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiRequest<void>("/notifications/read-all", { method: "POST" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["notifications"] });
    },
  });
}
