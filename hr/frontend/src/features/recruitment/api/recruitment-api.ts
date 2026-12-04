// The only place in the feature that talks to the server: /api/hr/recruitment/* (hrapp/apps/hr/recruitment).
//
// Ids: the server sends numeric ids (`id`, `jobId`, …) and, next to each, the key the UI knows a row by (`key`,
// `jobKey`, …): the seed alias when the row has one ("st-rejected", "tpl-auto-confirmation", "emp-020"), else the id as
// text. The UI's `id` fields are those keys (strings, as before), and the server takes either in addresses and bodies.
import { HttpError, download, get, post, upload } from "@/lib/http";
import type { AvatarTint, EmploymentType } from "@/data/people";
import type { Activity, ActivityKind, Candidate, CandidateComment, EmailTemplate, Job, JobStatus, Rating, SentEmail, Stage, StageKind, StageRole, Tag } from "../data/types";

const BASE = "recruitment";
const at = (id: string) => encodeURIComponent(id);

interface Items<T> {
  items: T[];
}

/** undefined for a 404 (the row is gone, or out of the caller's reach), as the mock's `get` answered. */
async function orNothing<T>(request: Promise<T>): Promise<T | undefined> {
  try {
    return await request;
  } catch (error) {
    if (error instanceof HttpError && error.status === 404) return undefined;
    throw error;
  }
}

// ---------- The server's shapes ----------

interface WireStage {
  id: number;
  key: string;
  name: string;
  kind: StageKind;
  role?: StageRole;
  locked: boolean;
  order: number;
}

interface WireJob {
  id: number;
  key: string;
  title: string;
  department: string;
  office: string;
  employmentType: EmploymentType;
  quantity: number;
  closingDate: string | null;
  description: string;
  status: JobStatus;
  createdAt: string;
  hiringTeamKeys: string[];
  stageKeys: string[];
  candidateCount?: number;
  preview?: { id: number; key: string; firstName: string; lastName: string; avatarTint: AvatarTint }[];
}

interface WireCandidate {
  id: number;
  key: string;
  firstName: string;
  lastName: string;
  email: string;
  phone: string;
  jobKey: string;
  stageKey: string;
  cvName: string | null;
  photoName: string | null;
  attachmentName: string | null;
  cvKept?: boolean;
  photoKept?: boolean;
  attachmentKept?: boolean;
  coverLetter: string;
  sourceKey: string | null;
  tagKeys: string[];
  createdAt: string;
  avatarTint: AvatarTint;
  rating: Rating | null;
  evaluationNote: string;
  comments: { id: number; key: string; authorKey: string | null; body: string; at: string }[];
  emails: { id: number; templateKey: string | null; subject: string; body: string; sentByKey: string | null; at: string; delivery?: string }[];
}

interface WireActivity {
  id: number;
  key: string;
  candidateKey: string;
  jobKey: string;
  actorKey: string | null;
  kind: ActivityKind;
  fromStageKey: string | null;
  toStageKey: string | null;
  reason: string | null;
  detail: string | null;
  at: string;
}

interface WireTag {
  id: number;
  key: string;
  name: string;
  kind: Tag["kind"];
  candidateCount: number;
}

interface WireTemplate {
  id: number;
  key: string;
  name: string;
  subject: string;
  stageKey: string;
  body: string;
  lastModified: string;
  locked: boolean;
}

const toStage = (s: WireStage): Stage => ({ id: s.key, name: s.name, locked: s.locked, order: s.order, kind: s.kind, role: s.role ?? "" });

const toJob = (j: WireJob): Job => ({
  id: j.key,
  title: j.title,
  department: j.department,
  office: j.office,
  employmentType: j.employmentType,
  quantity: j.quantity,
  closingDate: j.closingDate,
  description: j.description,
  status: j.status,
  createdAt: j.createdAt,
  hiringTeamIds: j.hiringTeamKeys,
  stageIds: j.stageKeys,
});

// Someone without an HR profile (the owner's account) has no employee key: "" shows as the HR team.
const toComment = (c: WireCandidate["comments"][number]): CandidateComment => ({ id: c.key, authorId: c.authorKey ?? "", body: c.body, at: c.at });

const toEmail = (e: WireCandidate["emails"][number]): SentEmail => ({
  id: String(e.id),
  templateId: e.templateKey,
  subject: e.subject,
  body: e.body,
  sentById: e.sentByKey ?? "",
  at: e.at,
  delivery: (e.delivery ?? "RECORDED") as SentEmail["delivery"],
});

const toCandidate = (c: WireCandidate): Candidate => ({
  id: c.key,
  firstName: c.firstName,
  lastName: c.lastName,
  email: c.email,
  phone: c.phone,
  jobId: c.jobKey,
  stageId: c.stageKey,
  cvName: c.cvName,
  photoName: c.photoName,
  attachmentName: c.attachmentName,
  cvKept: Boolean(c.cvKept),
  photoKept: Boolean(c.photoKept),
  attachmentKept: Boolean(c.attachmentKept),
  coverLetter: c.coverLetter,
  sourceId: c.sourceKey,
  tagIds: c.tagKeys,
  createdAt: c.createdAt,
  avatarTint: c.avatarTint,
  rating: c.rating,
  evaluationNote: c.evaluationNote,
  comments: c.comments.map(toComment),
  emails: c.emails.map(toEmail),
});

