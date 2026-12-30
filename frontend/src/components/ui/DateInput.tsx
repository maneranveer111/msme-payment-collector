import {
  useEffect,
  useId,
  useRef,
  useState,
  type ChangeEvent,
  type InputHTMLAttributes,
  type KeyboardEvent,
} from "react";
import { useTranslation } from "react-i18next";

export interface DateInputProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, "type" | "value" | "onChange"> {
  value: string;
  onChange: (value: string) => void;
}

const ISO_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

export function isValidIsoDate(val: string): boolean {
  const match = ISO_DATE_RE.exec(val);
  if (!match) return false;
  const year = parseInt(match[1]!, 10);
  const month = parseInt(match[2]!, 10);
  const day = parseInt(match[3]!, 10);
  if (year < 2000 || year > 2100 || month < 1 || month > 12 || day < 1 || day > 31) {
    return false;
  }
  const dt = new Date(Date.UTC(year, month - 1, day));
  return (
    dt.getUTCFullYear() === year &&
    dt.getUTCMonth() === month - 1 &&
    dt.getUTCDate() === day
  );
}

export function DateInput({
  value,
  onChange,
  onBlur,
  onKeyDown,
  "aria-describedby": ariaDescribedBy,
  ...rest
}: DateInputProps) {
  const { t } = useTranslation();
  const hintId = useId();
  const [draft, setDraft] = useState(value);
  const [showHint, setShowHint] = useState(false);

  const lastCommittedRef = useRef(value);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastKeyDownAtRef = useRef<number>(0);

  const clearTimer = () => {
    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  };

  useEffect(() => {
    lastCommittedRef.current = value;
    setDraft(value);
    setShowHint(false);
    clearTimer();
  }, [value]);

  useEffect(() => clearTimer, []);

  const commitIfValid = (candidate: string): boolean => {
    if (!isValidIsoDate(candidate)) {
      return false;
    }
    setShowHint(false);
    if (candidate !== lastCommittedRef.current) {
      lastCommittedRef.current = candidate;
      onChange(candidate);
    }
    return true;
  };

  const handleChange = (e: ChangeEvent<HTMLInputElement>) => {
    const next = e.target.value;
    setDraft(next);
    clearTimer();

    if (!isValidIsoDate(next)) {
      return;
    }

    setShowHint(false);
    const recentlyTyped = Date.now() - lastKeyDownAtRef.current < 150;
    const delay = recentlyTyped ? 600 : 150;
    timerRef.current = setTimeout(() => {
      timerRef.current = null;
      commitIfValid(next);
    }, delay);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      clearTimer();
      if (!commitIfValid(draft)) {
        setShowHint(true);
      }
    } else if (e.key !== "Tab" && e.key !== "Shift") {
      lastKeyDownAtRef.current = Date.now();
    }
    onKeyDown?.(e);
  };

  const handleBlur = (e: React.FocusEvent<HTMLInputElement>) => {
    clearTimer();
    if (!commitIfValid(draft)) {
      setDraft(lastCommittedRef.current);
      setShowHint(true);
    }
    onBlur?.(e);
  };

  const describedBy = showHint
    ? [ariaDescribedBy, hintId].filter(Boolean).join(" ")
    : ariaDescribedBy;

  return (
    <div className="inline-flex flex-col">
      <input
        {...rest}
        type="date"
        value={draft}
        onChange={handleChange}
        onKeyDown={handleKeyDown}
        onBlur={handleBlur}
        aria-invalid={showHint ? true : undefined}
        aria-describedby={describedBy || undefined}
      />
      {showHint && (
        <p
          id={hintId}
          role="status"
          aria-live="polite"
          className="mt-1 text-xs text-amber-700"
        >
          {t("common.enterCompleteDate")}
        </p>
      )}
    </div>
  );
}
