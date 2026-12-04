// Recruiting through Telegram ("yollash"): bot applications, the outbound reserve, the first-message queue and the bot
// settings — /api/hr/recruitment/* (hrapp/apps/hr/recruitment). Unlike recruitment-api.ts, these endpoints speak in
// numeric ids end to end, so nothing here maps ids to keys.
import { get, post } from "@/lib/http";
import type { JobStatus, StageKind } from "../data/types";

const BASE = "recruitment";

// ---------- Shapes (exactly what the server sends) ----------

export type Origin = "BOT" | "TELEGRAM" | "HH" | "SITE" | "MANUAL";
export type Rating = "STRONG_NO" | "NO" | "NOT_SURE" | "YES" | "EXCELLENT";
export type Decision = "" | "HIRED" | "REJECTED";
export type InterviewState = "NONE" | "ACTIVE" | "DONE";
/** UNKNOWN: the send may have gone (a timeout after Telegram took it) — counts as written to until HR settles it. */
export type OutreachStatus = "DRAFT" | "APPROVED" | "SENDING" | "SENT" | "UNKNOWN" | "FAILED" | "BLOCKED" | "CANCELLED";
export type OutreachMode = "APPROVE" | "AUTO";
export type SourceKind = "TG_CHANNEL" | "TG_GROUP" | "HH_SEARCH" | "OTHER";

export interface CardRow {
  id: number;
  key: string;
  firstName: string;
  lastName: string;
  jobId: number | null;
  jobTitle: string | null;
  stageId: number;
  stageName: string;
  stageKind: StageKind;
  origin: Origin;
  headline: string;
  city: string;
  skills: string;
  score: number | null;
  scoreMax: number;
  aiRating: Rating | null;
  decision: Decision;
  interview: InterviewState;
  createdAt: string;
  tags: string[];
  contactable: boolean;
  declined: boolean;
  /** Outbound: the open vacancy this person was found for (not an application) and why they fit it. */
  vacancyId?: number | null;
  vacancyTitle?: string | null;
  vacancyOpen?: boolean;
  matchReason?: string;
}

export interface Answer {
  position: number;
  question: string;
  criterion: string;
  weight: number;
  answer: string;
  via: "TEXT" | "VOICE";
  points: number | null;
  maxPoints: number;
  rationale: string;
  flagged: boolean;
}

export interface OutreachRow {
  id: number;
  candidateId: number;
  candidateName: string;
  headline: string;
  text: string;
  status: OutreachStatus;
  createdAt: string;
  approvedAt: string | null;
  sentAt: string | null;
  error: string;
  /** a person pressed «Hozir yubor»: it goes in the quiet hours too (the other limits still hold) */
  hozir?: boolean;
  hozirAt?: string | null;
}

export interface CardEvent {
  kind: string;
  at: string;
  detail: string;
}

/** One turn of the conversation with the person (hr_bot_chat.data.talk): the candidate bot's or the company account's.
 * `channel` says which (sent by the server from 01.12; older servers leave it out: then the card's origin tells). */
export interface DialogTurn {
  by: "person" | "bot";
  text: string;
  at: string | null;
  forHr: boolean;
  channel?: "BOT" | "ACCOUNT";
}

export interface CardDetail extends CardRow {
  phone: string;
  email: string;
  telegramUsername: string;
  externalUrl: string;
  summary: string;
  age: number | null;
  gender: string;
  language: string;
  consentAt: string | null;
  onboarding: { status: "" | "STARTED" | "PENDING" | "FAILED"; link: string; note: string };
  rejectReason: string;
  answers: Answer[];
  outreach: OutreachRow[];
  events: CardEvent[];
  /** the conversation (empty when there is none, or the chat was forgotten) */
  dialog?: DialogTurn[];
  /** the card's first screen (01.12): the same as GET cards/<id>/live; older servers leave it out */
  now?: CardNow;
}

// ---------- The card's first screen (01.12): everything about the recruiter's work in one place ----------

/** Where the candidate is in the recruiter's work: a code and its facts (hrapp/.../yollash/holat.py `status`). */
export type NowCode =
  | "hired" | "rejected" | "declined" | "reschedule" | "invited" | "online" | "invite_failed" | "invite_sending"
  | "invite_pending" | "interviewing" | "interview_done" | "details" | "talking" | "replied" | "waiting_reply"
  | "writing_first" | "queued" | "draft" | "send_failed" | "blocked" | "lookup" | "no_telegram" | "no_contact"
  | "not_written";

