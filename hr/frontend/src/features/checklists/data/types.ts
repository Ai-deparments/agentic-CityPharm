// Checklists domain types (To-Dos, onboarding / offboarding runs, templates).
import { t, tEnum } from "@/i18n";

/** What a run is for: hiring, leaving, the probation period, or tasks given by hand (one open «manual» run per person). */
export type ChecklistKind = "onboarding" | "offboarding" | "probation" | "manual";

/** The kinds a template (and a «Boshlash» run) can be. */
export type TemplateKind = Exclude<ChecklistKind, "manual">;

export const TEMPLATE_KINDS: readonly TemplateKind[] = ["onboarding", "probation", "offboarding"];

/** Where a task came from: a run's kind, or an HR agent. */
export type TaskSource = ChecklistKind | "agent";

export const TASK_SOURCES: readonly TaskSource[] = ["onboarding", "probation", "offboarding", "manual", "agent"];

export const taskSourceLabel = (source: TaskSource): string => tEnum("checklists.source", source);

/** Task types shown as solid badges on template tasks (frame 90). Labels come from `checklists.taskType.*`. */
export type TaskType = "CHECKLIST" | "UPLOAD" | "EMPLOYEE_INFORMATION";

export const TASK_TYPES: readonly TaskType[] = ["CHECKLIST", "UPLOAD", "EMPLOYEE_INFORMATION"];

export const taskTypeLabel = (type: TaskType): string => tEnum("checklists.taskType", type);

/** Who a task is assigned to. SPECIFIC uses `assigneeId`. Labels come from `checklists.assignee.*`. */
export type AssigneeMode = "LINE_MANAGER" | "HR_MANAGER" | "EMPLOYEE" | "SPECIFIC";

export const ASSIGNEE_MODES: readonly AssigneeMode[] = ["LINE_MANAGER", "HR_MANAGER", "EMPLOYEE", "SPECIFIC"];

export const assigneeModeLabel = (mode: AssigneeMode): string => tEnum("checklists.assignee", mode);

export type RunStatus = "NOT_STARTED" | "IN_PROGRESS" | "COMPLETED";

export const RUN_STATUSES: readonly RunStatus[] = ["NOT_STARTED", "IN_PROGRESS", "COMPLETED"];

export const runStatusLabel = (status: RunStatus): string => tEnum("checklists.runStatus", status);

/** A checklist template (settings). */
export interface ChecklistTemplate {
  id: string;
  kind: TemplateKind;
  name: string;
  description: string;
  /** «Asosiy (avtomatik)»: started by itself on a hire / a dismissal (one per kind). */
  isDefault: boolean;
  createdAt: string; // ISO
}

/** Relative due rule for template tasks: "1 day before join date". */
export type DueAnchor = "BEFORE" | "ON" | "AFTER";

export interface TemplateTask {
  id: string;
  templateId: string;
  order: number;
  name: string;
  type: TaskType;
  assigneeMode: AssigneeMode;
  assigneeId: string | null;
  dueOffsetDays: number;
  dueAnchor: DueAnchor;
  description: string; // HTML
}

/** One employee's onboarding or offboarding checklist instance. */
export interface ChecklistRun {
  id: string;
  kind: ChecklistKind;
  employeeId: string;
  templateId: string | null;
  office: string;
  /** Join date (onboarding) or last working date (offboarding). ISO. */
  keyDate: string;
  status: RunStatus;
}

export interface RunTask {
  id: string;
  runId: string;
  order: number;
  name: string;
  type: TaskType;
  assigneeMode: AssigneeMode;
  assigneeId: string | null;
  dueDate: string; // ISO
  description: string; // HTML
  completed: boolean;
  completedAt: string | null;
}

/** Run + its tasks, as returned by the api. */
export interface RunSummary extends ChecklistRun {
  tasks: RunTask[];
  done: number;
  total: number;
  percent: number;
}

/** A task assigned to the current user, joined with its run (To-Dos page). */
export interface Todo extends RunTask {
  runKind: ChecklistKind;
  runEmployeeId: string;
}

/** A task of the company-wide list (Vazifalar): the run task with its source and people. */
/** open · done · archived (put away: no reminders, not in the rating, not overdue). */
export type TaskStatus = "open" | "done" | "archived";

export interface TaskRow extends Todo {
  source: TaskSource;
  aboutName: string;
  assigneeName: string;
  overdue: boolean;
  /** The assignee was told in the bot (only then can it count against them). */
  notified: boolean;
  createdBy: string;
  createdByAgent: string;
  createdAt: string | null;
  status: TaskStatus;
  archivedAt: string | null;
  notifiedAt: string | null;
  remindedBefore: string | null;
  remindedDue: string | null;
  /** «Botda eslatish» asked: the bot sends it within a minute. */
  remindAsked: boolean;
  /** Given by hand (a «manual» run): may be deleted; a template's task is archived instead. */
  deletable: boolean;
}

/** What the signed-in person may do with one task (the server decides; the page only hides what it would refuse). */
export interface TaskRights {
  edit: boolean;
  status: boolean;
  comment: boolean;
  delete: boolean;
  about: boolean;
  /** one's own task goes to the archive only for someone who sees the whole company (it leaves the rating) */
  archive: boolean;
}

export type TaskEventField = "status" | "name" | "assignee" | "about" | "due" | "description" | "remind";

export interface TaskEvent {
  id: number;
  at: string;
  by: string;
  kind: string;
  text: string;
  lines: { field: TaskEventField; before: string | null; after: string | null }[];
  undone: boolean;
}

export interface TaskDetail {
  task: TaskRow;
  events: TaskEvent[];
  can: TaskRights;
}

export type BulkAction = "done" | "reopen" | "due" | "assignee" | "archive" | "remind" | "delete";

export type SkipReason = "not_found" | "forbidden" | "template" | "already" | "closed" | "archived" | "no_telegram" | "changed";

export interface BulkResult {
  action: BulkAction;
  batch: string;
  done: number;
  skipped: { id: number; name: string; why: SkipReason }[];
}

export interface TaskSummary {
  open: number;
  overdue: number;
  doneWeek: number;
}

/** Human-readable due rule: "Ishga kirgan sanadan 3 kun oldin". */
export const describeDueRule = (task: Pick<TemplateTask, "dueOffsetDays" | "dueAnchor">, kind: TemplateKind): string => {
  if (task.dueAnchor === "ON" || task.dueOffsetDays === 0) return t(`checklists.dueRule.on.${kind}`);
  const n = task.dueOffsetDays;
  return task.dueAnchor === "BEFORE" ? t(`checklists.dueRule.before.${kind}`, { n }) : t(`checklists.dueRule.after.${kind}`, { n });
};
