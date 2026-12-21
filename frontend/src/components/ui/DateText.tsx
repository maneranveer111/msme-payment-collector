import { formatDate, formatDateTime } from "../../lib/format";

export function DateText({
  value,
  withTime = false,
  className,
}: {
  value: string | null | undefined;
  withTime?: boolean;
  className?: string;
}) {
  const formatted = withTime ? formatDateTime(value) : formatDate(value);
  return <span className={className}>{formatted || "—"}</span>;
}