export interface NowStatus {
  code: NowCode;
  at?: string;
  k?: number;
  n?: number;
  date?: string;
  time?: string;
  office?: string;
  host?: string;
  mode?: string;
  meetLink?: string;
  requestedDay?: string;
  by?: string;
  step?: string;
  why?: string;
  now?: boolean;
  lookup?: string;
}

export interface NowQuestion {
  position: number;
  question: string;
  criterion: string;
  weight: number | null;
  answered: boolean;
  answer: string;
  via: "TEXT" | "VOICE" | null;
  points: number | null;
  maxPoints: number | null;
  rationale: string;
  flagged: boolean;
}

export interface NowInterview {
  id: number;
  status: "ACTIVE" | "DONE" | "ABANDONED";
  startedAt: string | null;
  finishedAt: string | null;
  current: number;
  total: number;
  answered: number;
  questions: NowQuestion[];
}

export interface NowInvite {
  id: number;
  status: string;
  office: string;
  host: string;
  date: string | null;
  time: string | null;
  sentAt: string | null;
  by: string;
  error: string;
  /** from the online-interview change (the online-interview line): null until the server has them */
  mode: "OFFICE" | "ONLINE" | null;
  meetLink: string | null;
  requestedDay: string | null;
  reschedule: string | null;
}

export interface NowOpinion {
  strengths: string[];
  risks: string[];
  recommendation: string;
  summary: string;
  at: string;
}

export interface NowDuplicate {
  id: number;
  name: string;
  jobTitle: string | null;
  stageName: string | null;
  hasCard: boolean;
  origin: Origin | null;
  by: ("phone" | "telegram")[];
}

export type LookupState = "" | "asked" | "found" | "not_found" | "skipped" | "closed";

export interface CardNow {
  candidateId: number;
  hasCard: boolean;
  refreshSeconds: number;
  contacts: {
    phone: string;
    email: string;
    telegramUsername: string;
    telegramKnown: boolean;
    channel: "BOT" | "ACCOUNT" | null;
    recruiterUsername: string;
    /** from the other change: where they live, online or office (empty until the server has them) */
    residence: string;
    prefers: string;
    lookupPossible: boolean;
  };
  status: NowStatus;
  lastTurn: { by: "person" | "bot"; at: string | null } | null;
  dialog: DialogTurn[];
  interview: NowInterview | null;
  score: number | null;
  scoreMax: number;
  opinion: NowOpinion | null;
  invite: NowInvite | null;
  lookup: { state: LookupState; at: string | null; username: string };
  duplicates: NowDuplicate[];
  declined: boolean;
}

/** GET cards/<id>/live: the same, for any candidate (also one without a recruiting card), with who they are. */
export interface CardLive extends CardNow {
  id: number;
  name: string;
  jobTitle: string | null;
  stageName: string | null;
  stageKind: StageKind | null;
  aiRating: Rating | null;
  passScore: number;
  origin: Origin | null;
  outreach: OutreachRow[];
  /** only in the answer of «Telegramni topish» */
  asked?: "asked" | "already" | "known";
}

export const getCardLive = (id: number | string) => get<CardLive>(`${BASE}/cards/${encodeURIComponent(String(id))}/live`);
/** «Telegramni topish»: the recruiter account looks the phone up on its next beat; 409 no_phone without a number. */
export const findTelegram = (id: number | string) => post<CardLive>(`${BASE}/cards/${encodeURIComponent(String(id))}/telegram`, {});

export interface Limits {
  perHour: number;
  perDay: number;
  sentLastHour: number;
  sentToday: number;
  quietNow: boolean;
}

export interface BotSettings {
  outreachMode: OutreachMode;
  perHour: number;
  perDay: number;
  hardPerHour: number;
  hardPerDay: number;
  quietFrom: string;
  quietTo: string;
  /** HR's switches (27.11): the quiet window and the hard night 22:00–08:00 hold first messages while on */
  quietOn: boolean;
  hardNightOn: boolean;
  retentionDays: number;
  passScore: number;
  botConfigured: boolean;
  botEnvVar: string;
  accountConfigured: boolean;
  accountEnvVars: string[];
  telethonInstalled: boolean;
  hhConfigured: boolean;
  /** HR's one switch of the Telegram search (30.11, off by default): off = the reserve is searched on hh.uz only */
  tgSearchOn: boolean;
  /** who switched it last (the web account's name, "" = nobody yet) and when (ISO, null = never) */
  tgSearchChangedBy: string;
  tgSearchChangedAt: string | null;
  /** the recruiter's everyday words (04.12): at most one a message, address words only when the name says it */
  recruiterWords: RecruiterWords;
  /** the company's competitors: after the interview the code checks the places a candidate worked against them */
  competitors: Competitor[];
  /** the company's own online-meeting link («Onlayn uchrashuvga chaqirish»); "" = a Google Meet room per interview */
  meetLink: string;
}

