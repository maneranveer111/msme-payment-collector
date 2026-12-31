import type { TFunction } from "i18next";

export type EnumGroup =
  | "invoiceStatus"
  | "paymentState"
  | "paymentEventKind"
  | "paymentMode"
  | "paymentVerification"
  | "eligibilityResult"
  | "acceptanceEventKind"
  | "acceptanceSource"
  | "disputeSource"
  | "disputeStatus"
  | "disputeResolution"
  | "promiseStatus"
  | "promiseSource"
  | "adjustmentKind"
  | "documentKind"
  | "claimStatus"
  | "claimEventKind"
  | "reminderEventKind"
  | "limitationStatus"
  | "statementRowState"
  | "reminderStep"
  | "reminderStatus"
  | "ledgerKind"
  | "periodType";

export function translateEnum(
  t: TFunction,
  group: EnumGroup,
  value: string | null | undefined
): string {
  if (!value) return "—";
  return t(`enums.${group}.${value}`, { defaultValue: value });
}
