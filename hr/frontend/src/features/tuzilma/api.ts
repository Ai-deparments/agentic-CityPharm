// The org chart canvas' calls (/api/hr/tuzilma…, hrapp/apps/hr/tuzilma). The server reads departments and people from
// the HR tables every time; the drawing (positions, own blocks, arrows, colours, formulas) is one shared row.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, post } from "@/lib/http";

export type ColorName = "none" | "green" | "blue" | "violet" | "orange" | "teal" | "yellow" | "gray";
export type BlockKind = "note" | "vacancy" | "frame";

export interface Pos { x: number; y: number }

export interface Person {
  id: number;
  ref: string;
  name: string;
  jobTitle: string;
  departmentId: number | null;
  officeId: number | null;
  office: string;
  managerId: number | null;
  status: "ACTIVE" | "ONBOARDING" | "PROBATION" | "ON_LEAVE" | "OFFBOARDING" | "INACTIVE";
  avatarUrl: string;
  avatarTint: "green" | "blue" | "violet" | "orange" | "teal" | "yellow";
  joinDate: string | null;
}

export interface FormulaValue {
  key: string;
  label: string;
  money: boolean;
  value: number | null;
  error: string;
  hidden?: boolean;
}

export interface DepartmentInfo {
  id: number | null;
  key: string;
  name: string;
  headId: number | null;
  stats: Record<string, number | null>;
  formulas: FormulaValue[];
}

export interface Block {
  id: string;
  kind: BlockKind;
  text: string;
  color: ColorName;
  x: number;
  y: number;
  w?: number;
  h?: number;
  count?: number;
  departmentId?: number | null;
}

export interface CanvasEdge { id: string; source: string; target: string; label: string; color: ColorName }
export interface FormulaDef { key: string; label: string; expr: string; money: boolean }

export interface Tuzilma {
  company: string;
  offices: { id: number; name: string }[];
  departments: DepartmentInfo[];
  people: Person[];
  total: { stats: Record<string, number | null>; formulas: FormulaValue[] };
  canvas: {
    version: number;
    layout: Record<string, Pos>;
    blocks: Block[];
    edges: CanvasEdge[];
    colors: Record<string, ColorName>;
    formulas: FormulaDef[];
    updatedAt: string | null;
  };
  fields: string[];
  can: { edit: boolean; payroll: boolean; import: boolean };
  odoo: { configured: boolean };
}

export interface SavePatch {
  layout?: Record<string, Pos>;
  blocks?: Block[];
  edges?: CanvasEdge[];
  colors?: Record<string, ColorName>;
  formulas?: FormulaDef[];
}

export interface ImportPlan {
  departments: { create: number; update: number; same: number };
  offices: { create: number; same: number };
  job_titles: { create: number; same: number };
  employees: { create: number; update: number; same: number; link_by_name: number; archived_skipped: number; archived_in_hr: number };
  managers: { set: number; outside: number };
  in_odoo: { departments: number; employees: number; active_employees: number; with_manager: number };
  in_hr_before: { employees?: number; departments?: number; offices?: number; linked?: number };
  applied: boolean;
  backup: string;
}

export const TUZILMA_KEY = ["hr", "tuzilma"] as const;

export function useTuzilma() {
  return useQuery({ queryKey: TUZILMA_KEY, queryFn: () => get<Tuzilma>("tuzilma"), staleTime: 30_000 });
}

export function saveCanvas(version: number, patch: SavePatch) {
  return post<{ version: number; saved?: string[] }>("tuzilma/save", { version, ...patch });
}

export function checkFormula(expr: string) {
  return post<{ ok: boolean; error?: string; reads?: string[] }>("tuzilma/formula-check", { expr });
}

export function useOdooImport() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (apply: boolean) => post<ImportPlan>("tuzilma/import", { apply }),
    onSuccess: (plan) => {
      if (plan.applied) void client.invalidateQueries();
    },
  });
}
