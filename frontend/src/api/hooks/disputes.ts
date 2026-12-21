import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiRequest } from "../client";
import type {
  DisputeCreate,
  DisputeResolveRequest,
  DisputeResponse,
  DisputeUpdate,
} from "../types";

export function useInvoiceDisputes(
  businessId: string | null,
  invoiceId: string | undefined,
  enabled = true
) {
  return useQuery({
    queryKey: ["disputes", businessId, invoiceId],
    queryFn: () =>
      apiRequest<DisputeResponse[]>(
        `/businesses/${businessId}/invoices/${invoiceId}/disputes`
      ),
    enabled: Boolean(businessId && invoiceId) && enabled,
  });
}

export function useCreateDispute(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: DisputeCreate) =>
      apiRequest<DisputeResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/disputes`,
        { method: "POST", body: payload }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["disputes", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useUpdateDispute(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      disputeId,
      payload,
    }: {
      disputeId: string;
      payload: DisputeUpdate;
    }) =>
      apiRequest<DisputeResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/disputes/${disputeId}`,
        { method: "PATCH", body: payload }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["disputes", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useResolveDispute(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      disputeId,
      payload,
    }: {
      disputeId: string;
      payload: DisputeResolveRequest;
    }) =>
      apiRequest<DisputeResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/disputes/${disputeId}/resolve`,
        { method: "POST", body: payload }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["disputes", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}
