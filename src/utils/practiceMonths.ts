const indiaDateParts = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Kolkata",
  year: "numeric",
  month: "2-digit"
}).formatToParts(new Date());

const currentYear = Number(indiaDateParts.find(part => part.type === "year")?.value);
const currentMonth = indiaDateParts.find(part => part.type === "month")?.value ?? "01";

export const DEFAULT_PRACTICE_MONTH = `${currentYear}-${currentMonth}`;

// Keep a rolling four-year window: two years of history, the current year,
// and the following year. This avoids a permanently hardcoded 2026 selector.
const firstYear = currentYear - 2;
const monthCount = 48;

export const PRACTICE_MONTHS = Array.from({ length: monthCount }, (_, index) => {
  const date = new Date(Date.UTC(firstYear, index, 1));
  return {
    value: `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, "0")}`,
    label: new Intl.DateTimeFormat("en-IN", {
      month: "long",
      year: "numeric",
      timeZone: "UTC"
    }).format(date)
  };
});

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
