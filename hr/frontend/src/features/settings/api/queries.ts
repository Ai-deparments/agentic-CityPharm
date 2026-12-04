// Settings module — TanStack Query hooks over the api services.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import * as api from "./settings-api";
import type { NotificationPreference, PermissionLevel, PermissionScope } from "../data/types";

export const settingsKeys = {
  all: ["settings"] as const,
  company: () => [...settingsKeys.all, "company"] as const,
  offices: () => [...settingsKeys.all, "offices"] as const,
  departments: () => [...settingsKeys.all, "departments"] as const,
  jobTitles: (search: string) => [...settingsKeys.all, "job-titles", search] as const,
  schedules: (search: string) => [...settingsKeys.all, "work-schedules", search] as const,
  roles: () => [...settingsKeys.all, "roles"] as const,
  role: (id: string) => [...settingsKeys.all, "roles", id] as const,
  integrations: () => [...settingsKeys.all, "integrations"] as const,
  subscription: () => [...settingsKeys.all, "subscription"] as const,
  billing: () => [...settingsKeys.all, "billing"] as const,
  notifications: () => [...settingsKeys.all, "notifications"] as const,
};

function useInvalidate() {
  const client = useQueryClient();
  return (...keys: readonly (readonly unknown[])[]) => Promise.all(keys.map((queryKey) => client.invalidateQueries({ queryKey })));
}

// ---- Company
export const useCompany = () => useQuery({ queryKey: settingsKeys.company(), queryFn: api.getCompany });
export function useUpdateCompany() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.updateCompany, onSuccess: () => invalidate(settingsKeys.company()) });
}

// ---- Offices
export const useOffices = () => useQuery({ queryKey: settingsKeys.offices(), queryFn: api.listOffices });
export function useOfficeMutations() {
  const invalidate = useInvalidate();
  // an office carries its attendance place (geo): the Davomat panel lists the same rows
  const done = () => invalidate(settingsKeys.offices(), ["attendance", "locations"]);
  return {
    create: useMutation({ mutationFn: api.createOffice, onSuccess: done }),
    update: useMutation({ mutationFn: ({ id, patch }: { id: string; patch: Partial<api.OfficeInput> }) => api.updateOffice(id, patch), onSuccess: done }),
    remove: useMutation({ mutationFn: api.deleteOffice, onSuccess: done }),
    setHq: useMutation({ mutationFn: api.setHeadquarters, onSuccess: done }),
  };
}

// ---- Departments
export const useDepartments = () => useQuery({ queryKey: settingsKeys.departments(), queryFn: api.listDepartments });
export function useDepartmentMutations() {
  const invalidate = useInvalidate();
  const done = () => invalidate(settingsKeys.departments());
  return {
    create: useMutation({ mutationFn: api.createDepartment, onSuccess: done }),
    update: useMutation({ mutationFn: ({ id, patch }: { id: string; patch: Partial<api.DepartmentInput> }) => api.updateDepartment(id, patch), onSuccess: done }),
    remove: useMutation({ mutationFn: api.deleteDepartment, onSuccess: done }),
  };
}

// ---- Job titles
export const useJobTitles = (search: string) => useQuery({ queryKey: settingsKeys.jobTitles(search), queryFn: () => api.listJobTitles({ search }) });
export function useJobTitleMutations() {
  const invalidate = useInvalidate();
  const done = () => invalidate([...settingsKeys.all, "job-titles"]);
  return {
    create: useMutation({ mutationFn: api.createJobTitle, onSuccess: done }),
    update: useMutation({ mutationFn: ({ id, patch }: { id: string; patch: Partial<api.JobTitleInput> }) => api.updateJobTitle(id, patch), onSuccess: done }),
    remove: useMutation({ mutationFn: api.deleteJobTitle, onSuccess: done }),
  };
}

// ---- Work schedules
export const useWorkSchedules = (search: string) => useQuery({ queryKey: settingsKeys.schedules(search), queryFn: () => api.listWorkSchedules(search) });
export function useWorkScheduleMutations() {
  const invalidate = useInvalidate();
  const done = () => invalidate([...settingsKeys.all, "work-schedules"]);
  return {
    create: useMutation({ mutationFn: api.createWorkSchedule, onSuccess: done }),
    update: useMutation({ mutationFn: ({ id, patch }: { id: string; patch: Partial<api.WorkScheduleInput> }) => api.updateWorkSchedule(id, patch), onSuccess: done }),
    remove: useMutation({ mutationFn: api.deleteWorkSchedule, onSuccess: done }),
    setDefault: useMutation({ mutationFn: api.setDefaultWorkSchedule, onSuccess: done }),
  };
}

// ---- Roles
export const useRoles = () => useQuery({ queryKey: settingsKeys.roles(), queryFn: api.listRoles });
export const useRole = (id: string) => useQuery({ queryKey: settingsKeys.role(id), queryFn: () => api.getRole(id) });
export function useRoleMutations(roleId?: string) {
  const invalidate = useInvalidate();
  const done = () => invalidate(settingsKeys.roles(), ...(roleId ? [settingsKeys.role(roleId)] : []));
  return {
    create: useMutation({ mutationFn: api.createRole, onSuccess: done }),
    update: useMutation({ mutationFn: ({ id, patch }: { id: string; patch: Partial<api.RoleInput> }) => api.updateRole(id, patch), onSuccess: done }),
    remove: useMutation({ mutationFn: api.deleteRole, onSuccess: done }),
    setPermission: useMutation({
      mutationFn: ({ id, section, level }: { id: string; section: string; level: PermissionLevel }) => api.setRolePermission(id, section, level),
      onSuccess: done,
    }),
    setScope: useMutation({ mutationFn: ({ id, scope }: { id: string; scope: PermissionScope }) => api.setRoleScope(id, scope), onSuccess: done }),
    addMember: useMutation({ mutationFn: ({ id, employeeId }: { id: string; employeeId: string }) => api.addRoleMember(id, employeeId), onSuccess: done }),
    removeMember: useMutation({ mutationFn: ({ id, employeeId }: { id: string; employeeId: string }) => api.removeRoleMember(id, employeeId), onSuccess: done }),
  };
}

// ---- Integrations
export const useIntegrations = () => useQuery({ queryKey: settingsKeys.integrations(), queryFn: api.listIntegrations });
export function useToggleIntegration() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ id, connected }: { id: string; connected: boolean }) => api.setIntegrationConnected(id, connected),
    onSuccess: () => invalidate(settingsKeys.integrations()),
  });
}

// ---- Subscription
export const useSubscription = () => useQuery({ queryKey: settingsKeys.subscription(), queryFn: api.getSubscription });
export const useBillingHistory = () => useQuery({ queryKey: settingsKeys.billing(), queryFn: api.listBillingHistory });
export function useSubscribe() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: api.subscribe, onSuccess: () => invalidate(settingsKeys.subscription(), settingsKeys.billing()) });
}

// ---- Password
export const useChangePassword = () => useMutation({ mutationFn: api.changePassword });

// ---- Notifications
export const useNotificationPreferences = () => useQuery({ queryKey: settingsKeys.notifications(), queryFn: api.listNotificationPreferences });
export function useSaveNotificationPreferences() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (next: NotificationPreference[]) => api.saveNotificationPreferences(next),
    onSuccess: () => invalidate(settingsKeys.notifications()),
  });
}
