// TanStack Query hooks over the attendance services. Components never touch the api functions directly.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import * as api from "./attendance-api";
import type { AttendanceLocation, AttendanceSettings } from "../data/types";

export const attendanceKeys = {
  all: ["attendance"] as const,
  records: () => [...attendanceKeys.all, "records"] as const,
  my: (params: api.MyAttendanceParams) => [...attendanceKeys.records(), "my", params] as const,
  weekly: (employeeId: string) => [...attendanceKeys.records(), "weekly", employeeId] as const,
  employees: (params: api.EmployeeAttendanceParams) => [...attendanceKeys.records(), "employees", params] as const,
  employeeRecords: (employeeId: string, filters: api.RecordFilters) => [...attendanceKeys.records(), "employee", employeeId, filters] as const,
  clock: () => [...attendanceKeys.all, "clock"] as const,
  settings: () => [...attendanceKeys.all, "settings"] as const,
  locations: () => [...attendanceKeys.all, "locations"] as const,
  shift: (office: string) => [...attendanceKeys.all, "shift", office] as const,
};

/** «Smena» refreshes every 15 s while the page is open (the repo's way for live pages: polling, like the messages). */
export const SHIFT_REFRESH_MS = 15_000;
export const useShift = (office: string) =>
  useQuery({ queryKey: attendanceKeys.shift(office), queryFn: () => api.getShift(office), refetchInterval: SHIFT_REFRESH_MS, placeholderData: (previous) => previous });

export const useMyAttendance = (params: api.MyAttendanceParams) =>
  useQuery({ queryKey: attendanceKeys.my(params), queryFn: () => api.listMyAttendance(params), placeholderData: (previous) => previous });

export const useWeeklySummary = (employeeId: string) => useQuery({ queryKey: attendanceKeys.weekly(employeeId), queryFn: () => api.getWeeklySummary(employeeId) });

export const useEmployeeAttendance = (params: api.EmployeeAttendanceParams) =>
  useQuery({ queryKey: attendanceKeys.employees(params), queryFn: () => api.listEmployeeAttendance(params), placeholderData: (previous) => previous });

export const useEmployeeRecords = (employeeId: string | null, filters: api.RecordFilters) =>
  useQuery({
    queryKey: attendanceKeys.employeeRecords(employeeId ?? "", filters),
    queryFn: () => api.listEmployeeRecords(employeeId ?? "", filters),
    enabled: Boolean(employeeId),
  });

export const useClockState = () => useQuery({ queryKey: attendanceKeys.clock(), queryFn: api.getClockState });

export function useClockIn() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (location: string) => api.clockIn(location),
    onSuccess: (state) => client.setQueryData(attendanceKeys.clock(), state),
  });
}

export function useClockOut() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: api.ClockOutInput) => api.clockOut(input),
    onSuccess: ({ state }) => {
      client.setQueryData(attendanceKeys.clock(), state);
      void client.invalidateQueries({ queryKey: attendanceKeys.records() });
    },
  });
}

export function useUpdatePaidTime() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: api.PaidTimeInput }) => api.updatePaidTime(id, input),
    onSuccess: () => void client.invalidateQueries({ queryKey: attendanceKeys.records() }),
  });
}

export function useApproveEmployee() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ employeeId, filters }: { employeeId: string; filters: api.RecordFilters }) => api.approveEmployeeRecords(employeeId, filters),
    onSuccess: () => void client.invalidateQueries({ queryKey: attendanceKeys.records() }),
  });
}

export const useAttendanceSettings = () => useQuery({ queryKey: attendanceKeys.settings(), queryFn: api.getSettings });

export function useUpdateSettings() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (patch: Partial<Omit<AttendanceSettings, "id">>) => api.updateSettings(patch),
    onSuccess: (next) => client.setQueryData(attendanceKeys.settings(), next),
  });
}

export const useLocations = () => useQuery({ queryKey: attendanceKeys.locations(), queryFn: api.listLocations });

export function useSaveLocation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, input }: { id: string | null; input: Omit<AttendanceLocation, "id"> }) => (id ? api.updateLocation(id, input) : api.createLocation(input)),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: attendanceKeys.locations() });
      void client.invalidateQueries({ queryKey: ["settings", "offices"] }); // the office's form shows the same place
    },
  });
}

export function useRemoveLocation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.removeLocation(id),
    onSuccess: () => void client.invalidateQueries({ queryKey: attendanceKeys.locations() }),
  });
}

export const useGenerateQrCode = () => useMutation({ mutationFn: api.generateQrCode });
