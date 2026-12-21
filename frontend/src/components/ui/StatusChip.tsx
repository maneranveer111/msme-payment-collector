import clsx from "clsx";

const TONE_CLASSES: Record<string, string> = {
  green: "bg-emerald-100 text-emerald-800 border-emerald-200",
  red: "bg-red-100 text-red-800 border-red-200",
  amber: "bg-amber-100 text-amber-800 border-amber-200",
  orange: "bg-orange-100 text-orange-800 border-orange-200",
  blue: "bg-blue-100 text-blue-800 border-blue-200",
  slate: "bg-slate-100 text-slate-700 border-slate-200",
};

export type ChipTone = "green" | "red" | "amber" | "orange" | "blue" | "slate";

export function StatusChip({
  label,
  tone = "slate",
  className,
}: {
  label: string;
  tone?: ChipTone;
  className?: string;
}) {
  return (
    <span
      className={clsx(
        "inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap",
        TONE_CLASSES[tone] ?? TONE_CLASSES.slate,
        className
      )}
    >
      {label}
    </span>
  );
}
