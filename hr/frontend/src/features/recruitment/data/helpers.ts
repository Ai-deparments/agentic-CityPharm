import { companyName, employeeById } from "@/lib/directory";
import { t } from "@/i18n";
import type { BadgeTone } from "@/components/ui/badge";
import { candidateName, type Candidate, type Job, type JobStatus, type Stage } from "./types";

export const JOB_STATUS_TONE: Record<JobStatus, BadgeTone> = { ACTIVE: "success", UNACTIVE: "danger", CLOSED: "neutral" };

/** Stage pill tone: Applied / Screening neutral, interviews info, Offered warn, Hired success, Rejected danger. */
export function stageTone(stage: Stage | undefined): BadgeTone {
  if (!stage) return "neutral";
  if (stage.kind === "HIRED" || stage.id === "st-hired") return "success";
  if (stage.kind === "REJECTED" || stage.id === "st-rejected") return "danger";
  if (stage.kind === "OFFERED" || stage.id === "st-offered") return "warn";
  if (/^st-interview/.test(stage.id) || /interview|suhbat/i.test(stage.name)) return "info";
  return "neutral";
}

export const stageName = (stages: readonly Stage[] | undefined, id: string | undefined) => stages?.find((s) => s.id === id)?.name ?? "-";

/** "3 daqiqa oldin", "2 soat oldin", "5 kun oldin" — relative time in Uzbek (the reference's "Created 3m ago"). */
export function timeAgo(iso: string, now = Date.now()): string {
  const diff = Math.max(0, now - new Date(iso).getTime());
  const minutes = Math.floor(diff / 60_000);
  if (minutes < 1) return t("recruitment.time.justNow");
  if (minutes < 60) return t("recruitment.time.minutes", { n: minutes });
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return t("recruitment.time.hours", { n: hours });
  const days = Math.floor(hours / 24);
  if (days < 30) return t("recruitment.time.days", { n: days });
  const months = Math.floor(days / 30);
  if (months < 12) return t("recruitment.time.months", { n: months });
  return t("recruitment.time.years", { n: Math.floor(months / 12) });
}

export const actorName = (id: string) => employeeById(id)?.name ?? t("recruitment.hrTeam");

/** Replaces {{company_name}}, {{candidate_first_name}}, {{candidate_name}}, {{job_title}} in subjects and bodies. */
export function renderTemplate(text: string, candidate: Candidate | null | undefined, job: Job | null | undefined): string {
  const map: Record<string, string> = {
    company_name: companyName(),
    candidate_first_name: candidate?.firstName ?? "",
    candidate_name: candidate ? candidateName(candidate) : "",
    job_title: job?.title ?? "",
  };
  return text.replace(/\{\{\s*(\w+)\s*\}\}/g, (match, key: string) => map[key] ?? match);
}

export const htmlToText = (html: string) =>
  html
    .replace(/<\/(p|div|li|h\d)>/gi, "\n")
    .replace(/<br\s*\/?>/gi, "\n")
    .replace(/<[^>]+>/g, "")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&")
    .trim();
