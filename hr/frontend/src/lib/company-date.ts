// The company's day: what /api/hr/me says today is on the company's clock (a browser elsewhere may be on another day).
import { format } from "date-fns";
import { useSession } from "@/lib/session";

/** Today as yyyy-MM-dd on the company's clock (the browser's own date until the server has answered). */
export const companyToday = (): string => useSession.getState().me?.today ?? format(new Date(), "yyyy-MM-dd");

/** The company's current month: its first and last day. */
export function currentMonthRange(today: string = companyToday()): { from: string; to: string } {
  const [year = 1970, month = 1] = today.split("-").map(Number);
  const last = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const mm = String(month).padStart(2, "0");
  return { from: `${year}-${mm}-01`, to: `${year}-${mm}-${String(last).padStart(2, "0")}` };
}
