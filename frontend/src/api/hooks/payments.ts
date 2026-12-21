import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiRequest } from "../client";
import type {
  AutoAllocateResponse,
  PaymentAllocationResponse,
  PaymentCreate,
  PaymentEventCreate,
  PaymentEventResponse,
  PaymentListResponse,
  PaymentReceiptResponse,
  PaymentResponse,
} from "../types";

export interface PaymentListParams {
  buyerId?: string;
  mode?: string;
  state?: string;
  verified?: string;
  limit?: number;
  offset?: number;
}

export function usePayments(businessId: string | null, params: PaymentListParams = {}) {
  const limit = params.limit ?? 20;
  const offset = params.offset ?? 0;
  const qs = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  if (params.buyerId) qs.set("buyer_id", params.buyerId);
  if (params.mode) qs.set("mode", params.mode);
  if (params.state) qs.set("state", params.state);
  if (params.verified === "true" || params.verified === "false") {
    qs.set("verified", params.verified);
  }

  return useQuery({
    queryKey: ["payments", businessId, params],
    queryFn: () =>
      apiRequest<PaymentListResponse>(
        `/businesses/${businessId}/payments?${qs.toString()}`
      ),
    enabled: Boolean(businessId),
  });
}

export function usePayment(businessId: string | null, paymentId: string | undefined) {
  return useQuery({
    queryKey: ["payment", businessId, paymentId],
    queryFn: () =>
      apiRequest<PaymentResponse>(`/businesses/${businessId}/payments/${paymentId}`),
    enabled: Boolean(businessId && paymentId),
  });
}

export function usePaymentReceipt(
  businessId: string | null,
  paymentId: string | undefined,
  enabled = false
) {
  return useQuery({
    queryKey: ["paymentReceipt", businessId, paymentId],
    queryFn: () =>
      apiRequest<PaymentReceiptResponse>(
        `/businesses/${businessId}/payments/${paymentId}/receipt`
      ),
    enabled: Boolean(businessId && paymentId) && enabled,
  });
}

export function useCreatePayment(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      payload,
      idempotencyKey,
    }: {
      payload: PaymentCreate;
      idempotencyKey: string;
    }) =>
      apiRequest<PaymentResponse>(`/businesses/${businessId}/payments`, {
        method: "POST",
        body: payload,
        headers: { "Idempotency-Key": idempotencyKey },
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["payments", businessId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useRecordPaymentEvent(businessId: string | null, paymentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: PaymentEventCreate) =>
      apiRequest<PaymentEventResponse>(
        `/businesses/${businessId}/payments/${paymentId}/events`,
        { method: "POST", body: payload }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["payments", businessId] });
      void qc.invalidateQueries({ queryKey: ["payment", businessId, paymentId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId] });
      void qc.invalidateQueries({ queryKey: ["invoiceLedger", businessId] });
    },
  });
}

export function useAllocatePayment(businessId: string | null, paymentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { invoice_id: string; amount: string }) =>
      apiRequest<PaymentAllocationResponse>(
        `/businesses/${businessId}/payments/${paymentId}/allocations`,
        { method: "POST", body: payload }
      ),
    onSuccess: (_data, vars) => {
      void qc.invalidateQueries({ queryKey: ["payments", businessId] });
      void qc.invalidateQueries({ queryKey: ["payment", businessId, paymentId] });
      void qc.invalidateQueries({
        queryKey: ["invoiceSummary", businessId, vars.invoice_id],
      });
      void qc.invalidateQueries({
        queryKey: ["invoiceLedger", businessId, vars.invoice_id],
      });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useReleaseAllocation(businessId: string | null, paymentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { invoice_id: string; amount: string }) =>
      apiRequest<PaymentAllocationResponse>(
        `/businesses/${businessId}/payments/${paymentId}/allocations/release`,
        { method: "POST", body: payload }
      ),
    onSuccess: (_data, vars) => {
      void qc.invalidateQueries({ queryKey: ["payments", businessId] });
      void qc.invalidateQueries({ queryKey: ["payment", businessId, paymentId] });
      void qc.invalidateQueries({
        queryKey: ["invoiceSummary", businessId, vars.invoice_id],
      });
      void qc.invalidateQueries({
        queryKey: ["invoiceLedger", businessId, vars.invoice_id],
      });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useAutoAllocatePayment(businessId: string | null, paymentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiRequest<AutoAllocateResponse>(
        `/businesses/${businessId}/payments/${paymentId}/auto-allocate`,
        { method: "POST" }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["payments", businessId] });
      void qc.invalidateQueries({ queryKey: ["payment", businessId, paymentId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId] });
      void qc.invalidateQueries({ queryKey: ["invoiceLedger", businessId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}
