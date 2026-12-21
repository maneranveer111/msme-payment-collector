/**
 * Pure string-based formatting helpers.
 * Never converts money strings to JS floats or uses parseFloat/Number for arithmetic.
 */

export function formatMoney(raw: string | null | undefined): string {
  if (raw === null || raw === undefined) return "";
  const trimmed = raw.trim();
  if (!/^-?\d+(?:\.\d+)?$/.test(trimmed)) {
    return raw;
  }

  const isNeg = trimmed.startsWith("-");
  const unsigned = isNeg ? trimmed.slice(1) : trimmed;
  const [intRaw = "0", decRaw = ""] = unsigned.split(".");
  const intClean = intRaw.replace(/^0+(?=\d)/, "") || "0";
  const decPart = decRaw.length <= 2 ? decRaw.padEnd(2, "0") : decRaw.slice(0, 2);

  let grouped = intClean;
  if (intClean.length > 3) {
    const last3 = intClean.slice(-3);
    let rest = intClean.slice(0, -3);
    const groups: string[] = [];
    while (rest.length > 2) {
      groups.unshift(rest.slice(-2));
      rest = rest.slice(0, -2);
    }
    if (rest.length > 0) {
      groups.unshift(rest);
    }
    grouped = `${groups.join(",")},${last3}`;
  }

  return `${isNeg ? "-" : ""}₹${grouped}.${decPart}`;
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const datePart = iso.trim().slice(0, 10);
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(datePart);
  if (!match) return iso;
  const [, yyyy, mm, dd] = match;
  return `${dd}/${mm}/${yyyy}`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const yyyy = String(d.getFullYear());
  const hh = String(d.getHours()).padStart(2, "0");
  const min = String(d.getMinutes()).padStart(2, "0");
  return `${dd}/${mm}/${yyyy} ${hh}:${min}`;
}

export function formatPercent(raw: string | null | undefined): string {
  if (raw === null || raw === undefined) return "";
  const trimmed = raw.trim();
  if (!/^-?\d+(?:\.\d+)?$/.test(trimmed)) {
    return raw;
  }
  return `${trimmed}%`;
}
