import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { listMyPayslips, listPayslipYears, type PayslipListParams } from "./payslip-api";

export const payslipKeys = {
  all: ["payslip"] as const,
  list: (params: PayslipListParams) => [...payslipKeys.all, "list", params] as const,
  years: () => [...payslipKeys.all, "years"] as const,
};

export const useMyPayslips = (params: PayslipListParams) =>
  useQuery({ queryKey: payslipKeys.list(params), queryFn: () => listMyPayslips(params), placeholderData: keepPreviousData });

export const usePayslipYears = () => useQuery({ queryKey: payslipKeys.years(), queryFn: listPayslipYears, staleTime: Infinity });
