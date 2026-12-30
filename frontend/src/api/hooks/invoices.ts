import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { apiRequest } from "../client";
import type {
  InvoiceCancelRequest,
  InvoiceCreate,
  InvoiceListResponse,
  InvoiceResponse,
  InvoiceSummaryResponse,
  InvoiceUpdate,
} from "../types";

export interface InvoiceListParams {
  limit?: number;
  offset?: number;
  buyerId?: string;
  status?: string;
  financialYear?: string;
  search?: string;
}

export function useInvoices(
  businessId: string | null,
  params: InvoiceListParams = {},
  enabled = true
) {
  const limit = params.limit ?? 20;
  const offset = params.offset ?? 0;
  const qs = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  if (params.buyerId) qs.set("buyer_id", params.buyerId);
  if (params.status) qs.set("status", params.status);
  if (params.financialYear?.trim()) qs.set("financial_year", params.financialYear.trim());
  if (params.search?.trim()) qs.set("search", params.search.trim());

  return useQuery({
    queryKey: ["invoices", businessId, params],
    queryFn: () =>
      apiRequest<InvoiceListResponse>(
        `/businesses/${businessId}/invoices?${qs.toString()}`
      ),
    enabled: Boolean(businessId) && enabled,
  });
}

export function useInvoice(businessId: string | null, invoiceId: string | undefined) {
  return useQuery({
    queryKey: ["invoice", businessId, invoiceId],
    queryFn: () =>
      apiRequest<InvoiceResponse>(`/businesses/${businessId}/invoices/${invoiceId}`),
    enabled: Boolean(businessId && invoiceId),
  });
}

export function useInvoiceSummary(
  businessId: string | null,
  invoiceId: string | undefined,
  asOf?: string,
  enabled = true
) {
  const qs = asOf ? `?as_of=${encodeURIComponent(asOf)}` : "";
  return useQuery({
    queryKey: ["invoiceSummary", businessId, invoiceId, asOf ?? "today"],
    queryFn: () =>
      apiRequest<InvoiceSummaryResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/summary${qs}`
      ),
    enabled: Boolean(businessId && invoiceId) && enabled,
    placeholderData: keepPreviousData,
  });
}

export function useCreateInvoice(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: InvoiceCreate) =>
      apiRequest<InvoiceResponse>(`/businesses/${businessId}/invoices`, {
        method: "POST",
        body: payload,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["invoices", businessId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useUpdateInvoice(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: InvoiceUpdate) =>
      apiRequest<InvoiceResponse>(`/businesses/${businessId}/invoices/${invoiceId}`, {
        method: "PATCH",
        body: payload,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["invoices", businessId] });
      void qc.invalidateQueries({ queryKey: ["invoice", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useConfirmInvoice(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiRequest<InvoiceResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/confirm`,
        { method: "POST" }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["invoices", businessId] });
      void qc.invalidateQueries({ queryKey: ["invoice", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["invoiceSummary", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useCancelInvoice(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: InvoiceCancelRequest) =>
      apiRequest<InvoiceResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/cancel`,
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

export function useAmendInvoice(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiRequest<InvoiceResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/amend`,
        { method: "POST" }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["invoices", businessId] });
      void qc.invalidateQueries({ queryKey: ["invoice", businessId, invoiceId] });
    },
  });
}