export interface RecruiterWords {
  uz: string[];
  ru: string[];
  address: string[];
}

export interface Competitor {
  name: string;
  variants: string[];
}

export type BotSettingsInput = Partial<Pick<BotSettings, "outreachMode" | "perHour" | "perDay" | "quietFrom" | "quietTo" | "quietOn" | "hardNightOn" | "retentionDays" | "passScore" | "tgSearchOn" | "recruiterWords" | "competitors" | "meetLink">>;

export interface Source {
  id: number;
  kind: SourceKind;
  handle: string;
  title: string;
  enabled: boolean;
  note: string;
  joined: boolean;
  lastCheckedAt: string | null;
}

export interface SourceInput {
  kind: SourceKind;
  handle: string;
  title?: string;
  note?: string;
}

/** A vacancy for the selects, with the numeric id these endpoints take (the main job list only keeps the key). */
export interface JobOption {
  id: number;
  title: string;
  status: JobStatus;
}

interface Items<T> {
  items: T[];
}

// ---------- Bot applications (inbound) ----------

export type InboundStatus = "" | "pending" | "hired" | "rejected";

export interface InboundParams {
  jobId?: number;
  status?: InboundStatus;
  search?: string;
}

export async function listInbound(params: InboundParams = {}): Promise<CardRow[]> {
  const { items } = await get<Items<CardRow>>(`${BASE}/inbound`, { jobId: params.jobId, status: params.status, search: params.search?.trim() });
  return items;
}

// ---------- Reserve (outbound candidates) ----------

export interface ReserveParams {
  search?: string;
  origin?: Origin | "";
  city?: string;
  skill?: string;
  /** a vacancy id, or "none" for the people found before the vacancy rule (19.11) */
  vacancyId?: string;
}

export interface ReserveVacancy {
  id: number | null;
  title: string | null;
  open: boolean;
  count: number;
}

export interface ReserveList {
  items: CardRow[];
  cities: string[];
  vacancies?: ReserveVacancy[];
  openVacancies?: { id: number; title: string; place: string }[];
  searchPaused?: string;
}

export async function listReserve(params: ReserveParams = {}): Promise<ReserveList> {
  return get<ReserveList>(`${BASE}/reserve`, {
    vacancyId: params.vacancyId,
    search: params.search?.trim(),
    origin: params.origin,
    city: params.city,
    skill: params.skill?.trim(),
  });
}

// ---------- Candidate card ----------

export const getCard = (id: number) => get<CardDetail>(`${BASE}/cards/${id}`);

export const decideCard = (id: number, decision: "hire" | "reject", reason?: string) =>
  post<CardDetail>(`${BASE}/cards/${id}/decide`, reason ? { decision, reason } : { decision });

/** Moves a reserve candidate into a vacancy pipeline. */
export const assignCard = (id: number, jobId: number) => post<CardDetail>(`${BASE}/cards/${id}/assign`, { jobId });

/** Prepares a first-message draft; 409 {error, code} when the person declined, was already written to, or has no Telegram. */
export const draftMessage = (id: number) => post<OutreachRow>(`${BASE}/cards/${id}/draft`, {});

/** HR's «Rad etdi»: the person said no (in the conversation, or some other way) — never written to again. A reserve
 * card is deleted at once (`deleted`); an applicant's card stays and comes back as it now is. */
export type DeclinedAnswer = CardDetail | { id: number; deleted: true };
export const markDeclined = (id: number) => post<DeclinedAnswer>(`${BASE}/cards/${id}/declined`, {});

// ---------- Outreach queue ----------

export interface OutreachList {
  items: OutreachRow[];
  limits: Limits;
  mode: OutreachMode;
}

