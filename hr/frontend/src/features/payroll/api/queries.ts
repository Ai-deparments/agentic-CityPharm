// TanStack Query hooks for the payroll feature. Components use these, never the api functions directly.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { DateRange, PayrollListParams, PayrollSettings } from "../data/types";
import {
  getEmployeePayroll,
  getPayrollSettings,
  listPayroll,
  updatePayrollSettings,
} from "./payroll-api";

export const payrollKeys = {
  all: ["payroll"] as const,
  list: (params: PayrollListParams) => [...payrollKeys.all, "list", params] as const,
  detail: (employeeId: string, range: DateRange) => [...payrollKeys.all, "detail", employeeId, range] as const,
  settings: () => [...payrollKeys.all, "settings"] as const,
};

export const usePayrollList = (params: PayrollListParams) =>
  useQuery({ queryKey: payrollKeys.list(params), queryFn: () => listPayroll(params), placeholderData: keepPreviousData });

export const useEmployeePayroll = (employeeId: string, range: DateRange) =>
  useQuery({ queryKey: payrollKeys.detail(employeeId, range), queryFn: () => getEmployeePayroll(employeeId, range), retry: false });

export const usePayrollSettings = () => useQuery({ queryKey: payrollKeys.settings(), queryFn: getPayrollSettings });

export function useUpdatePayrollSettings() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (patch: Partial<Omit<PayrollSettings, "id">>) => updatePayrollSettings(patch),
    onSuccess: (data) => client.setQueryData(payrollKeys.settings(), data),
  });
}
