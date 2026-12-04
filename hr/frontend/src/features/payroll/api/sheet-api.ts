// The month's payroll sheet (owner 20.11): /api/hr/payroll/sheet* (hrapp/apps/hr/payroll/views_sheet.py).
// Every figure is computed on the server (sheet.compute); the page only shows and filters through the API, so the
// table, the closing preview and the finance MCP agree to the so'm.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, post } from "@/lib/http";

export type ColumnType = "text" | "money" | "int" | "percent" | "number";

export interface SheetColumn {
  key: string;
  uz: string;
  ru: string;
  type: ColumnType;
  custom: boolean;
  hidden: boolean;
  editOpen: boolean;
  editClosed: boolean;
  kind?: "manual" | "formula";
  formula?: string;
  addToTotal?: boolean;
  /** own columns: the month it was made for and whether it carries on to the next ones */
  from?: string;
  scope?: ColumnScope;
}

export type ColumnScope = "month" | "onward";

export interface SheetBonus {
  id: number;
  amount: number;
  reason: string;
  by: string;
  at: string;
}

export interface SheetRow {
  employeeId: number;
  name: string;
  employeeNo: string;
  kartaSource: "1c_demo" | "1c" | "manual" | "none";
  noAttendance: boolean;
  note: string;
  kpiOwn: boolean;
  bonuses: SheetBonus[];
  values: Record<string, string | number | null>;
}

export interface GroupTotals {
  name: string;
  count: number;
  totals: Record<string, number | null>;
}

export interface Sheet {
  month: string;
  label: { uz: string; ru: string };
  status: "OPEN" | "CLOSED";
  closedAt: string | null;
  closedBy: string;
  edited: boolean;
  editing: boolean;
  editRequestId: number | null;
  pendingRequest: boolean;
  kpiPercent: number;
  defaultTotal: string;
  onec: string;
  columns: SheetColumn[];
  /** every own column of the company with its months (open months only), for "Ustunlar" */
  allCustom: (CustomColumnInput & { here: boolean })[];
  rows: SheetRow[];
  count: number;
  countAll: number;
  totals: Record<string, number | null>;
  options: Record<"filial" | "bolim" | "lavozim", string[]>;
  byFilial: GroupTotals[];
  byBolim: GroupTotals[];
  confirmWord: string;
}

export interface ClosePreview {
  month: string;
  label: { uz: string; ru: string };
  status: string;
  count: number;
  totals: Record<string, number | null>;
  byFilial: GroupTotals[];
  columns: SheetColumn[];
  confirmWord: string;
  noAttendance: number;
  kartaDemo: number;
}

export interface EditRequest {
  id: number;
  month: string;
  reason: string;
  status: "PENDING" | "APPROVED" | "REJECTED" | "DONE";
  unused: boolean;
  requestedBy: string;
  requestedAt: string;
  decidedBy: string;
  decidedAt: string | null;
  decisionNote: string;
  finishedAt: string | null;
  changes: number;
}

export interface SheetChangeRow {
  id: number;
  month: string;
  requestId: number | null;
  employeeId: number | null;
  employee: string;
  column: string;
  before: string;
  after: string;
  totalBefore: number | null;
  totalAfter: number | null;
  note: string;
  by: string;
  at: string;
}

export interface SheetMonthRow {
  month: string;
  label: { uz: string; ru: string };
  status: string;
  closedAt: string | null;
  closedBy: string;
  edited: boolean;
  count: number;
  qolga: number;
  karta: number;
  pending: number;
  editing: boolean;
}

export interface CustomColumnInput {
  key?: string;
  label: string;
  kind: "manual" | "formula";
  formula?: string;
  format?: "money" | "number";
  addToTotal?: boolean;
  from?: string;
  scope?: ColumnScope;
}

export interface FormulaPreview {
  name: string;
  value: number | null;
  qolgaBefore: number;
  qolga: number;
}

export interface SheetFilters {
  filial?: string;
  bolim?: string;
  lavozim?: string;
}

const KEY = ["payroll-sheet"] as const;

export function useSheet(month: string, filters: SheetFilters) {
  return useQuery({
    queryKey: [...KEY, "sheet", month, filters],
    queryFn: () => get<Sheet>("payroll/sheet", { month, ...filters }),
    placeholderData: keepPreviousData,
  });
}

export function useClosePreview(month: string, enabled: boolean) {
  return useQuery({ queryKey: [...KEY, "preview", month], queryFn: () => get<ClosePreview>("payroll/sheet/close-preview", { month }), enabled });
}

export function useSheetMonths(withOpen = false) {
  return useQuery({
    queryKey: [...KEY, "months", withOpen],
    queryFn: () => get<{ items: SheetMonthRow[] }>("payroll/sheet/months", withOpen ? { open: "1" } : {}),
  });
}

export function useEditRequests(month?: string) {
  return useQuery({ queryKey: [...KEY, "requests", month ?? ""], queryFn: () => get<{ items: EditRequest[] }>("payroll/sheet/requests", { month }) });
}

export function useSheetChanges(month: string, enabled = true) {
  return useQuery({ queryKey: [...KEY, "changes", month], queryFn: () => get<{ items: SheetChangeRow[] }>("payroll/sheet/changes", { month }), enabled });
}

function useSheetMutation<TBody, TOut>(path: string | ((body: TBody) => string)) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: TBody) => post<TOut>(typeof path === "string" ? path : path(body), body),
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
}

export const useAddBonus = () => useSheetMutation<{ month: string; employeeId: number; amount: string; reason: string }, { id: number }>("payroll/sheet/bonus");
export const useCancelBonus = () => useSheetMutation<{ id: number }, { ok: boolean }>((b) => `payroll/sheet/bonus/${b.id}/cancel`);
export const useSetCell = () =>
  useSheetMutation<{ month: string; employeeId: number; column: string; value: string | null; note?: string }, { ok: boolean }>("payroll/sheet/cell");
export const useSaveSheetConfig = () =>
  useSheetMutation<{ month?: string; hidden?: string[]; customColumns?: CustomColumnInput[]; order?: string[]; kpiPercent?: string }, unknown>("payroll/sheet/config");
export const useCloseMonth = () =>
  useSheetMutation<{ month: string; confirm: string; acknowledged: boolean }, { month: string; count: number; qolga: number }>("payroll/sheet/close");
export const useRequestEdit = () => useSheetMutation<{ month: string; reason: string }, EditRequest>("payroll/sheet/requests");
export const useDecide = () =>
  useSheetMutation<{ id: number; decision: "approve" | "reject"; note: string }, EditRequest>((b) => `payroll/sheet/requests/${b.id}/decide`);
export const useFinishEdit = () => useSheetMutation<{ month: string }, EditRequest>("payroll/sheet/finish");

export function checkFormula(formula: string, customColumns: CustomColumnInput[], month?: string, column?: CustomColumnInput) {
  return post<{ ok: boolean; error?: string; preview?: FormulaPreview[] }>("payroll/sheet/formula-check", { formula, customColumns, month, column });
}