const toActivity = (a: WireActivity): Activity => ({
  id: a.key,
  candidateId: a.candidateKey,
  jobId: a.jobKey,
  actorId: a.actorKey ?? "",
  kind: a.kind,
  fromStageId: a.fromStageKey ?? undefined,
  toStageId: a.toStageKey ?? undefined,
  reason: a.reason ?? undefined,
  detail: a.detail ?? undefined,
  at: a.at,
});

const toTag = (t: WireTag): TagWithCount => ({ id: t.key, name: t.name, kind: t.kind, candidateCount: t.candidateCount });

const toTemplate = (t: WireTemplate): EmailTemplate => ({
  id: t.key,
  name: t.name,
  subject: t.subject,
  stageId: t.stageKey,
  body: t.body,
  lastModified: t.lastModified,
  locked: t.locked,
});

// ---------- Jobs ----------

export interface JobWithStats extends Job {
  candidateCount: number;
  /** First three candidates, for the avatar stack. */
  preview: Pick<Candidate, "id" | "firstName" | "lastName" | "avatarTint">[];
}

export interface ListJobsParams {
  search?: string;
}

export async function listJobs(params: ListJobsParams = {}): Promise<JobWithStats[]> {
  const { items } = await get<Items<WireJob>>(`${BASE}/jobs`, { search: params.search?.trim() });
  return items.map((job) => ({
    ...toJob(job),
    candidateCount: job.candidateCount ?? 0,
    preview: (job.preview ?? []).map((c) => ({ id: c.key, firstName: c.firstName, lastName: c.lastName, avatarTint: c.avatarTint })),
  }));
}

export async function getJob(id: string): Promise<Job | undefined> {
  const job = await orNothing(get<WireJob>(`${BASE}/jobs/${at(id)}`));
  return job && toJob(job);
}

export interface JobInput {
  title: string;
  department: string;
  office: string;
  employmentType: Job["employmentType"];
  quantity: number;
  closingDate: string | null;
  description: string;
  hiringTeamIds: string[];
  stageIds: string[];
}

export async function createJob(input: JobInput): Promise<Job> {
  return toJob(await post<WireJob>(`${BASE}/jobs/create`, input));
}

export async function updateJob(id: string, patch: Partial<JobInput>): Promise<Job> {
  return toJob(await post<WireJob>(`${BASE}/jobs/${at(id)}/update`, patch));
}

export async function updateJobStatus(id: string, status: JobStatus): Promise<Job> {
  return toJob(await post<WireJob>(`${BASE}/jobs/${at(id)}/status`, { status }));
}

/** The job's candidates, links and timeline go with it (the server removes them together). */
export async function deleteJob(id: string): Promise<void> {
  await post(`${BASE}/jobs/${at(id)}/delete`);
}

// ---------- Stages ----------

export async function listStages(): Promise<Stage[]> {
  const { items } = await get<Items<WireStage>>(`${BASE}/stages`);
  return items.map(toStage).sort((a, b) => a.order - b.order);
}

/** A new custom stage goes before Offered, and every job's pipeline picks it up there (server side). */
export async function createStage(name: string): Promise<Stage> {
  return toStage(await post<WireStage>(`${BASE}/stages/create`, { name }));
}

export async function renameStage(id: string, name: string, role?: StageRole): Promise<Stage> {
  return toStage(await post<WireStage>(`${BASE}/stages/${at(id)}/rename`, role === undefined ? { name } : { name, role }));
}

/** A system stage is refused (409); a removed stage's candidates step back to the stage before it. */
export async function deleteStage(id: string): Promise<void> {
  await post(`${BASE}/stages/${at(id)}/delete`);
}

export async function reorderStages(orderedIds: string[]): Promise<Stage[]> {
  const { items } = await post<Items<WireStage>>(`${BASE}/stages/reorder`, { orderedIds });
  return items.map(toStage).sort((a, b) => a.order - b.order);
}

// ---------- Candidates ----------

export interface ListCandidatesParams {
  jobId?: string;
  search?: string;
  stageId?: string;
  office?: string;
  from?: string;
  to?: string;
}

/** List rows carry no comments or e-mails (`getCandidate` does). */
export async function listCandidates(params: ListCandidatesParams = {}): Promise<Candidate[]> {
  const { items } = await get<Items<WireCandidate>>(`${BASE}/candidates`, { ...params, search: params.search?.trim() });
  return items.map(toCandidate);
}

export async function getCandidate(id: string): Promise<Candidate | undefined> {
  const candidate = await orNothing(get<WireCandidate>(`${BASE}/candidates/${at(id)}`));
  return candidate && toCandidate(candidate);
}

