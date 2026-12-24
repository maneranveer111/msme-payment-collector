import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiRequest } from "../client";
import type {
  ClaimCloseRequest,
  ClaimCreateRequest,
  ClaimEventCreate,
  ClaimEventResponse,
  ClaimFiledRequest,
  ClaimListResponse,
  ClaimReadinessRequest,
  ClaimReadinessResponse,
  ClaimResponse,
} from "../types";

export interface ClaimListParams {
  status?: string;
  buyerId?: string;
  limit?: number;
  offset?: number;
}

export function useClaims(businessId: string | null, params: ClaimListParams = {}) {
  const limit = params.limit ?? 20;
  const offset = params.offset ?? 0;
  const qs = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  if (params.status) qs.set("status", params.status);
  if (params.buyerId) qs.set("buyer_id", params.buyerId);

  return useQuery({
    queryKey: ["claims", businessId, params],
    queryFn: () =>
      apiRequest<ClaimListResponse>(`/businesses/${businessId}/claims?${qs.toString()}`),
    enabled: Boolean(businessId),
  });
}

export function useClaim(
  businessId: string | null,
  claimId: string | undefined,
  refetchIntervalMs: number | false = false
) {
  return useQuery({
    queryKey: ["claim", businessId, claimId],
    queryFn: () =>
      apiRequest<ClaimResponse>(`/businesses/${businessId}/claims/${claimId}`),
    enabled: Boolean(businessId && claimId),
    refetchInterval: refetchIntervalMs,
  });
}

export function useClaimReadiness(businessId: string | null) {
  return useMutation({
    mutationFn: (payload: ClaimReadinessRequest) =>
      apiRequest<ClaimReadinessResponse>(`/businesses/${businessId}/claims/readiness`, {
        method: "POST",
        body: payload,
      }),
  });
}

export function useCreateClaim(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: ClaimCreateRequest) =>
      apiRequest<ClaimResponse>(`/businesses/${businessId}/claims`, {
        method: "POST",
        body: payload,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["claims", businessId] });
    },
  });
}

export function useGenerateClaimPack(businessId: string | null, claimId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiRequest<ClaimResponse>(
        `/businesses/${businessId}/claims/${claimId}/generate-pack`,
        { method: "POST" }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["claim", businessId, claimId] });
      void qc.invalidateQueries({ queryKey: ["claims", businessId] });
    },
  });
}

export async function downloadClaimPackBlob(
  businessId: string,
  claimId: string
): Promise<Blob> {
  return apiRequest<Blob>(
    `/businesses/${businessId}/claims/${claimId}/download`,
    { responseType: "blob" }
  );
}

export function useMarkClaimFiled(businessId: string | null, claimId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: ClaimFiledRequest) =>
      apiRequest<ClaimResponse>(`/businesses/${businessId}/claims/${claimId}/filed`, {
        method: "POST",
        body: payload,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["claim", businessId, claimId] });
      void qc.invalidateQueries({ queryKey: ["claims", businessId] });
      void qc.invalidateQueries({ queryKey: ["invoices", businessId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useAddClaimEvent(businessId: string | null, claimId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: ClaimEventCreate) =>
      apiRequest<ClaimEventResponse>(
        `/businesses/${businessId}/claims/${claimId}/events`,
        { method: "POST", body: payload }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["claim", businessId, claimId] });
    },
  });
}

export function useCloseClaim(businessId: string | null, claimId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: ClaimCloseRequest) =>
      apiRequest<ClaimResponse>(`/businesses/${businessId}/claims/${claimId}/close`, {
        method: "POST",
        body: payload,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["claim", businessId, claimId] });
      void qc.invalidateQueries({ queryKey: ["claims", businessId] });
      void qc.invalidateQueries({ queryKey: ["invoices", businessId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}
