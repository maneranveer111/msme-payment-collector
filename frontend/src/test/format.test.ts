import { describe, expect, it } from "vitest";

import { formatDate, formatDateTime, formatMoney, formatPercent } from "../lib/format";

describe("formatMoney", () => {
  it("formats Indian grouping for standard and large numbers", () => {
    expect(formatMoney("100000.00")).toBe("₹1,00,000.00");
    expect(formatMoney("103149.41")).toBe("₹1,03,149.41");
    expect(formatMoney("123456789.50")).toBe("₹12,34,56,789.50");
  });

  it("handles zero, negative, small, and invalid inputs", () => {
    expect(formatMoney("0.00")).toBe("₹0.00");
    expect(formatMoney("-25000.5")).toBe("-₹25,000.50");
    expect(formatMoney("0.05")).toBe("₹0.05");
    expect(formatMoney("not-a-number")).toBe("not-a-number");
    expect(formatMoney("")).toBe("");
  });
});

describe("formatDate", () => {
  it("formats ISO dates as DD/MM/YYYY including month ends", () => {
    expect(formatDate("2026-08-01")).toBe("01/08/2026");
    expect(formatDate("2026-02-28")).toBe("28/02/2026");
    expect(formatDate("2028-02-29")).toBe("29/02/2028");
    expect(formatDate("2026-12-31T10:15:00Z")).toBe("31/12/2026");
    expect(formatDate("bad-date")).toBe("bad-date");
  });
});

describe("formatDateTime & formatPercent", () => {
  it("formats datetimes and percentages", () => {
    expect(formatDateTime("2026-12-20T10:30:00Z")).toMatch(/^\d{2}\/\d{2}\/\d{4} \d{2}:\d{2}$/);
    expect(formatPercent("18.75")).toBe("18.75%");
    expect(formatPercent("bad")).toBe("bad");
  });
});
