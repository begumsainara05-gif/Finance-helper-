import { describe, expect, it } from "vitest";
import { DEFAULT_PRACTICE_MONTH, PRACTICE_MONTHS, reportingMonthKey } from "../../src/utils/practiceMonths";

describe("practice reporting months", () => {
  it("provides all twelve months in calendar order and defaults to the current 2026 month", () => {
    expect(PRACTICE_MONTHS).toHaveLength(12);
    expect(PRACTICE_MONTHS[0]).toEqual({ value: "2026-01", label: "January 2026" });
    expect(PRACTICE_MONTHS[11]).toEqual({ value: "2026-12", label: "December 2026" });
    expect(DEFAULT_PRACTICE_MONTH).toBe("2026-12");
  });

  it("uses India reporting time at month boundaries and rejects invalid dates", () => {
    expect(reportingMonthKey("2026-11-30T18:29:59.000Z")).toBe("2026-11");
    expect(reportingMonthKey("2026-11-30T18:30:00.000Z")).toBe("2026-12");
    expect(reportingMonthKey("not-a-date")).toBe("");
  });
});
