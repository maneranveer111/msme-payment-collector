import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { apiRequest } from "../client";
import type { InvoiceLedgerResponse } from "../types";

export function useInvoiceLedger(
  businessId: string | null,
  invoiceId: string | undefined,
  asOf?: string,
  enabled = true
) {
  const qs = asOf ? `?as_of=${encodeURIComponent(asOf)}` : "";
  return useQuery({
    queryKey: ["invoiceLedger", businessId, invoiceId, asOf ?? "today"],
    queryFn: () =>
      apiRequest<InvoiceLedgerResponse>(
        `/businesses/${businessId}/invoices/${invoiceId}/ledger${qs}`
      ),
    enabled: Boolean(businessId && invoiceId) && enabled,
    placeholderData: keepPreviousData,
  });
}
