// TanStack Query hooks for the payroll v2 pages. Components use these, never the api functions directly.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  AdjustmentInput,
  AdjustmentListParams,
  AdjustmentTypeInput,
  AdvanceInput,
  AdvanceListParams,
  AdvanceUpdate,
  CorrectionInput,
  FinanceMcpTokenRequest,
  PayrollRulesUpdate,
  PeriodAction,
  SalesImportRequest,
} from "../data/types-v2";
import {
  cancelAdjustment,
  cancelAdvance,
  createAdjustment,
  createAdjustmentType,
  createAdvance,
  createCorrection,
  createPeriodV2,
  deleteAdjustmentType,
  deletePeriodV2,
  getArchiveDetail,
  getFinanceMcp,
  getPayrollRules,
  getPeriodSummary,
  importSales,
  listAdjustments,
  listAdjustmentTypes,
  listAdvances,
  listArchive,
  listPayrollEmployees,
  listPayrollRoles,
  listPeriodsV2,
  listSalesFigures,
  runPeriodAction,
  savePayrollRules,
  saveSalaryChange,
  setFinanceMcpToken,
  updateAdjustmentType,
  updateAdvance,
} from "./payroll-v2-api";

export const payrollV2Keys = {
  /** Under the payroll feature's root key, so invalidating ["payroll"] refreshes these too. */
  all: ["payroll", "v2"] as const,
  periods: () => [...payrollV2Keys.all, "periods"] as const,
  summary: (id: number) => [...payrollV2Keys.all, "summary", id] as const,
  archive: () => [...payrollV2Keys.all, "archive"] as const,
  archiveDetail: (id: number) => [...payrollV2Keys.all, "archive", id] as const,
  adjustments: (params: AdjustmentListParams) => [...payrollV2Keys.all, "adjustments", params] as const,
  adjustmentsAll: () => [...payrollV2Keys.all, "adjustments"] as const,
  adjustmentTypes: () => [...payrollV2Keys.all, "adjustment-types"] as const,
  roles: () => [...payrollV2Keys.all, "roles"] as const,
  advances: (params: AdvanceListParams) => [...payrollV2Keys.all, "advances", params] as const,
  advancesAll: () => [...payrollV2Keys.all, "advances"] as const,
  rules: () => [...payrollV2Keys.all, "rules"] as const,
  sales: (month: string) => [...payrollV2Keys.all, "sales", month] as const,
  salesAll: () => [...payrollV2Keys.all, "sales"] as const,
  financeMcp: () => [...payrollV2Keys.all, "finance-mcp"] as const,
  employees: () => [...payrollV2Keys.all, "employees"] as const,
};

// ---------------------------------------------------------------- periods
export const usePeriodsV2 = (enabled = true) => useQuery({ queryKey: payrollV2Keys.periods(), queryFn: listPeriodsV2, enabled });

export const usePeriodSummary = (id: number) =>
  useQuery({ queryKey: payrollV2Keys.summary(id), queryFn: () => getPeriodSummary(id), enabled: Number.isInteger(id) && id > 0, retry: false });

export function useCreatePeriod() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: createPeriodV2,
    onSuccess: () => client.invalidateQueries({ queryKey: payrollV2Keys.periods() }),
  });
}

/** calculate / freeze / mark-paid: every payroll view may change, so the whole payroll cache is refreshed. */
export function usePeriodAction() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action }: { id: number; action: PeriodAction }) => runPeriodAction(id, action),
    onSuccess: () => client.invalidateQueries({ queryKey: ["payroll"] }),
  });
}

export function useDeletePeriod() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => deletePeriodV2(id),
    onSuccess: () => client.invalidateQueries({ queryKey: ["payroll"] }),
  });
}

export function useSaveSalaryChange() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ employeeRef, ...input }: { employeeRef: string; baseSalary: number; salaryEffectiveFrom: string; salaryReason: string }) =>
      saveSalaryChange(employeeRef, input),
    onSuccess: () => client.invalidateQueries({ queryKey: ["payroll"] }),
  });
}

// ---------------------------------------------------------------- archive and corrections
export const useArchive = () => useQuery({ queryKey: payrollV2Keys.archive(), queryFn: listArchive });

export const useArchiveDetail = (id: number) =>
  useQuery({ queryKey: payrollV2Keys.archiveDetail(id), queryFn: () => getArchiveDetail(id), enabled: Number.isInteger(id) && id > 0, retry: false });

