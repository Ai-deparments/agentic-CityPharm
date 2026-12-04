// TanStack Query hooks for the Time Off module. Components use these — never the api functions directly.
import { useMutation, useQuery, useQueryClient, type QueryKey } from "@tanstack/react-query";
import type { LeaveType, RequestStatus } from "../data/types";
import {
  createHoliday,
  createLeaveType,
  createPolicy,
  createRequest,
  deleteHoliday,
  deleteLeaveType,
  deletePolicy,
  deleteRequest,
  listBalanceHistory,
  listBalances,
  listHolidays,
  listLeaveTypes,
  listPolicies,
  listRequests,
  setRequestsStatus,
  setRequestStatus,
  updateHoliday,
  updateLeaveType,
  updatePolicy,
  updateRequest,
  type BalanceHistoryFilters,
  type HolidayInput,
  type LeavePolicyInput,
  type LeaveTypeInput,
  type RequestFilters,
  type RequestInput,
} from "./time-off-api";

export const timeOffKeys = {
  all: ["time-off"] as const,
  requests: (filters?: RequestFilters) => (filters ? (["time-off", "requests", filters] as const) : (["time-off", "requests"] as const)),
  balances: () => ["time-off", "balances"] as const,
  history: (filters?: BalanceHistoryFilters) => (filters ? (["time-off", "history", filters] as const) : (["time-off", "history"] as const)),
  holidays: () => ["time-off", "holidays"] as const,
  types: () => ["time-off", "types"] as const,
  policies: () => ["time-off", "policies"] as const,
};

export const useRequests = (filters: RequestFilters) => useQuery({ queryKey: timeOffKeys.requests(filters), queryFn: () => listRequests(filters) });
export const useBalances = () => useQuery({ queryKey: timeOffKeys.balances(), queryFn: () => listBalances() });
export const useBalanceHistory = (filters: BalanceHistoryFilters) =>
  useQuery({ queryKey: timeOffKeys.history(filters), queryFn: () => listBalanceHistory(filters) });
export const useHolidays = () => useQuery({ queryKey: timeOffKeys.holidays(), queryFn: listHolidays });
export const useLeaveTypes = () => useQuery({ queryKey: timeOffKeys.types(), queryFn: listLeaveTypes, staleTime: 60_000 });
export const usePolicies = () => useQuery({ queryKey: timeOffKeys.policies(), queryFn: listPolicies });

/** Map of type id → type, handy for table cells. */
export const typeMap = (types: readonly LeaveType[] | undefined) => new Map((types ?? []).map((type) => [type.id, type]));

function useInvalidatingMutation<TVariables, TResult>(mutationFn: (variables: TVariables) => Promise<TResult>, keys: readonly QueryKey[]) {
  const client = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: async () => {
      await Promise.all(keys.map((queryKey) => client.invalidateQueries({ queryKey })));
    },
  });
}

const REQUEST_KEYS = [timeOffKeys.requests(), timeOffKeys.balances(), timeOffKeys.history()];

export const useCreateRequest = () => useInvalidatingMutation((input: RequestInput) => createRequest(input), REQUEST_KEYS);
export const useUpdateRequest = () =>
  useInvalidatingMutation(({ id, input }: { id: string; input: Partial<RequestInput> }) => updateRequest(id, input), REQUEST_KEYS);
export const useSetRequestStatus = () =>
  useInvalidatingMutation(({ id, status }: { id: string; status: RequestStatus }) => setRequestStatus(id, status), REQUEST_KEYS);
export const useSetRequestsStatus = () =>
  useInvalidatingMutation(({ ids, status }: { ids: readonly string[]; status: RequestStatus }) => setRequestsStatus(ids, status), REQUEST_KEYS);
export const useDeleteRequest = () => useInvalidatingMutation((id: string) => deleteRequest(id), REQUEST_KEYS);

const HOLIDAY_KEYS = [timeOffKeys.holidays()];
export const useCreateHoliday = () => useInvalidatingMutation((input: HolidayInput) => createHoliday(input), HOLIDAY_KEYS);
export const useUpdateHoliday = () =>
  useInvalidatingMutation(({ id, input }: { id: string; input: Partial<HolidayInput> }) => updateHoliday(id, input), HOLIDAY_KEYS);
export const useDeleteHoliday = () => useInvalidatingMutation((id: string) => deleteHoliday(id), HOLIDAY_KEYS);

const TYPE_KEYS = [timeOffKeys.types(), timeOffKeys.policies(), timeOffKeys.balances()];
export const useCreateLeaveType = () => useInvalidatingMutation((input: LeaveTypeInput) => createLeaveType(input), TYPE_KEYS);
export const useUpdateLeaveType = () =>
  useInvalidatingMutation(({ id, input }: { id: string; input: Partial<LeaveTypeInput> }) => updateLeaveType(id, input), TYPE_KEYS);
export const useDeleteLeaveType = () => useInvalidatingMutation((id: string) => deleteLeaveType(id), TYPE_KEYS);

const POLICY_KEYS = [timeOffKeys.policies()];
export const useCreatePolicy = () => useInvalidatingMutation((input: LeavePolicyInput) => createPolicy(input), POLICY_KEYS);
export const useUpdatePolicy = () =>
  useInvalidatingMutation(({ id, input }: { id: string; input: Partial<LeavePolicyInput> }) => updatePolicy(id, input), POLICY_KEYS);
export const useDeletePolicy = () => useInvalidatingMutation((id: string) => deletePolicy(id), POLICY_KEYS);

