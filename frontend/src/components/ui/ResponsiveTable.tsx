import type { ReactNode } from "react";

export interface ColumnDef<T> {
  key: string;
  header: string;
  render: (row: T) => ReactNode;
  className?: string;
}

export function ResponsiveTable<T>({
  rows,
  columns,
  getKey,
  renderMobileCard,
}: {
  rows: T[];
  columns: ColumnDef<T>[];
  getKey: (row: T) => string;
  renderMobileCard: (row: T) => ReactNode;
}) {
  return (
    <>
      <div className="hidden md:block overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-600">
            <tr>
              {columns.map((c) => (
                <th key={c.key} className={`px-4 py-3 ${c.className ?? ""}`}>
                  {c.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((r) => (
              <tr key={getKey(r)}>
                {columns.map((c) => (
                  <td key={c.key} className={`px-4 py-3 ${c.className ?? ""}`}>
                    {c.render(r)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="md:hidden divide-y divide-slate-200">
        {rows.map((r) => (
          <div key={getKey(r)} className="p-3.5">
            {renderMobileCard(r)}
          </div>
        ))}
      </div>
    </>
  );
}
