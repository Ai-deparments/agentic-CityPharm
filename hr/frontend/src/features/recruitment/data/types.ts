import type { AvatarTint, EmploymentType } from "@/data/people";

export type JobStatus = "ACTIVE" | "UNACTIVE" | "CLOSED";

export const JOB_STATUSES: JobStatus[] = ["ACTIVE", "UNACTIVE", "CLOSED"];

/** What a stage is to the server: the four system stages, or one the company added. */
export type StageKind = "APPLIED" | "CUSTOM" | "OFFERED" | "HIRED" | "REJECTED";

/** What a company's own stage does by itself (by this code, never by its name): "" nothing (HR moves people),
 *  screening — the recruiter's scored candidates land there, interview — a sent interview invitation moves them there. */
export type StageRole = "" | "screening" | "interview";

export const STAGE_ROLES: readonly StageRole[] = ["", "screening", "interview"];

export interface Stage {
  /** The key the UI knows the stage by: "st-applied", "st-offered", "st-hired", "st-rejected" for the system stages. */
  id: string;
  name: string;
  /** Locked stages (Applied, Offered, Hired, Rejected) cannot be renamed, moved or removed. */
  locked: boolean;
  order: number;
  /** From the server; absent in the mock seed. */
  kind?: StageKind;
  /** A custom stage's behaviour; "" for system stages and manual ones. */
  role?: StageRole;
}

export interface Job {
  id: string;
  title: string;
  department: string;
  office: string;
  employmentType: EmploymentType;
  quantity: number;
  closingDate: string | null;
  /** HTML from the rich-text editor. */
  description: string;
  status: JobStatus;
  createdAt: string; // ISO datetime
  /** Employee ids from @/data/people. */
  hiringTeamIds: string[];
  /** Ordered stage ids used by this job's pipeline. */
  stageIds: string[];
}

export type Rating = "STRONG_NO" | "NO" | "NOT_SURE" | "YES" | "EXCELLENT";

/** Display labels come from `tEnum("recruitment.rating", value)`. */
export const RATING_META: { value: Rating; emoji: string }[] = [
  { value: "STRONG_NO", emoji: "\u{1F623}" },
  { value: "NO", emoji: "\u{1F641}" },
  { value: "NOT_SURE", emoji: "\u{1F610}" },
  { value: "YES", emoji: "\u{1F604}" },
  { value: "EXCELLENT", emoji: "\u{1F929}" },
];

export interface CandidateComment {
  id: string;
  authorId: string;
  body: string;
  at: string;
}

/** How a letter went: in Telegram (queued → sent / failed), or only written on the card (no e-mail is sent). */
export type LetterDelivery = "TELEGRAM_QUEUED" | "TELEGRAM_SENT" | "TELEGRAM_FAILED" | "RECORDED";

export interface SentEmail {
  id: string;
  templateId: string | null;
  subject: string;
  body: string;
  sentById: string;
  at: string;
  delivery?: LetterDelivery;
}

export interface Candidate {
  id: string;
  firstName: string;
  lastName: string;
  email: string;
  phone: string;
  jobId: string;
  stageId: string;
  cvName: string | null;
  photoName: string | null;
  attachmentName: string | null;
  /** The server keeps the file's bytes (false: a name only, nothing to download). */
  cvKept?: boolean;
  photoKept?: boolean;
  attachmentKept?: boolean;
  coverLetter: string;
  sourceId: string | null;
  tagIds: string[];
  createdAt: string; // ISO date
  avatarTint: AvatarTint;
  rating: Rating | null;
  evaluationNote: string;
  comments: CandidateComment[];
  emails: SentEmail[];
}

export const candidateName = (c: Pick<Candidate, "firstName" | "lastName">) => `${c.firstName} ${c.lastName}`.trim();

export type ActivityKind = "STAGE_MOVED" | "EMAIL_SENT" | "EVALUATED" | "CREATED" | "COMMENTED";

export interface Activity {
  id: string;
  candidateId: string;
  jobId: string;
  actorId: string;
  kind: ActivityKind;
  fromStageId?: string;
  toStageId?: string;
  reason?: string;
  detail?: string;
  at: string; // ISO datetime
}

export interface Tag {
  id: string;
  name: string;
  kind: "TAG" | "SOURCE";
}

export interface EmailTemplate {
  id: string;
  name: string;
  subject: string;
  stageId: string;
  /** HTML body with {{variables}}. */
  body: string;
  lastModified: string; // ISO date
  /** System templates: name and stage are fixed. */
  locked: boolean;
}

