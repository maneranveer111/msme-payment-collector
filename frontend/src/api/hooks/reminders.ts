import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiRequest } from "../client";
import type {
  AcknowledgementCreate,
  AcknowledgementResponse,
  BuyerResponse,
  PromiseCreateRequest,
  PromiseResponse,
  ReminderCreateManualRequest,
  ReminderEditRequest,
  ReminderListResponse,
  ReminderPreviewRequest,
  ReminderPreviewResponse,
  ReminderResponse,
  WriteOffCreate,
  WriteOffResponse,
} from "../types";

export function useTemplateReview() {
  return useQuery({
    queryKey: ["templateReview"],
    queryFn: () => apiRequest<Record<string, boolean>>("/reminders/template-review"),
  });
}

export interface ReminderListParams {
  status?: string;
  invoiceId?: string;
  buyerId?: string;
  limit?: number;
  offset?: number;
}

export function useReminders(
  businessId: string | null,
  params: ReminderListParams = {},
  enabled = true
) {
  const limit = params.limit ?? 20;
  const offset = params.offset ?? 0;
  const qs = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  if (params.status) qs.set("status", params.status);
  if (params.invoiceId) qs.set("invoice_id", params.invoiceId);
  if (params.buyerId) qs.set("buyer_id", params.buyerId);

  return useQuery({
    queryKey: ["reminders", businessId, params],
    queryFn: () =>
      apiRequest<ReminderListResponse>(
        `/businesses/${businessId}/reminders?${qs.toString()}`
      ),
    enabled: Boolean(businessId) && enabled,
  });
}

export function useReminder(
  businessId: string | null,
  reminderId: string | undefined,
  refetchIntervalMs: number | false = false
) {
  return useQuery({
    queryKey: ["reminder", businessId, reminderId],
    queryFn: () =>
      apiRequest<ReminderResponse>(
        `/businesses/${businessId}/reminders/${reminderId}`
      ),
    enabled: Boolean(businessId && reminderId),
    refetchInterval: refetchIntervalMs,
  });
}

export function useGenerateReminders(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiRequest<{ drafts_created: number }>(
        `/businesses/${businessId}/reminders/generate`,
        { method: "POST" }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["reminders", businessId] });
    },
  });
}

export function usePreviewInvoiceReminder(businessId: string | null, invoiceId: string) {
  return useMutation({
    mutationFn: (payload: ReminderPreviewRequest) =>
      apiRequest<ReminderPreviewResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/reminders/preview`,
        { method: "POST", body: payload }
      ),
  });
}

export function useCreateManualReminder(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: ReminderCreateManualRequest) =>
      apiRequest<ReminderResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/reminders`,
        { method: "POST", body: payload }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["reminders", businessId] });
    },
  });
}

export function useEditReminder(businessId: string | null, reminderId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: ReminderEditRequest) =>
      apiRequest<ReminderResponse>(
        `/businesses/${businessId}/reminders/${reminderId}`,
        { method: "PATCH", body: payload }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["reminders", businessId] });
      void qc.invalidateQueries({ queryKey: ["reminder", businessId, reminderId] });
    },
  });
}

export function useApproveReminder(businessId: string | null, reminderId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiRequest<ReminderResponse>(
        `/businesses/${businessId}/reminders/${reminderId}/approve`,
        { method: "POST" }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["reminders", businessId] });
      void qc.invalidateQueries({ queryKey: ["reminder", businessId, reminderId] });
    },
  });
}

export function useRegenerateReminder(businessId: string | null, reminderId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiRequest<ReminderResponse>(
        `/businesses/${businessId}/reminders/${reminderId}/regenerate`,
        { method: "POST" }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["reminders", businessId] });
      void qc.invalidateQueries({ queryKey: ["reminder", businessId, reminderId] });
    },
  });
}

export function useCancelReminder(businessId: string | null, reminderId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiRequest<ReminderResponse>(
        `/businesses/${businessId}/reminders/${reminderId}/cancel`,
        { method: "POST" }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["reminders", businessId] });
      void qc.invalidateQueries({ queryKey: ["reminder", businessId, reminderId] });
    },
  });
}

export function useMarkWhatsappSent(businessId: string | null, reminderId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (proofDocumentId: string | null) =>
      apiRequest<ReminderResponse>(
        `/businesses/${businessId}/reminders/${reminderId}/mark-sent`,
        { method: "POST", body: { proof_document_id: proofDocumentId } }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["reminders", businessId] });
      void qc.invalidateQueries({ queryKey: ["reminder", businessId, reminderId] });
    },
  });
}

export function useInvoicePromises(
  businessId: string | null,
  invoiceId: string | undefined,
  enabled = true
) {
  return useQuery({
    queryKey: ["promises", businessId, invoiceId],
    queryFn: () =>
      apiRequest<PromiseResponse[]>(
        `/businesses/${businessId}/invoices/${invoiceId}/promises`
      ),
    enabled: Boolean(businessId && invoiceId) && enabled,
  });
}

export function useCreatePromise(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: PromiseCreateRequest) =>
      apiRequest<PromiseResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/promises`,
        { method: "POST", body: payload }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["promises", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useCancelPromise(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ promiseId, reason }: { promiseId: string; reason: string }) =>
      apiRequest<PromiseResponse>(
        `/businesses/${businessId}/promises/${promiseId}/cancel`,
        { method: "POST", body: { reason } }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["promises", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useInvoiceAcknowledgements(
  businessId: string | null,
  invoiceId: string | undefined,
  enabled = true
) {
  return useQuery({
    queryKey: ["acknowledgements", businessId, invoiceId],
    queryFn: () =>
      apiRequest<AcknowledgementResponse[]>(
        `/businesses/${businessId}/invoices/${invoiceId}/acknowledgements`
      ),
    enabled: Boolean(businessId && invoiceId) && enabled,
  });
}

export function useCreateAcknowledgement(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: AcknowledgementCreate) =>
      apiRequest<AcknowledgementResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/acknowledgements`,
        { method: "POST", body: payload }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["acknowledgements", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useWriteOffInvoice(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: WriteOffCreate) =>
      apiRequest<WriteOffResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/write-off`,
        { method: "POST", body: payload }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["invoices", businessId] });
      void qc.invalidateQueries({ queryKey: ["invoice", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useBuyerOptIn(businessId: string | null, buyerId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (note: string) =>
      apiRequest<BuyerResponse>(
        `/businesses/${businessId}/buyers/${buyerId}/reminders-opt-in`,
        { method: "POST", body: { note } }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["buyers", businessId] });
      void qc.invalidateQueries({ queryKey: ["buyer", businessId, buyerId] });
    },
  });
}

export function usePublicUnsubscribe(token: string | undefined) {
  return useQuery({
    queryKey: ["publicUnsubscribe", token],
    queryFn: () =>
      apiRequest<{ business_name: string; buyer_name: string }>(
        `/public/unsubscribe/${token}`,
        { skipAuth: true }
      ),
    enabled: Boolean(token),
  });
}

export function usePublicUnsubscribeConfirm(token: string) {
  return useMutation({
    mutationFn: () =>
      apiRequest<{ opted_out: boolean; business_name: string; buyer_name: string }>(
        `/public/unsubscribe/${token}`,
        { method: "POST", skipAuth: true }
      ),
  });
}
