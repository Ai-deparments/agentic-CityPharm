// Typed async services for the Home dashboard: /api/hr/home/<block> (hrapp/apps/hr/core_views.py).
// The server sends the numbers; where a tile links and how a segment is coloured stays here with the rest of the UI.
import { get } from "@/lib/http";
import type { Employee } from "@/data/people";
import { tintFor } from "@/components/ui/avatar";
import { HEADCOUNT_SEED, KPI_SEED } from "../data/seed";
import type {
  HeadcountPeriod,
  HeadcountSegment,
  HeadcountSegmentKey,
  HeadcountSummary,
  HomeEmployee,
  HomeEmployeeFilters,
  KpiStat,
  PerformancePoint,
  PerformanceRange,
} from "../data/types";

type KpiWire = Pick<KpiStat, "id" | "value" | "deltaPercent" | "trend" | "sentiment">;

export async function getKpis(): Promise<KpiStat[]> {
  const { items } = await get<{ items: KpiWire[] }>("home/kpis");
  return items.map((kpi) => ({ ...kpi, href: KPI_SEED.find((seed) => seed.id === kpi.id)?.href ?? "/employees" }));
}

export async function getTeamPerformance(range: PerformanceRange): Promise<PerformancePoint[]> {
  return (await get<{ items: PerformancePoint[] }>("home/performance", { range })).items;
}

export async function getHeadcount(period: HeadcountPeriod): Promise<HeadcountSummary> {
  const body = await get<{ period: HeadcountPeriod; total: number; segments: { segment: HeadcountSegmentKey; value: number }[] }>("home/headcount", { period });
  const look = (segment: HeadcountSegmentKey) => HEADCOUNT_SEED.find((seed) => seed.segment === segment);
  const segments: HeadcountSegment[] = body.segments.map(({ segment, value }) => ({
    id: `hc-${body.period}-${segment}`,
    period: body.period,
    segment,
    value,
    color: look(segment)?.color ?? "",
    href: look(segment)?.href ?? "/employees",
  }));
  return { period: body.period, total: body.total, segments };
}

/** "Gulnora Tursunova" → "@Gulnoratursunova" (the reference prints the manager as a handle). */
export const managerHandle = (managerName: string | null | undefined): string => {
  if (!managerName) return "-";
  const compact = managerName.replace(/\s+/g, "");
  return `@${compact.charAt(0).toUpperCase()}${compact.slice(1).toLowerCase()}`;
};

/** A person as /api/hr/home/employees and the reports send them: work data only (nothing personal). */
export interface PersonWire {
  id: number;
  legacyId: string | null;
  name: string;
  email: string;
  jobTitle: string;
  department: string;
  office: string;
  status: Employee["status"];
  employmentType: Employee["employmentType"];
  managerId: number | null;
  managerName: string | null;
  joinDate: string | null;
}

const toHomeEmployee = (row: PersonWire): HomeEmployee => ({
  id: String(row.id),
  employeeNo: row.legacyId ?? String(row.id),
  name: row.name,
  email: row.email,
  jobTitle: row.jobTitle,
  department: row.department,
  office: row.office,
  status: row.status,
  employmentType: row.employmentType,
  managerId: row.managerId === null ? null : String(row.managerId),
  joinDate: row.joinDate ?? "",
  avatarTint: tintFor(row.name),
  managerHandle: managerHandle(row.managerName),
});

export async function listHomeEmployees(filters: HomeEmployeeFilters): Promise<HomeEmployee[]> {
  const { items } = await get<{ items: PersonWire[] }>("home/employees");
  const query = filters.query.trim().toLowerCase();
  return items
    .filter((employee) => {
      if (filters.office && employee.office !== filters.office) return false;
      if (filters.jobTitle && employee.jobTitle !== filters.jobTitle) return false;
      if (filters.status && employee.status !== filters.status) return false;
      if (!query) return true;
      return [employee.name, employee.email, employee.jobTitle, employee.department].some((field) => field.toLowerCase().includes(query));
    })
    .map(toHomeEmployee);
}
