import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiRequest } from "../client";
import type { DocumentResponse, EvidenceManifestResponse } from "../types";

export function useInvoiceDocuments(
  businessId: string | null,
  invoiceId: string | undefined,
  includeDeleted = false,
  enabled = true
) {
  return useQuery({
    queryKey: ["documents", businessId, invoiceId, { includeDeleted }],
    queryFn: () =>
      apiRequest<DocumentResponse[]>(
        `/businesses/${businessId}/invoices/${invoiceId}/documents?include_deleted=${String(includeDeleted)}`
      ),
    enabled: Boolean(businessId && invoiceId) && enabled,
  });
}

export function useEvidenceManifest(
  businessId: string | null,
  invoiceId: string | undefined,
  enabled = true
) {
  return useQuery({
    queryKey: ["evidenceManifest", businessId, invoiceId],
    queryFn: () =>
      apiRequest<EvidenceManifestResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/evidence-manifest`
      ),
    enabled: Boolean(businessId && invoiceId) && enabled,
  });
}

export function useUploadDocument(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ file, kind }: { file: File; kind: string }) => {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("kind", kind);
      return apiRequest<DocumentResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/documents`,
        { method: "POST", formData }
      );
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["documents", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["evidenceManifest", businessId, invoiceId] });
    },
  });
}

export function useDeleteDocument(businessId: string | null, invoiceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ docId, reason }: { docId: string; reason: string }) =>
      apiRequest<void>(`/businesses/${businessId}/documents/${docId}`, {
        method: "DELETE",
        body: { reason },
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["documents", businessId, invoiceId] });
      void qc.invalidateQueries({ queryKey: ["evidenceManifest", businessId, invoiceId] });
    },
  });
}

export async function downloadDocumentBlob(
  businessId: string,
  docId: string
): Promise<Blob> {
  return apiRequest<Blob>(
    `/businesses/${businessId}/documents/${docId}/download`,
    { responseType: "blob" }
  );
}
