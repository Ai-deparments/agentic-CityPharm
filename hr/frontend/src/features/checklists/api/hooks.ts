// TanStack Query hooks over the checklists api.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { employeeById } from "@/data/people";
import * as api from "./checklists-api";
import type { ChecklistKind, ChecklistRun, TemplateKind } from "../data/types";

export const checklistKeys = {
  all: ["checklists"] as const,
  todos: (filters: api.TodoFilters) => ["checklists", "todos", filters] as const,
  runs: (kind: ChecklistKind, filters: api.RunFilters) => ["checklists", "runs", kind, filters] as const,
  templates: (kind: TemplateKind | "") => ["checklists", "templates", kind] as const,
  tasks: (filters: api.TaskFilters) => ["checklists", "tasks", filters] as const,
  task: (id: string) => ["checklists", "task", id] as const,
  person: (id: string) => ["checklists", "person", id] as const,
  template: (id: string) => ["checklists", "template", id] as const,
  templateTasks: (id: string, q: string) => ["checklists", "template-tasks", id, q] as const,
};

const nameOf = (id: string) => employeeById(id)?.name ?? "";

/** Invalidates every checklist query after a mutation (lists are cheap and derived from the same tables). */
function useInvalidateChecklists() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: checklistKeys.all });
}

export const useTodos = (filters: api.TodoFilters) => useQuery({ queryKey: checklistKeys.todos(filters), queryFn: () => api.listTodos(filters) });

export function useSetTaskCompleted() {
  const invalidate = useInvalidateChecklists();
  return useMutation({
    mutationFn: ({ id, completed }: { id: string; completed: boolean }) => api.setTaskCompleted(id, completed),
    onSettled: invalidate,
  });
}

export const useRuns = (kind: ChecklistKind, filters: api.RunFilters) =>
  useQuery({ queryKey: checklistKeys.runs(kind, filters), queryFn: () => api.listRuns(kind, filters, nameOf) });

export function useUpdateRun() {
  const invalidate = useInvalidateChecklists();
  return useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: Partial<Pick<ChecklistRun, "office" | "keyDate" | "status">> }) => api.updateRun(id, patch),
    onSettled: invalidate,
  });
}

export function useSaveRunTask() {
  const invalidate = useInvalidateChecklists();
  return useMutation({
    mutationFn: ({ id, runId, input }: { id?: string; runId: string; input: api.RunTaskInput }) =>
      id ? api.updateRunTask(id, input) : api.createRunTask(runId, input),
    onSettled: invalidate,
  });
}

export function useDeleteRunTask() {
  const invalidate = useInvalidateChecklists();
  return useMutation({ mutationFn: (id: string) => api.deleteRunTask(id), onSettled: invalidate });
}

export const useTasks = (filters: api.TaskFilters, enabled = true) =>
  useQuery({ queryKey: checklistKeys.tasks(filters), queryFn: () => api.listTasks(filters), enabled });

export const usePersonTasks = (employeeId: string) =>
  useQuery({ queryKey: checklistKeys.person(employeeId), queryFn: () => api.getPersonTasks(employeeId), enabled: Boolean(employeeId) });

export function useCreateTask() {
  const invalidate = useInvalidateChecklists();
  return useMutation({ mutationFn: (input: api.NewTaskInput) => api.createTask(input), onSettled: invalidate });
}

export function useStartRun() {
  const invalidate = useInvalidateChecklists();
  return useMutation({ mutationFn: (input: api.StartRunInput) => api.startRun(input), onSettled: invalidate });
}

export const useTemplates = (kind: TemplateKind | "") => useQuery({ queryKey: checklistKeys.templates(kind), queryFn: () => api.listTemplates(kind) });

export const useTemplate = (id: string) => useQuery({ queryKey: checklistKeys.template(id), queryFn: () => api.getTemplate(id) });

export function useSaveTemplate() {
  const invalidate = useInvalidateChecklists();
  return useMutation({
    mutationFn: ({ id, kind, input }: { id?: string; kind: TemplateKind; input: api.TemplateInput }) =>
      id ? api.updateTemplate(id, input) : api.createTemplate(kind, input),
    onSettled: invalidate,
  });
}

export function useDeleteTemplate() {
  const invalidate = useInvalidateChecklists();
  return useMutation({ mutationFn: (id: string) => api.deleteTemplate(id), onSettled: invalidate });
}

export const useTemplateTasks = (templateId: string, q: string) =>
  useQuery({ queryKey: checklistKeys.templateTasks(templateId, q), queryFn: () => api.listTemplateTasks(templateId, q) });

export function useSaveTemplateTask() {
  const invalidate = useInvalidateChecklists();
  return useMutation({
    mutationFn: ({ id, templateId, input }: { id?: string; templateId: string; input: api.TemplateTaskInput }) =>
      id ? api.updateTemplateTask(id, input) : api.createTemplateTask(templateId, input),
    onSettled: invalidate,
  });
}

export function useDeleteTemplateTask() {
  const invalidate = useInvalidateChecklists();
  return useMutation({ mutationFn: (id: string) => api.deleteTemplateTask(id), onSettled: invalidate });
}

export function useReorderTemplateTasks() {
  const invalidate = useInvalidateChecklists();
  return useMutation({ mutationFn: (ids: readonly string[]) => api.reorderTemplateTasks(ids), onSettled: invalidate });
}

export const useTask = (id: string | null) =>
  useQuery({ queryKey: checklistKeys.task(id ?? ""), queryFn: () => api.getTask(id ?? ""), enabled: Boolean(id) });

export function useEditTask() {
  const invalidate = useInvalidateChecklists();
  return useMutation({ mutationFn: ({ id, input }: { id: string; input: api.TaskEditInput }) => api.editTask(id, input), onSettled: invalidate });
}

export function useCommentTask() {
  const invalidate = useInvalidateChecklists();
  return useMutation({ mutationFn: ({ id, text }: { id: string; text: string }) => api.commentTask(id, text), onSettled: invalidate });
}

export function useBulkTasks() {
  const invalidate = useInvalidateChecklists();
  return useMutation({ mutationFn: (input: api.BulkInput) => api.bulkTasks(input), onSettled: invalidate });
}

export function useUndoBatch() {
  const invalidate = useInvalidateChecklists();
  return useMutation({ mutationFn: (batch: string) => api.undoBatch(batch), onSettled: invalidate });
}
