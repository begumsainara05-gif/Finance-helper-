import { describe, expect, it } from "vitest";
import { DEFAULT_PRACTICE_MONTH, PRACTICE_MONTHS, reportingMonthKey } from "../../src/utils/practiceMonths";

describe("practice reporting months", () => {
  it("provides a rolling four-year calendar and defaults to the current India reporting month", () => {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit"
    }).formatToParts(new Date());
    const currentYear = Number(parts.find(part => part.type === "year")?.value);
    const currentMonth = parts.find(part => part.type === "month")?.value;
    expect(PRACTICE_MONTHS).toHaveLength(48);
    expect(PRACTICE_MONTHS[0]).toEqual({
      value: `${currentYear - 2}-01`,
      label: new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric", timeZone: "UTC" })
        .format(new Date(Date.UTC(currentYear - 2, 0, 1)))
    });
    expect(PRACTICE_MONTHS[47].value).toBe(`${currentYear + 1}-12`);
    expect(PRACTICE_MONTHS.some(month => month.value === DEFAULT_PRACTICE_MONTH)).toBe(true);
    expect(DEFAULT_PRACTICE_MONTH).toBe(`${currentYear}-${currentMonth}`);
  });

  it("uses India reporting time at month boundaries and rejects invalid dates", () => {
    expect(reportingMonthKey("2026-11-30T18:29:59.000Z")).toBe("2026-11");
    expect(reportingMonthKey("2026-11-30T18:30:00.000Z")).toBe("2026-12");
    expect(reportingMonthKey("not-a-date")).toBe("");
  });
});
