// Async typed services for the checklists module, over /api/hr/checklists/* (hrapp/apps/hr/documents).
// The server's numeric ids become strings here: the pages keep them in routes and compare them as text.
import { get, post, HttpError } from "@/lib/http";
import type { BulkAction, BulkResult, ChecklistKind, ChecklistRun, ChecklistTemplate, RunStatus, RunSummary, RunTask, SkipReason, TaskDetail, TaskRow, TaskSource, TaskStatus, TaskSummary, TemplateKind, TemplateTask, Todo } from "../data/types";

type Wire<T, Ids extends keyof T> = Omit<T, Ids> & { [K in Ids]: number | (null extends T[K] ? null : never) };

type WireTemplate = Wire<ChecklistTemplate, "id">;
type WireTemplateTask = Wire<TemplateTask, "id" | "templateId">;
type WireRunTask = Omit<Wire<RunTask, "id" | "runId">, "dueDate"> & { dueDate: string | null };
type WireRun = Omit<Wire<RunSummary, "id" | "templateId">, "tasks"> & { tasks: WireRunTask[] };
type WireTodo = WireRunTask & Pick<Todo, "runKind" | "runEmployeeId">;

const at = (id: string) => encodeURIComponent(id);

const toTemplate = (row: WireTemplate): ChecklistTemplate => ({ id: String(row.id), kind: row.kind, name: row.name, description: row.description, isDefault: Boolean(row.isDefault), createdAt: row.createdAt });

const toTemplateTask = (row: WireTemplateTask): TemplateTask => ({
  id: String(row.id),
  templateId: String(row.templateId),
  order: row.order,
  name: row.name,
  type: row.type,
  assigneeMode: row.assigneeMode,
  assigneeId: row.assigneeId,
  dueOffsetDays: row.dueOffsetDays,
  dueAnchor: row.dueAnchor,
  description: row.description,
});

const toRunTask = (row: WireRunTask): RunTask => ({
  id: String(row.id),
  runId: String(row.runId),
  order: row.order,
  name: row.name,
  type: row.type,
  assigneeMode: row.assigneeMode,
  assigneeId: row.assigneeId,
  dueDate: row.dueDate ?? "",
  description: row.description,
  completed: row.completed,
  completedAt: row.completedAt,
});

const toRun = (row: WireRun): RunSummary => ({
  id: String(row.id),
  kind: row.kind,
  employeeId: row.employeeId,
  templateId: row.templateId === null ? null : String(row.templateId),
  office: row.office,
  keyDate: row.keyDate,
  status: row.status,
  tasks: row.tasks.map(toRunTask),
  done: row.done,
  total: row.total,
  percent: row.percent,
});

// ---------- To-Dos ----------

export type TodoStatusFilter = "" | "IN_PROGRESS" | "COMPLETED";

export interface TodoFilters {
  status: TodoStatusFilter;
  q: string;
}

/** The signed-in person's own tasks (the server knows who is asking). */
export async function listTodos(filters: TodoFilters): Promise<Todo[]> {
  const { items } = await get<{ items: WireTodo[] }>("checklists/todos", { status: filters.status, q: filters.q.trim() });
  return items.map((row) => ({ ...toRunTask(row), runKind: row.runKind, runEmployeeId: row.runEmployeeId }));
}

export async function setTaskCompleted(id: string, completed: boolean): Promise<RunTask> {
  return toRunTask(await post<WireRunTask>(`checklists/tasks/${at(id)}/complete`, { completed }));
}

// ---------- Every task of the company (Vazifalar) ----------

export type TaskState = "open" | "overdue" | "done" | "all" | "archived";

export interface TaskFilters {
  source: TaskSource | "";
  state: TaskState;
  assignee: string;
  q: string;
}

type WireTaskRow = WireTodo & Omit<TaskRow, keyof Todo>;

