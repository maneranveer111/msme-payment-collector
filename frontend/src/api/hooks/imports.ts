import { useMutation, useQueryClient } from "@tanstack/react-query";

import { apiRequest } from "../client";
import type { InvoiceImportResponse } from "../types";

export async function downloadInvoiceImportTemplate(
  businessId: string
): Promise<Blob> {
  return apiRequest<Blob>(
    `/businesses/${businessId}/invoices/import-template`,
    { responseType: "blob" }
  );
}

export function useImportInvoices(businessId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ file, dryRun }: { file: File; dryRun: boolean }) => {
      const formData = new FormData();
      formData.append("file", file);
      return apiRequest<InvoiceImportResponse>(
        `/businesses/${businessId}/invoices/import?dry_run=${String(dryRun)}`,
        { method: "POST", formData }
      );
    },
    onSuccess: (res) => {
      if (!res.dry_run) {
        void qc.invalidateQueries({ queryKey: ["invoices", businessId] });
      }
    },
  });
}
