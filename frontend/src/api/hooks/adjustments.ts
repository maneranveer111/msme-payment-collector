import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiRequest } from "../client";
import type {
  AdjustmentCreate,
  AdjustmentResponse,
  AdjustmentVoidRequest,
} from "../types";

export function useInvoiceAdjustments(
  businessId: string | null,
  invoiceId: string | undefined,
  enabled = true
) {
  return useQuery({
    queryKey: ["adjustments", businessId, invoiceId],
    queryFn: () =>
      apiRequest<AdjustmentResponse[]>(
        `/businesses/${businessId}/invoices/${invoiceId}/adjustments`
      ),
    enabled: Boolean(businessId && invoiceId) && enabled,
  });
}

export function useCreateAdjustment(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: AdjustmentCreate) =>
      apiRequest<AdjustmentResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/adjustments`,
        { method: "POST", body: payload }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["adjustments", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["invoiceLedger", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useVoidAdjustment(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      adjId,
      payload,
    }: {
      adjId: string;
      payload: AdjustmentVoidRequest;
    }) =>
      apiRequest<AdjustmentResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/adjustments/${adjId}/void`,
        { method: "POST", body: payload }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["adjustments", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["invoiceLedger", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}