const toTaskRow = (row: WireTaskRow): TaskRow => ({
  ...toRunTask(row),
  runKind: row.runKind,
  runEmployeeId: row.runEmployeeId,
  source: row.source,
  aboutName: row.aboutName,
  assigneeName: row.assigneeName,
  overdue: row.overdue,
  notified: row.notified,
  createdBy: row.createdBy,
  createdByAgent: row.createdByAgent,
  createdAt: row.createdAt,
  status: row.status,
  archivedAt: row.archivedAt,
  notifiedAt: row.notifiedAt,
  remindedBefore: row.remindedBefore,
  remindedDue: row.remindedDue,
  remindAsked: Boolean(row.remindAsked),
  deletable: Boolean(row.deletable),
});

/** Every task the caller may see (hr.checklists.view), with the summary counts. */
export async function listTasks(filters: TaskFilters): Promise<{ items: TaskRow[]; summary: TaskSummary }> {
  const { items, summary } = await get<{ items: WireTaskRow[]; summary: TaskSummary }>("checklists/tasks", {
    source: filters.source,
    state: filters.state,
    assignee: filters.assignee,
    q: filters.q.trim(),
  });
  return { items: items.map(toTaskRow), summary };
}

export interface NewTaskInput {
  name: string;
  assigneeId: string;
  aboutId: string | null;
  dueDate: string | null;
  description: string;
}

export async function createTask(input: NewTaskInput): Promise<TaskRow> {
  return toTaskRow(await post<WireTaskRow>("checklists/tasks/create", input));
}

type WireDetail = Omit<TaskDetail, "task"> & { task: WireTaskRow };

const toDetail = (out: WireDetail & { batch?: string }): TaskDetail & { batch: string } => ({ task: toTaskRow(out.task), events: out.events, can: out.can, batch: out.batch ?? "" });

/** One task for its panel: the row, its journal and what the caller may do. */
export async function getTask(id: string): Promise<TaskDetail> {
  return toDetail(await get<WireDetail>(`checklists/tasks/${at(id)}`));
}

export interface TaskEditInput {
  name?: string;
  description?: string;
  assigneeId?: string | null;
  aboutId?: string | null;
  dueDate?: string | null;
  status?: TaskStatus;
  comment?: string;
}

/** One save from the panel; `batch` (non-empty when something changed) is what «Bekor qilish» undoes. */
export async function editTask(id: string, input: TaskEditInput): Promise<TaskDetail & { batch: string }> {
  return toDetail(await post<WireDetail & { batch: string }>(`checklists/tasks/${at(id)}/edit`, input));
}

export async function commentTask(id: string, text: string): Promise<TaskDetail> {
  return toDetail(await post<WireDetail>(`checklists/tasks/${at(id)}/comment`, { text }));
}

export interface BulkInput {
  action: BulkAction;
  ids: readonly string[];
  dueDate?: string;
  assigneeId?: string;
}

/** One action on many tasks, one request: the server checks every task and says what it skipped and why. */
export async function bulkTasks(input: BulkInput): Promise<BulkResult> {
  return post<BulkResult>("checklists/tasks/bulk", { ...input, ids: input.ids.map(Number) });
}

/** Puts back what one batch changed (its author, within minutes, where nobody changed it since). */
export async function undoBatch(batch: string): Promise<{ done: number; skipped: { id: number; why: SkipReason }[] }> {
  return post("checklists/tasks/undo", { batch });
}

export interface PersonTasks {
  employeeId: string;
  given: TaskRow[];
  about: TaskRow[];
  runs: RunSummary[];
}

/** One person's page: tasks given to them, tasks about them, and their checklists. */
export async function getPersonTasks(employeeId: string): Promise<PersonTasks> {
  const out = await get<{ employeeId: string; given: WireTaskRow[]; about: WireTaskRow[]; runs: WireRun[] }>(`checklists/people/${at(employeeId)}`);
  return { employeeId: out.employeeId, given: out.given.map(toTaskRow), about: out.about.map(toTaskRow), runs: out.runs.map(toRun) };
}

export interface StartRunInput {
  employeeId: string;
  templateId: string;
  keyDate: string;
}

/** «Boshlash»: a checklist for one person from a template, due dates counted from the key date. */
export async function startRun(input: StartRunInput): Promise<RunSummary> {
  return toRun(await post<WireRun>("checklists/runs/start", { employeeId: input.employeeId, templateId: Number(input.templateId), keyDate: input.keyDate }));
}

// ---------- Runs (Onboarding / Offboarding) ----------

