import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiRequest } from "../client";
import type {
  BankAccountCreate,
  BankAccountResponse,
  BankAccountUpdate,
  PaymentResponse,
  StatementDecisionResponse,
  StatementPreviewResponse,
  StatementRowListResponse,
  StatementUploadResponse,
} from "../types";

export function useBankAccounts(
  businessId: string | null,
  includeArchived = false,
  enabled = true
) {
  return useQuery({
    queryKey: ["bankAccounts", businessId, { includeArchived }],
    queryFn: () =>
      apiRequest<BankAccountResponse[]>(
        `/businesses/${businessId}/bank-accounts?include_archived=${String(includeArchived)}`
      ),
    enabled: Boolean(businessId) && enabled,
  });
}

export function useCreateBankAccount(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: BankAccountCreate) =>
      apiRequest<BankAccountResponse>(`/businesses/${businessId}/bank-accounts`, {
        method: "POST",
        body: payload,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["bankAccounts", businessId] });
    },
  });
}

export function useUpdateBankAccount(businessId: string | null, accountId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: BankAccountUpdate) =>
      apiRequest<BankAccountResponse>(
        `/businesses/${businessId}/bank-accounts/${accountId}`,
        { method: "PATCH", body: payload }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["bankAccounts", businessId] });
    },
  });
}

export function useArchiveBankAccount(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (accountId: string) =>
      apiRequest<void>(`/businesses/${businessId}/bank-accounts/${accountId}`, {
        method: "DELETE",
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["bankAccounts", businessId] });
    },
  });
}

export function useStatements(businessId: string | null, enabled = true) {
  return useQuery({
    queryKey: ["statements", businessId],
    queryFn: () =>
      apiRequest<StatementUploadResponse[]>(`/businesses/${businessId}/statements`),
    enabled: Boolean(businessId) && enabled,
  });
}

export function usePreviewStatement(businessId: string | null) {
  return useMutation({
    mutationFn: (file: File) => {
      const formData = new FormData();
      formData.append("file", file);
      return apiRequest<StatementPreviewResponse>(
        `/businesses/${businessId}/statements/preview`,
        { method: "POST", formData }
      );
    },
  });
}

export function useImportStatement(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ file, bankAccountId }: { file: File; bankAccountId: string }) => {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("bank_account_id", bankAccountId);
      return apiRequest<StatementUploadResponse>(
        `/businesses/${businessId}/statements/import`,
        { method: "POST", formData }
      );
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["statements", businessId] });
    },
  });
}

export interface StatementRowsParams {
  direction?: string;
  state?: string;
  search?: string;
  limit?: number;
  offset?: number;
}

export function useStatementRows(
  businessId: string | null,
  uploadId: string | undefined,
  params: StatementRowsParams = {},
  enabled = true
) {
  const limit = params.limit ?? 20;
  const offset = params.offset ?? 0;
  const qs = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  if (params.direction) qs.set("direction", params.direction);
  if (params.state) qs.set("state", params.state);
  if (params.search?.trim()) qs.set("search", params.search.trim());

  return useQuery({
    queryKey: ["statementRows", businessId, uploadId, params],
    queryFn: () =>
      apiRequest<StatementRowListResponse>(
        `/businesses/${businessId}/statements/${uploadId}/rows?${qs.toString()}`
      ),
    enabled: Boolean(businessId && uploadId) && enabled,
  });
}

export function useMatchStatementRow(businessId: string | null, uploadId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      rowId,
      paymentId,
      note,
    }: {
      rowId: string;
      paymentId: string;
      note?: string | null;
    }) =>
      apiRequest<StatementDecisionResponse>(
        `/businesses/${businessId}/statement-rows/${rowId}/match`,
        { method: "POST", body: { payment_id: paymentId, note: note ?? null } }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["statementRows", businessId, uploadId] });
      void qc.invalidateQueries({ queryKey: ["payments", businessId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useCreatePaymentFromRow(businessId: string | null, uploadId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      rowId,
      buyerId,
      mode,
      allocate,
    }: {
      rowId: string;
      buyerId: string;
      mode: "cash" | "cheque" | "upi" | "neft_rtgs" | "other" | null;
      allocate: "none" | "auto";
    }) =>
      apiRequest<PaymentResponse>(
        `/businesses/${businessId}/statement-rows/${rowId}/create-payment`,
        {
          method: "POST",
          body: { buyer_id: buyerId, mode, allocate },
        }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["statementRows", businessId, uploadId] });
      void qc.invalidateQueries({ queryKey: ["payments", businessId] });
      void qc.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
  });
}

export function useIgnoreStatementRow(businessId: string | null, uploadId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ rowId, reason }: { rowId: string; reason: string }) =>
      apiRequest<StatementDecisionResponse>(
        `/businesses/${businessId}/statement-rows/${rowId}/ignore`,
        { method: "POST", body: { reason } }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["statementRows", businessId, uploadId] });
    },
  });
}

export function useUnignoreStatementRow(businessId: string | null, uploadId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (rowId: string) =>
      apiRequest<StatementDecisionResponse>(
        `/businesses/${businessId}/statement-rows/${rowId}/unignore`,
        { method: "POST" }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["statementRows", businessId, uploadId] });
    },
  });
}

export function usePurgeStatementFile(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ uploadId, reason }: { uploadId: string; reason: string }) =>
      apiRequest<void>(`/businesses/${businessId}/statements/${uploadId}/file`, {
        method: "DELETE",
        body: { reason },
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["statements", businessId] });
    },
  });
}

export function useRedactUnmatchedRows(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (uploadId: string) =>
      apiRequest<{ redacted_count: number }>(
        `/businesses/${businessId}/statements/${uploadId}/redact-unmatched`,
        { method: "POST" }
      ),
    onSuccess: (_data, uploadId) => {
      void qc.invalidateQueries({ queryKey: ["statementRows", businessId, uploadId] });
    },
  });
}
