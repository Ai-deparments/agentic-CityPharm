// /api/hr/materials* and /api/hr/lessons* (hrapp/apps/hr/materials, hrapp/apps/hr/onboarding; docs/hr-materials.md).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, post, upload } from "@/lib/http";

export type AgentKey = "head" | "recruiter" | "onboarding" | "payroll" | "analyst" | "all";
export type KindKey = "script" | "requirements" | "skills" | "company_info" | "lesson";
export type LessonStatus = "waiting" | "active" | "testing" | "done" | "cancelled";

export interface Material {
  id: number;
  agent: AgentKey;
  kind: KindKey;
  role: string;
  title: string;
  fileName: string;
  ext: string;
  sizeBytes: number;
  chars: number;
  status: "ready" | "failed";
  problem: string;
  active: boolean;
  createdAt: string | null;
  preview?: string;
}

export interface MaterialsResponse {
  items: Material[];
  agents: AgentKey[];
  kinds: KindKey[];
  extensions: string[];
  maxBytes: number;
  roles: { role: string; materials: number }[];
}

export interface LessonRow {
  id: number;
  title: string;
  role: string;
  batch: string;
  employee: { id: number; name: string; departmentId: number | null; department: string | null; jobTitle: string | null; telegram: boolean };
  status: LessonStatus;
  waitingReason: string;
  durationMinutes: number;
  assignedAt: string | null;
  startedAt: string | null;
  endsAt: string | null;
  testEndsAt: string | null;
  finishedAt: string | null;
  score: number | null;
  passed: boolean | null;
  weak: boolean;
  passScore: number;
  attempt: number;
  problem: string;
  /** The bot's message of the test has not reached the person yet; the minute tick sends it again. */
  unsent: boolean;
  questions: number;
  answered: number;
}

export interface LessonDetail extends LessonRow {
  materials: { id: number; title: string; kind: KindKey; active: boolean }[];
  /** The answer key (each question's material passage) is sent only after the lesson, never to the person who takes
   * it, and only to someone who may read the materials (hr.settings.view); else every `reference` is null. */
  referencesShown: boolean;
  items: {
    seq: number;
    kind: "question" | "situation";
    text: string;
    reference: string | null;
    answer: string;
    verdict: "" | "correct" | "partial" | "wrong" | "ungraded";
    points: number | null;
    feedback: string;
    answeredAt: string | null;
  }[];
}

export interface DepartmentSummary {
  departmentId: number | null;
  department: string | null;
  people: number;
  waiting: number;
  active: number;
  testing: number;
  passed: number;
  weak: number;
  cancelled: number;
  noScore: number;
  avgScore: number | null;
}

export interface LessonOptions {
  employees: { id: number; name: string; departmentId: number | null; department: string | null; jobTitle: string | null; telegram: boolean; openLesson: boolean }[];
  departments: { id: number; name: string }[];
  roles: { role: string; materials: number }[];
  materials: { id: number; title: string; kind: KindKey; role: string }[];
  defaults: { durationMinutes: number; passScore: number; min: number; max: number };
}

export interface AssignInput {
  employeeIds?: number[];
  departmentId?: number;
  role?: string;
  materialIds?: number[];
  durationMinutes: number;
  title?: string;
}

export interface AssignResult {
  created: number[];
  skipped: { employee: number; reason: string }[];
  materials: number;
  durationMinutes: number;
}

const keys = {
  materials: ["hr-materials"] as const,
  lessons: ["hr-lessons"] as const,
};

export function useMaterials() {
  return useQuery({ queryKey: keys.materials, queryFn: () => get<MaterialsResponse>("materials") });
}

export function useUploadMaterial() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ file, ...fields }: { file: File; agent: string; kind: string; role: string; title: string }) =>
      upload<Material>("materials/upload", file, fields),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.materials }),
  });
}

export function useRemoveMaterial() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => post<{ id: number }>(`materials/${id}/remove`),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.materials }),
  });
}

export function useLessons(status: string) {
  return useQuery({ queryKey: [...keys.lessons, "list", status], queryFn: () => get<{ items: LessonRow[] }>("lessons", { status }) });
}

export function useLessonSummary() {
  return useQuery({ queryKey: [...keys.lessons, "summary"], queryFn: () => get<{ departments: DepartmentSummary[] }>("lessons/summary") });
}

export function useLessonOptions(enabled: boolean) {
  return useQuery({ queryKey: [...keys.lessons, "options"], queryFn: () => get<LessonOptions>("lessons/options"), enabled });
}

export function useLessonDetail(id: number | null) {
  return useQuery({ queryKey: [...keys.lessons, "detail", id], queryFn: () => get<LessonDetail>(`lessons/${id}`), enabled: id !== null });
}

export function useAssignLesson() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: AssignInput) => post<AssignResult>("lessons/assign", input),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.lessons }),
  });
}

export function useReassignLesson() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => post<AssignResult>(`lessons/${id}/reassign`),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.lessons }),
  });
}

export function useCancelLesson() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => post<{ id: number; status: LessonStatus }>(`lessons/${id}/cancel`),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.lessons }),
  });
}