export interface RunFilters {
  office: string;
  status: RunStatus | "";
  q: string;
}

/** The search (`q`: employee name or task name) runs on the server; `_employeeName` stays for the callers' sake. */
export async function listRuns(kind: ChecklistKind, filters: RunFilters, _employeeName?: (id: string) => string): Promise<RunSummary[]> {
  const { items } = await get<{ items: WireRun[] }>("checklists/runs", { kind, office: filters.office, status: filters.status, q: filters.q.trim() });
  return items.map(toRun);
}

export async function updateRun(id: string, patch: Partial<Pick<ChecklistRun, "office" | "keyDate" | "status">>): Promise<ChecklistRun> {
  return toRun(await post<WireRun>(`checklists/runs/${at(id)}/update`, patch));
}

export type RunTaskInput = Pick<RunTask, "name" | "type" | "assigneeMode" | "assigneeId" | "dueDate" | "description">;

export async function createRunTask(runId: string, input: RunTaskInput): Promise<RunTask> {
  return toRunTask(await post<WireRunTask>(`checklists/runs/${at(runId)}/tasks`, input));
}

export async function updateRunTask(id: string, input: Partial<RunTaskInput>): Promise<RunTask> {
  return toRunTask(await post<WireRunTask>(`checklists/tasks/${at(id)}/update`, input));
}

export async function deleteRunTask(id: string): Promise<void> {
  await post(`checklists/tasks/${at(id)}/delete`);
}

// ---------- Templates ----------

export async function listTemplates(kind: TemplateKind | ""): Promise<ChecklistTemplate[]> {
  const { items } = await get<{ items: WireTemplate[] }>("checklists/templates", { kind });
  return items.map(toTemplate);
}

export async function getTemplate(id: string): Promise<ChecklistTemplate | undefined> {
  try {
    return toTemplate(await get<WireTemplate>(`checklists/templates/${at(id)}`));
  } catch (error) {
    if (error instanceof HttpError && error.status === 404) return undefined;
    throw error;
  }
}

export type TemplateInput = Pick<ChecklistTemplate, "name" | "description"> & { isDefault?: boolean };

export async function createTemplate(kind: TemplateKind, input: TemplateInput): Promise<ChecklistTemplate> {
  return toTemplate(await post<WireTemplate>("checklists/templates/create", { ...input, kind }));
}

export async function updateTemplate(id: string, input: Partial<TemplateInput>): Promise<ChecklistTemplate> {
  return toTemplate(await post<WireTemplate>(`checklists/templates/${at(id)}/update`, input));
}

/** The template's tasks go with it (the database cascades). */
export async function deleteTemplate(id: string): Promise<void> {
  await post(`checklists/templates/${at(id)}/delete`);
}

// ---------- Template tasks ----------

export async function listTemplateTasks(templateId: string, q = ""): Promise<TemplateTask[]> {
  const { items } = await get<{ items: WireTemplateTask[] }>(`checklists/templates/${at(templateId)}/tasks`, { q: q.trim() });
  return items.map(toTemplateTask);
}

export type TemplateTaskInput = Pick<TemplateTask, "name" | "type" | "assigneeMode" | "assigneeId" | "dueOffsetDays" | "dueAnchor" | "description">;

export async function createTemplateTask(templateId: string, input: TemplateTaskInput): Promise<TemplateTask> {
  return toTemplateTask(await post<WireTemplateTask>(`checklists/templates/${at(templateId)}/tasks/create`, input));
}

export async function updateTemplateTask(id: string, input: Partial<TemplateTaskInput>): Promise<TemplateTask> {
  return toTemplateTask(await post<WireTemplateTask>(`checklists/template-tasks/${at(id)}/update`, input));
}

export async function deleteTemplateTask(id: string): Promise<void> {
  await post(`checklists/template-tasks/${at(id)}/delete`);
}

/** Persists a new order: `orderedIds` is the full list of the template's task ids in their new sequence. */
export async function reorderTemplateTasks(orderedIds: readonly string[]): Promise<void> {
  if (orderedIds.length === 0) return;
  await post("checklists/template-tasks/reorder", { ids: orderedIds.map(Number) });
}
