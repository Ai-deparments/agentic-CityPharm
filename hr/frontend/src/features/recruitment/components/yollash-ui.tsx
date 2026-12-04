// Small shared pieces of the Telegram-recruiting pages (bot applications, reserve, queue, card, bot settings).
import { RotateCw } from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { Badge, type BadgeTone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { HttpError } from "@/lib/http";
import { tEnum, useT } from "@/i18n";
import type { CardRow, Decision, InterviewState, Origin, OutreachStatus, Rating } from "../api/yollash-api";
import type { StageKind } from "../data/types";

export const fullName = (person: { firstName: string; lastName: string }) => `${person.firstName} ${person.lastName}`.trim() || "—";

/** "78 / 100", or "—" before the interview is scored. */
export const scoreText = (score: number | null, max: number) => (score === null ? "—" : `${score} / ${max}`);

/** The server's own words when it sent some (Uzbek), else the page's fallback. */
export const errorMessage = (error: unknown, fallback: string) => (error instanceof HttpError && error.message ? error.message : fallback);

/**
 * A link only for http(s) addresses (absolute, or relative to this site); anything else (javascript:, data:, …) that
 * came from an outside page or a candidate stays plain text.
 */
export function safeHref(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url, window.location.origin);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.href : null;
  } catch {
    return null;
  }
}

/** Telegram usernames are 4–32 letters, digits and underscores; only such a name becomes a t.me link. */
export function telegramHref(username: string): string | null {
  const name = username.trim().replace(/^@/, "");
  return /^[A-Za-z0-9_]{4,32}$/.test(name) ? `https://t.me/${name}` : null;
}

const RATING_TONE: Record<Rating, BadgeTone> = { STRONG_NO: "danger", NO: "orange", NOT_SURE: "neutral", YES: "info", EXCELLENT: "success" };
export const RATING_ORDER: Record<Rating, number> = { STRONG_NO: 0, NO: 1, NOT_SURE: 2, YES: 3, EXCELLENT: 4 };

const DECISION_TONE: Record<Exclude<Decision, "">, BadgeTone> = { HIRED: "success", REJECTED: "danger" };
const INTERVIEW_TONE: Record<InterviewState, BadgeTone> = { NONE: "neutral", ACTIVE: "info", DONE: "success" };
const ORIGIN_TONE: Record<Origin, BadgeTone> = { BOT: "violet", TELEGRAM: "info", HH: "orange", SITE: "teal", MANUAL: "neutral" };
const OUTREACH_TONE: Record<OutreachStatus, BadgeTone> = { DRAFT: "neutral", APPROVED: "info", SENDING: "info", SENT: "success", UNKNOWN: "warn", FAILED: "danger", BLOCKED: "warn", CANCELLED: "neutral" };
const STAGE_TONE: Record<StageKind, BadgeTone> = { APPLIED: "neutral", CUSTOM: "info", OFFERED: "warn", HIRED: "success", REJECTED: "danger" };

const Dash = () => <span className="text-ink-3">—</span>;

export function AiRatingBadge({ rating, size }: { rating: Rating | null; size?: "sm" | "md" | "lg" }) {
  if (!rating) return <Dash />;
  return (
    <Badge tone={RATING_TONE[rating]} size={size} caps={false}>
      {tEnum("recruitment.rating", rating)}
    </Badge>
  );
}

export function DecisionBadge({ decision }: { decision: Decision }) {
  return <Badge tone={decision ? DECISION_TONE[decision] : "warn"}>{tEnum("yollash.decision", decision || "PENDING")}</Badge>;
}

export function InterviewBadge({ state }: { state: InterviewState }) {
  return (
    <Badge tone={INTERVIEW_TONE[state]} caps={false}>
      {tEnum("yollash.interview", state)}
    </Badge>
  );
}

export function OriginBadge({ origin }: { origin: Origin }) {
  return (
    <Badge tone={ORIGIN_TONE[origin]} variant="tinted" caps={false}>
      {tEnum("yollash.origin", origin)}
    </Badge>
  );
}

export function OutreachStatusBadge({ status }: { status: OutreachStatus }) {
  return <Badge tone={OUTREACH_TONE[status]}>{tEnum("yollash.outreachStatus", status)}</Badge>;
}

/** «Hozir»: a person asked for this message now — the quiet hours do not hold it (shown while it waits). */
export function HozirBadge() {
  const t = useT();
  return <Badge tone="orange">{t("yollash.outreach.hozirBadge")}</Badge>;
}

export function StageBadge({ kind, name }: { kind: StageKind; name: string }) {
  return (
    <Badge tone={STAGE_TONE[kind]} caps={false}>
      {name}
    </Badge>
  );
}

/** Whether the company may write to this person first: they declined, can be written to, or have no contact left. */
export function ContactBadge({ row }: { row: Pick<CardRow, "contactable" | "declined"> }) {
  const t = useT();
  if (row.declined) return <Badge tone="danger">{t("yollash.contact.declined")}</Badge>;
  if (row.contactable) return <Badge tone="success">{t("yollash.contact.ok")}</Badge>;
  return <Badge tone="neutral">{t("yollash.contact.none")}</Badge>;
}

/** A failed read, with the server's message and a retry. */
export function LoadError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const t = useT();
  return (
    <Alert
      tone="danger"
      title={t("yollash.loadError")}
      action={
        <Button variant="secondary" size="sm" leadingIcon={<RotateCw />} onClick={onRetry}>
          {t("common.action.tryAgain")}
        </Button>
      }
    >
      {error instanceof Error && error.message ? error.message : null}
    </Alert>
  );
}