export function useCreateCorrection() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: CorrectionInput) => createCorrection(input),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: payrollV2Keys.adjustmentsAll() });
      void client.invalidateQueries({ queryKey: payrollV2Keys.periods() });
    },
  });
}

// ---------------------------------------------------------------- catalog and roles
export const useAdjustmentTypes = () => useQuery({ queryKey: payrollV2Keys.adjustmentTypes(), queryFn: listAdjustmentTypes });

export const usePayrollRoles = () => useQuery({ queryKey: payrollV2Keys.roles(), queryFn: listPayrollRoles, staleTime: 5 * 60_000 });

export function useSaveAdjustmentType() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, input }: { id?: number; input: AdjustmentTypeInput }) => (id ? updateAdjustmentType(id, input) : createAdjustmentType(input)),
    onSuccess: () => client.invalidateQueries({ queryKey: payrollV2Keys.adjustmentTypes() }),
  });
}

export function useDeleteAdjustmentType() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => deleteAdjustmentType(id),
    onSuccess: () => client.invalidateQueries({ queryKey: payrollV2Keys.adjustmentTypes() }),
  });
}

// ---------------------------------------------------------------- adjustments
export const useAdjustments = (params: AdjustmentListParams) =>
  useQuery({ queryKey: payrollV2Keys.adjustments(params), queryFn: () => listAdjustments(params), placeholderData: keepPreviousData });

export function useCreateAdjustment() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: AdjustmentInput) => createAdjustment(input),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: payrollV2Keys.adjustmentsAll() });
      void client.invalidateQueries({ queryKey: payrollV2Keys.adjustmentTypes() });
    },
  });
}

export function useCancelAdjustment() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => cancelAdjustment(id),
    onSuccess: () => client.invalidateQueries({ queryKey: payrollV2Keys.adjustmentsAll() }),
  });
}

// ---------------------------------------------------------------- advances
export const useAdvances = (params: AdvanceListParams) =>
  useQuery({ queryKey: payrollV2Keys.advances(params), queryFn: () => listAdvances(params), placeholderData: keepPreviousData });

export function useCreateAdvance() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: AdvanceInput) => createAdvance(input),
    onSuccess: () => client.invalidateQueries({ queryKey: payrollV2Keys.advancesAll() }),
  });
}

export function useUpdateAdvance() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, patch }: { id: number; patch: AdvanceUpdate }) => updateAdvance(id, patch),
    onSuccess: () => client.invalidateQueries({ queryKey: payrollV2Keys.advancesAll() }),
  });
}

export function useCancelAdvance() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => cancelAdvance(id),
    onSuccess: () => client.invalidateQueries({ queryKey: payrollV2Keys.advancesAll() }),
  });
}

// ---------------------------------------------------------------- rules
export const usePayrollRules = () => useQuery({ queryKey: payrollV2Keys.rules(), queryFn: getPayrollRules });

export function useSavePayrollRules() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (patch: PayrollRulesUpdate) => savePayrollRules(patch),
    onSuccess: (data) => client.setQueryData(payrollV2Keys.rules(), data),
  });
}

// ---------------------------------------------------------------- sales
export const useSalesFigures = (month: string) =>
  useQuery({ queryKey: payrollV2Keys.sales(month), queryFn: () => listSalesFigures(month), enabled: /^\d{4}-\d{2}$/.test(month), placeholderData: keepPreviousData });

/** Dry runs and the final save; a save refreshes the saved figures. */
export function useImportSales() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (request: SalesImportRequest) => importSales(request),
    onSuccess: (answer) => {
      if (answer.saved) void client.invalidateQueries({ queryKey: payrollV2Keys.salesAll() });
    },
  });
}

// ---------------------------------------------------------------- finance MCP
export const useFinanceMcp = () => useQuery({ queryKey: payrollV2Keys.financeMcp(), queryFn: getFinanceMcp });

export function useSetFinanceMcpToken() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (request: FinanceMcpTokenRequest) => setFinanceMcpToken(request),
    onSuccess: ({ token: _token, ...state }) => client.setQueryData(payrollV2Keys.financeMcp(), state),
  });
}

// ---------------------------------------------------------------- people
export const usePayrollEmployees = () => useQuery({ queryKey: payrollV2Keys.employees(), queryFn: listPayrollEmployees, staleTime: 5 * 60_000 });