export const listOutreach = (status?: OutreachStatus) => get<OutreachList>(`${BASE}/outreach`, { status });
export const approveOutreach = (ids: number[]) => post<{ approved: number }>(`${BASE}/outreach/approve`, { ids });
/** «Hozir yubor / Отправить сейчас»: approved if a draft, and sent as soon as the limits allow — at night too. */
export const sendNowOutreach = (ids: number[]) => post<{ sent_now: number }>(`${BASE}/outreach/hozir`, { ids });
export const cancelOutreach = (ids: number[]) => post<{ cancelled: number }>(`${BASE}/outreach/cancel`, { ids });
/** HR settles sends whose outcome is unknown. `kept`: not delivered was asked, but the person answered after it. */
export interface Settled {
  settled: number;
  kept: number;
}
export const settleOutreach = ({ ids, delivered }: { ids: number[]; delivered: boolean }) =>
  post<Settled>(`${BASE}/outreach/${delivered ? "delivered" : "undelivered"}`, { ids });

// ---------- Bot settings and sources ----------

export const getBotSettings = () => get<BotSettings>(`${BASE}/bot/settings`);
export const saveBotSettings = (input: BotSettingsInput) => post<BotSettings>(`${BASE}/bot/settings`, input);

export async function listSources(): Promise<Source[]> {
  const { items } = await get<Items<Source>>(`${BASE}/sources`);
  return items;
}
export const createSource = (input: SourceInput) => post<Source>(`${BASE}/sources/create`, input);
export const toggleSource = (id: number) => post<Source>(`${BASE}/sources/${id}/toggle`, {});
export const deleteSource = (id: number) => post<{ ok: true }>(`${BASE}/sources/${id}/delete`, {});

// ---------- The interview invitation (2026-11-27): the same send as the HR bot's buttons ----------
export interface InviteHost { id: number; name: string; hasPhoto: boolean }
export interface InviteOffice {
  id: number; name: string; address: string; latitude: number | null; longitude: number | null; directions: string;
  hasImage: boolean; hasVideo: boolean; hostsAreFallback: boolean; hosts: InviteHost[];
}
export interface InviteDay { date: string; uz: string; ru: string; slots: string[] }
export interface InviteBrief { id: number; status: string; office: string; host: string; date: string | null; time: string | null }
export interface InviteOptions {
  offices: InviteOffice[]; days: InviteDay[]; open: { status: string; by: string } | null; sent: InviteBrief | null;
  /** who meets the candidate by default: the first of the vacancy's hiring team (Job.hiring_team), when the server
   * sends it and they are among a branch's hosts; absent or null = the branch's first host, as before (01.12) */
  defaultHostId?: number | null;
}
export interface InvitePart { kind: string; method: string; text?: string; caption?: string; latitude?: number; longitude?: number; title?: string; address?: string }
export interface InviteBody { officeId: number; hostId: number; date: string; time: string; reschedule?: boolean; preview?: boolean }
export interface InviteAnswer { invite?: InviteBrief; preview: InvitePart[]; language: string }
export const inviteOptions = (id: number) => get<InviteOptions>(`${BASE}/cards/${id}/invite-options`);
export const inviteCard = (id: number, body: InviteBody) => post<InviteAnswer>(`${BASE}/cards/${id}/invite`, body);

// ---------- «Darslar / Уроки»: what the recruiter learnt from its own dialogs ----------

export type LessonStatus = "PROPOSED" | "ACCEPTED" | "REJECTED" | "OFF";
export type LessonAction = "accept" | "reject" | "off" | "on";
export interface Lesson {
  id: number;
  rule: string;
  example: string;
  status: LessonStatus;
  /** The code's signals the lesson came from: silent, asked_again, annoyed, refused, long, hr_overrode. */
  signals: string[];
  auto: boolean;
  candidateId: number | null;
  candidateName: string;
  chatId: number | null;
  createdAt: string | null;
  decidedAt: string | null;
}
export interface LessonList {
  items: Lesson[];
  active: number;
  activeMax: number;
  /** «Accept lessons myself»: off by default. */
  auto: boolean;
  ranAt: string | null;
}
export const listLessons = (status?: LessonStatus) => get<LessonList>(`${BASE}/lessons`, { status });
export const actOnLesson = ({ id, action }: { id: number; action: LessonAction }) => post<Lesson>(`${BASE}/lessons/${id}/${action}`, {});
export const saveLessonsAuto = (auto: boolean) => post<LessonList>(`${BASE}/lessons`, { auto });

// ---------- Vacancies for the selects ----------

export async function listJobOptions(): Promise<JobOption[]> {
  const { items } = await get<Items<{ id: number; title: string; status: JobStatus }>>(`${BASE}/jobs`);
  return items.map((job) => ({ id: job.id, title: job.title, status: job.status }));
}
