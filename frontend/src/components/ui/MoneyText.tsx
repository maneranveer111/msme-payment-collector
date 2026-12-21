import { formatMoney } from "../../lib/format";

export function MoneyText({
  value,
  className,
}: {
  value: string | null | undefined;
  className?: string;
}) {
  return <span className={className}>{formatMoney(value) || "—"}</span>;
}
