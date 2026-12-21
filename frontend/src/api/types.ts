import type { components } from "./schema";

export type Schema = components["schemas"];

export type UserRegisterRequest = Schema["RegisterRequest"];
export type UserLoginRequest = Schema["LoginRequest"];
export type TokenResponse = Schema["TokenResponse"];
export type MeResponse = Schema["MeResponse"];
export type MembershipSummary = Schema["MembershipSummary"];

export type BusinessCreate = Schema["BusinessCreate"];
export type BusinessUpdate = Schema["BusinessUpdate"];
export type BusinessResponse = Schema["BusinessResponse"];

export type MemberCreate = Schema["MemberAddRequest"];
export type MemberResponse = Schema["MemberResponse"];

export type BuyerCreate = Schema["BuyerCreate"];
export type BuyerUpdate = Schema["BuyerUpdate"];
export type BuyerResponse = Schema["BuyerResponse"];
export type BuyerListResponse = Schema["BuyerListResponse"];

export type DashboardResponse = Schema["DashboardResponse"];

export type NotificationResponse = Schema["NotificationResponse"];
export type NotificationListResponse = Schema["NotificationListResponse"];

export type InvoiceCreate = Schema["InvoiceCreate"];
export type InvoiceUpdate = Schema["InvoiceUpdate"];
export type InvoiceResponse = Schema["InvoiceResponse"];
export type InvoiceListResponse = Schema["InvoiceListResponse"];
export type InvoiceSummaryResponse = Schema["InvoiceSummaryResponse"];
export type InvoiceLedgerResponse = Schema["InvoiceLedgerResponse"];
export type InvoiceCancelRequest = Schema["InvoiceCancelRequest"];
export type InvoiceImportResponse = Schema["InvoiceImportResponse"];

export type AcceptanceEventCreate = Schema["AcceptanceEventCreate"];
export type AcceptanceEventResponse = Schema["AcceptanceEventResponse"];
export type AcceptanceLinkResponse = Schema["AcceptanceLinkResponse"];
export type PublicAcceptanceView = Schema["PublicAcceptanceView"];

export type DocumentResponse = Schema["DocumentResponse"];
export type EvidenceManifestResponse = Schema["EvidenceManifestResponse"];

export type DisputeCreate = Schema["DisputeCreate"];
export type DisputeUpdate = Schema["DisputeUpdate"];
export type DisputeResolveRequest = Schema["DisputeResolveRequest"];
export type DisputeResponse = Schema["DisputeResponse"];

export type AdjustmentCreate = Schema["AdjustmentCreate"];
export type AdjustmentVoidRequest = Schema["AdjustmentVoidRequest"];
export type AdjustmentResponse = Schema["AdjustmentResponse"];

export type PaymentCreate = Schema["PaymentCreate"];
export type PaymentResponse = Schema["PaymentResponse"];
export type PaymentListResponse = Schema["PaymentListResponse"];
export type PaymentEventCreate = Schema["PaymentEventCreate"];
export type PaymentEventResponse = Schema["PaymentEventResponse"];
export type PaymentAllocationResponse = Schema["PaymentAllocationResponse"];
export type AutoAllocateResponse = Schema["AutoAllocateResponse"];
export type PaymentReceiptResponse = Schema["PaymentReceiptResponse"];

export type Role = "owner" | "staff" | "accountant";
