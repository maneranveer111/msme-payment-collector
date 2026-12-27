import type { TFunction } from "i18next";

export type EnumGroup =
  | "invoiceStatus"
  | "paymentState"
  | "paymentVerification"
  | "reminderStep"
  | "reminderStatus"
  | "claimStatus"
  | "statementRowState"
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