export interface CandidateInput {
  firstName: string;
  lastName: string;
  email: string;
  phone: string;
  jobId: string;
  sourceId: string | null;
  coverLetter: string;
  cvName: string | null;
  photoName: string | null;
  attachmentName: string | null;
}

export async function createCandidate(input: CandidateInput): Promise<Candidate> {
  return toCandidate(await post<WireCandidate>(`${BASE}/candidates/create`, input));
}

/** Bulk CV upload: one request per file (multipart); the server checks the file, makes the candidate from its name
 *  ("Jane_Doe.pdf" → Jane Doe) and keeps the CV's bytes. A refused file stops the rest (the error says which). */
export async function bulkCreateCandidates(files: readonly File[], jobId: string): Promise<Candidate[]> {
  const made: Candidate[] = [];
  for (const file of files) made.push(toCandidate(await upload<WireCandidate>(`${BASE}/candidates/from-cv`, file, { jobId })));
  return made;
}

export type CandidateFileKind = "cv" | "photo" | "attachment";

/** A candidate's CV / photo / attachment itself (multipart), replacing the kind's earlier file. */
export async function uploadCandidateFile(id: string, kind: CandidateFileKind, file: File): Promise<Candidate> {
  return toCandidate(await upload<WireCandidate>(`${BASE}/candidates/${at(id)}/files/${kind}/upload`, file));
}

/** The file's bytes, saved to the person's computer (404 when only its name is known). */
export async function downloadCandidateFile(id: string, kind: CandidateFileKind, name: string): Promise<void> {
  await download(`${BASE}/candidates/${at(id)}/files/${kind}/download`, name);
}

export async function updateCandidate(id: string, patch: Partial<CandidateInput>): Promise<Candidate> {
  return toCandidate(await post<WireCandidate>(`${BASE}/candidates/${at(id)}/update`, patch));
}

export async function deleteCandidate(id: string): Promise<void> {
  await post(`${BASE}/candidates/${at(id)}/delete`);
}

export async function moveCandidate(id: string, toStageId: string, reason?: string): Promise<Candidate> {
  return toCandidate(await post<WireCandidate>(`${BASE}/candidates/${at(id)}/move`, { toStageId, reason: reason ?? "" }));
}

export async function submitEvaluation(id: string, rating: Rating, note: string): Promise<Candidate> {
  return toCandidate(await post<WireCandidate>(`${BASE}/candidates/${at(id)}/evaluate`, { rating, note }));
}

export async function addComment(id: string, body: string): Promise<Candidate> {
  return toCandidate(await post<WireCandidate>(`${BASE}/candidates/${at(id)}/comment`, { body }));
}

/** Sending records the letter on the candidate; the server does not deliver mail yet. */
export async function sendEmail(id: string, input: { templateId: string | null; subject: string; body: string }): Promise<Candidate> {
  return toCandidate(await post<WireCandidate>(`${BASE}/candidates/${at(id)}/email`, input));
}

// ---------- Activity ----------

export async function listActivities(params: { candidateId?: string; jobId?: string }): Promise<Activity[]> {
  const { items } = await get<Items<WireActivity>>(`${BASE}/activities`, params);
  return items.map(toActivity);
}

// ---------- Tags & sources ----------

export interface TagWithCount extends Tag {
  candidateCount: number;
}

export async function listTags(kind: Tag["kind"]): Promise<TagWithCount[]> {
  const { items } = await get<Items<WireTag>>(`${BASE}/tags`, { kind });
  return items.map(toTag);
}

export async function createTag(kind: Tag["kind"], name: string): Promise<Tag> {
  return toTag(await post<WireTag>(`${BASE}/tags/create`, { kind, name }));
}

export async function renameTag(id: string, name: string): Promise<Tag> {
  return toTag(await post<WireTag>(`${BASE}/tags/${at(id)}/rename`, { name }));
}

export async function deleteTag(id: string): Promise<void> {
  await post(`${BASE}/tags/${at(id)}/delete`);
}

// ---------- Email templates ----------

export async function listTemplates(params: { stageId?: string; search?: string } = {}): Promise<EmailTemplate[]> {
  const { items } = await get<Items<WireTemplate>>(`${BASE}/templates`, { ...params, search: params.search?.trim() });
  return items.map(toTemplate);
}

export interface TemplateInput {
  name: string;
  stageId: string;
  subject: string;
  body: string;
}

export async function createTemplate(input: TemplateInput): Promise<EmailTemplate> {
  return toTemplate(await post<WireTemplate>(`${BASE}/templates/create`, input));
}

export async function updateTemplate(id: string, patch: Partial<TemplateInput>): Promise<EmailTemplate> {
  return toTemplate(await post<WireTemplate>(`${BASE}/templates/${at(id)}/update`, patch));
}

/** A system template is refused (409). */
export async function deleteTemplate(id: string): Promise<void> {
  await post(`${BASE}/templates/${at(id)}/delete`);
}
