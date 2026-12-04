// GET /api/hr/grafik/<block> (hrapp/apps/hr/grafik.py): the charts' numbers, counted by the server in the caller's
// scope. A block the person may not see answers 403 — its card is then simply not shown.
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { get, HttpError } from "@/lib/http";

export interface Named { name: string; count: number; other?: boolean }

export interface XodimlarChart {
  asOf: string;
  total: number;
  months: { monthStart: string; headcount: number; joined: number; left: number }[];
  byOffice: Named[];
  byDepartment: Named[];
  byStatus: { key: string; count: number }[];
}

export interface DavomatChart {
  asOf: string;
  since: string;
  days: { date: string; onTime: number; late: number; absent: number }[];
  byDepartment: { name: string; onTime: number; late: number; absent: number }[];
  totals: { onTime: number; late: number; absent: number; latePercent: number | null };
  hasData: boolean;
}

export interface YollashChart {
  asOf: string;
  stages: { name: string; kind: string; count: number }[];
  rejected: number;
  total: number;
  months: { monthStart: string; count: number }[];
  sources: Named[];
  jobs: { title: string; candidates: number; places: number }[];
  openJobs: number;
  openPlaces: number;
  reserve: number;
}

export interface DarslarChart {
  asOf: string;
  byDepartment: { name: string; passed: number; failed: number; inProgress: number; waiting: number; total: number }[];
  totals: { passed: number; failed: number; inProgress: number; waiting: number; total: number };
  averageScore: number | null;
}

export interface IshhaqiChart {
  asOf: string;
  month: string;
  months: { monthStart: string; total: number; count: number; status: "OPEN" | "CLOSED" }[];
  byFilial: { name: string; count: number; total: number }[];
}

interface Blocks { xodimlar: XodimlarChart; davomat: DavomatChart; yollash: YollashChart; darslar: DarslarChart; ishhaqi: IshhaqiChart }

const noRetryOnRefusal = (count: number, error: unknown) => !(error instanceof HttpError && error.status < 500) && count < 2;

export function useGrafik<K extends keyof Blocks>(block: K, params: Record<string, string | number> = {}, enabled = true) {
  return useQuery({
    queryKey: ["grafik", block, params],
    queryFn: () => get<Blocks[K]>(`grafik/${block}`, params),
    placeholderData: keepPreviousData,
    retry: noRetryOnRefusal,
    staleTime: 60_000,
    enabled,
  });
}

/** True when the server said this person may not see the block (the card hides itself). */
export const isRefused = (error: unknown) => error instanceof HttpError && (error.status === 403 || error.status === 404);
