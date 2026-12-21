import type { ReactNode } from "react";

export function EmptyState({
  message,
  action,
}: {
  message: string;
  action?: ReactNode;
}) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-8 text-center space-y-3">
      <p className="text-sm text-slate-600">{message}</p>
      {action}
    </div>
  );
}
