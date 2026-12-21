import clsx from "clsx";

export interface TabItem {
  key: string;
  label: string;
}

export function Tabs({
  tabs,
  activeKey,
  onChange,
}: {
  tabs: TabItem[];
  activeKey: string;
  onChange: (key: string) => void;
}) {
  return (
    <div
      className="flex flex-wrap gap-2 border-b border-slate-200 pb-2"
      role="tablist"
    >
      {tabs.map((tab) => (
        <button
          key={tab.key}
          type="button"
          role="tab"
          aria-selected={activeKey === tab.key}
          onClick={() => onChange(tab.key)}
          className={clsx(
            "min-h-11 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors",
            activeKey === tab.key
              ? "bg-blue-700 text-white"
              : "bg-white text-slate-700 border border-slate-200 hover:bg-slate-50"
          )}
        >
          {tab.label}
        </button>
      ))}
    </div>
  );
}
