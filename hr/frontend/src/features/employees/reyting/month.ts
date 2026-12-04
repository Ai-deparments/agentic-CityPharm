// The month the rating opens on (the company's, from /api/hr/me) and the arrows' steps (YYYY-MM strings).
import { companyToday } from "@/lib/company-date";

export function currentMonth(): string {
  return companyToday().slice(0, 7);
}

export function shiftMonth(month: string, by: number): string {
  const [y = 1970, m = 1] = month.split("-").map(Number);
  const d = new Date(Date.UTC(y, m - 1 + by, 1));
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
}
