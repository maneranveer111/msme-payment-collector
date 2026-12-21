import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiRequest } from "../client";
import type {
  AcceptanceEventCreate,
  AcceptanceEventResponse,
  AcceptanceLinkResponse,
  PublicAcceptanceView,
} from "../types";

export function useAcceptanceEvents(
  businessId: string | null,
  invoiceId: string | undefined,
  enabled = true
) {
  return useQuery({
    queryKey: ["acceptanceEvents", businessId, invoiceId],
    queryFn: () =>
      apiRequest<AcceptanceEventResponse[]>(
        `/businesses/${businessId}/invoices/${invoiceId}/acceptance-events`
      ),
    enabled: Boolean(businessId && invoiceId) && enabled,
  });
}

export function useCreateAcceptanceEvent(
  businessId: string | null,
  invoiceId: string
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: AcceptanceEventCreate) =>
      apiRequest<AcceptanceEventResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/acceptance-events`,
        { method: "POST", body: payload }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["acceptanceEvents", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["disputes", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useCreateAcceptanceLink(
  businessId: string | null,
  invoiceId: string
) {
  // Never store the returned link in React Query cache
  return useMutation({
    mutationFn: () =>
      apiRequest<AcceptanceLinkResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/acceptance-link`,
        { method: "POST" }
      ),
  });
}

export function useRevokeAcceptanceLinks(
  businessId: string | null,
  invoiceId: string
) {
  return useMutation({
    mutationFn: () =>
      apiRequest<void>(
        `/businesses/${businessId}/invoices/${invoiceId}/acceptance-link`,
        { method: "DELETE" }
      ),
  });
}

export function usePublicAcceptance(token: string | undefined) {
  return useQuery({
    queryKey: ["publicAcceptance", token],
    queryFn: () =>
      apiRequest<PublicAcceptanceView>(`/public/acceptance/${token}`, {
        skipAuth: true,
      }),
    enabled: Boolean(token),
  });
}

export function usePublicAcceptanceConfirm(token: string) {
  return useMutation({
    mutationFn: (payload: { buyer_name: string; note?: string | null }) =>
      apiRequest<AcceptanceEventResponse>(`/public/acceptance/${token}/confirm`, {
        method: "POST",
        body: payload,
        skipAuth: true,
      }),
  });
}

export function usePublicAcceptanceObject(token: string) {
  return useMutation({
    mutationFn: (payload: { buyer_name: string; reason: string }) =>
      apiRequest<AcceptanceEventResponse>(`/public/acceptance/${token}/object`, {
        method: "POST",
        body: payload,
        skipAuth: true,
      }),
  });
}
