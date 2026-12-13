export const DEFAULT_PRACTICE_MONTH = "2026-12";

export const PRACTICE_MONTHS = Array.from({ length: 12 }, (_, index) => ({
  value: `2026-${String(index + 1).padStart(2, "0")}`,
  label: new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric", timeZone: "UTC" })
    .format(new Date(Date.UTC(2026, index, 1)))
}));

export function reportingMonthKey(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit"
  }).formatToParts(date);
  const year = parts.find(part => part.type === "year")?.value;
  const month = parts.find(part => part.type === "month")?.value;
  return year && month ? `${year}-${month}` : "";
}
