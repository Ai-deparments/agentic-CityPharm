// GET /api/hr/bosh (hrapp/apps/hr/bosh.py): the Home page as an HR lead's desk — which quick actions this person has,
// the first steps of an empty company, what needs a person today, the month's payroll (only with a payroll right) and
// the people in short. The server counts everything in the caller's scope; the page only lays it out.
import { useQuery } from "@tanstack/react-query";
import { get } from "@/lib/http";
import type { Named } from "@/features/grafik/api";

export interface BoshCan {
  addEmployee: boolean;
  addDepartment: boolean;
  settings: boolean;
  openJob: boolean;
  attendance: boolean;
  attendanceEdit: boolean;
  timeOff: boolean;
  recruitment: boolean;
  payroll: boolean;
  payrollExcel: boolean;
  payrollEdit: boolean;
  payrollRules: boolean;
}

export type SetupKey = "employees" | "departments" | "offices" | "payroll";

export interface SetupStep {
  key: SetupKey;
  done: boolean;
  count: number;
  points?: number;
  allowed: boolean;
  /** employees only: the Odoo import is usable (its key is set); without it there is no import to offer. */
  odoo?: boolean;
}

export interface BoshSetup {
  steps: SetupStep[];
  done: number;
  total: number;
  complete: boolean;
}

export type TodayKey = "late" | "absent" | "corrections" | "timeOff" | "closeMonth" | "probation" | "candidates" | "birthdays";

export interface TodayRow {
  key: TodayKey;
  tone: "bad" | "warn" | "info" | "good";
  href: string;
  count: number;
  people: { id: number | null; name: string; note: string }[];
  month?: string;
}

export interface MonthLabel { uz: string; ru: string }

export interface BoshMoney {
  month: string;
  label: MonthLabel;
  status: "OPEN" | "CLOSED";
  count: number;
  qolga: number;
  karta: number;
  naqd: number;
  oklad: number;
  ushlanma: number;
  bonus: number;
  kpi: number;
  fines: { sum: number; count: number };
  advances: { issued: number; issuedCount: number; balance: number; openCount: number };
  prev: { month: string; label: MonthLabel; status: "OPEN" | "CLOSED"; qolga: number; count: number } | null;
  deltaPercent: number | null;
}

export interface BoshPeople {
  total: number;
  joined: number;
  left: number;
  monthStartTotal: number;
  deltaPercent: number | null;
  onProbation: number;
  onLeave: number;
  onboarding: number;
  offboarding: number;
  byDepartment: Named[];
  months: { monthStart: string; headcount: number }[];
}

export interface Bosh {
  asOf: string;
  scope: "ALL" | "TEAM" | "SELF";
  can: BoshCan;
  setup: BoshSetup | null;
  today: TodayRow[];
  money: BoshMoney | null;
  people: BoshPeople;
}

export const boshKey = ["bosh"] as const;

export const useBosh = () => useQuery({ queryKey: boshKey, queryFn: () => get<Bosh>("bosh"), staleTime: 30_000 });

/** The month's sheet as .xlsx — the same export the payroll sheet's button makes (the server checks the right). */
export const sheetExcelUrl = (month: string, lang: string) => `/api/hr/payroll/sheet/export?${new URLSearchParams({ month, lang })}`;
