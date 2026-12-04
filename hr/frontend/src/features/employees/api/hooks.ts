// TanStack Query hooks over the employees services. Every mutation invalidates the module's cache.
import { DIRECTORY_KEY } from "@/lib/directory";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ContractEntry, DocumentKind, EmployeeFilters, EmployeeRecord, EmployeeStatus, JobTimelineEntry } from "../data/types";
import {
  addContract,
  addDocuments,
  addJobTimelineEntry,
  createEmployee,
  deleteEmployee,
  getEmployee,
  listAllEmployees,
  listEmployees,
  removeDocument,
  setEmployeeStatus,
  updateEmployee,
  type CreateEmployeeInput,
} from "./employees";

export const employeeKeys = {
  all: ["employees"] as const,
  list: (filters: EmployeeFilters) => ["employees", "list", filters] as const,
  everyone: ["employees", "everyone"] as const,
  detail: (id: string) => ["employees", "detail", id] as const,
};

export const useEmployees = (filters: EmployeeFilters) => useQuery({ queryKey: employeeKeys.list(filters), queryFn: () => listEmployees(filters) });
export const useAllEmployees = () => useQuery({ queryKey: employeeKeys.everyone, queryFn: listAllEmployees });
export const useEmployee = (id: string) => useQuery({ queryKey: employeeKeys.detail(id), queryFn: () => getEmployee(id), retry: false });

function useInvalidate() {
  const client = useQueryClient();
  // The shared directory (names, managers, filters on every page) changes with the people.
  return () => Promise.all([client.invalidateQueries({ queryKey: employeeKeys.all }), client.invalidateQueries({ queryKey: DIRECTORY_KEY })]);
}

export function useCreateEmployee() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: (input: CreateEmployeeInput) => createEmployee(input), onSuccess: invalidate });
}

export function useUpdateEmployee() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: Partial<EmployeeRecord> }) => updateEmployee(id, patch),
    onSuccess: invalidate,
  });
}

export function useSetEmployeeStatus() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ id, status }: { id: string; status: EmployeeStatus }) => setEmployeeStatus(id, status), onSuccess: invalidate });
}

export function useDeleteEmployee() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: (id: string) => deleteEmployee(id), onSuccess: invalidate });
}

export function useAddJobTimelineEntry() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ id, entry }: { id: string; entry: Omit<JobTimelineEntry, "id"> }) => addJobTimelineEntry(id, entry),
    onSuccess: invalidate,
  });
}

export function useAddContract() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ id, entry }: { id: string; entry: Omit<ContractEntry, "id"> }) => addContract(id, entry), onSuccess: invalidate });
}

export function useAddDocuments() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ id, kind, files }: { id: string; kind: DocumentKind; files: readonly File[] }) => addDocuments(id, kind, files),
    onSuccess: invalidate,
  });
}

export function useRemoveDocument() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: ({ id, documentId }: { id: string; documentId: string }) => removeDocument(id, documentId), onSuccess: invalidate });
}
