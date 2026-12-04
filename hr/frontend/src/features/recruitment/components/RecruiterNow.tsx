// The card's first screen (01.12, the owner: «где его телеграм и контакты … на каком этапе он сейчас, и в реальном
// времени что делает с ним рекрутер … всё в одном месте»): where the candidate is in the recruiter's work in one line,
// the Telegram and contacts with the channel the recruiter writes through, «Telegramni topish» when only a phone is
// known, the other cards of the same person, the score and the recruiter's opinion, the invitation and the interview's
// questions with their answers and points. The server reads it all (GET cards/<id>/live, or a card's `now`); the
// page asks again every CARD_LIVE_MS. Plain text only (React escapes it).
import { Link } from "react-router";
import { ExternalLink, Mail, MessageSquareText, Mic, Phone, Search, Send, Users } from "lucide-react";
import { toast } from "sonner";
import { formatDate, formatDateTime } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { t as tt, useT } from "@/i18n";
import type { CardNow, NowInterview, NowInvite, NowOpinion, NowStatus } from "../api/yollash-api";
import { useFindTelegram } from "../api/yollash-hooks";
import { timeAgo } from "../data/helpers";
import { errorMessage, safeHref, telegramHref } from "./yollash-ui";

type T = ReturnType<typeof useT>;
const external = { target: "_blank", rel: "noopener noreferrer" } as const;
const linkClass = "inline-flex items-center gap-1.5 rounded-sm text-brand underline-offset-2 hover:underline";

const DONE = new Set(["hired"]);
const BAD = new Set(["rejected", "declined", "invite_failed", "send_failed", "blocked", "no_contact"]);
const WAIT = new Set(["reschedule", "invite_pending", "draft", "no_telegram", "lookup"]);

/** The day and time of an invitation in words: «03.12.2026, 11:30 · Chilonzor filiali · Jasur». */
function whenOf(s: Pick<NowStatus, "date" | "time" | "office" | "host">): string {
  return [s.date ? formatDate(s.date) + (s.time ? `, ${s.time}` : "") : s.time, s.office, s.host].filter(Boolean).join(" · ");
}

/** The status line in the page's language. */
export function nowSentence(s: NowStatus, t: T = tt): string {
  switch (s.code) {
    case "interviewing":
      return s.k && s.n ? t("yollash.now.status.interviewingK", { k: s.k, n: s.n }) : t("yollash.now.status.interviewing");
    case "invited":
    case "online":
      return t(`yollash.now.status.${s.code}`, { when: whenOf(s) || "—" });
    case "waiting_reply":
      return t("yollash.now.status.waiting_reply", { since: s.at ? formatDateTime(s.at) : "—" });
    default:
      return t(`yollash.now.status.${s.code}` as "yollash.now.status.hired");
  }
}

export function nowTone(code: string): "success" | "danger" | "warn" | "info" {
  if (DONE.has(code)) return "success";
  if (BAD.has(code)) return "danger";
  if (WAIT.has(code)) return "warn";
  return "info";
}

/** One line: where the candidate is, and who wrote last and when. */
export function NowLine({ now, className }: { now: CardNow; className?: string }) {
  const t = useT();
  const s = now.status;
  const link = safeHref(s.meetLink ?? null);
  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={nowTone(s.code)} caps={false}>
          {nowSentence(s, t)}
        </Badge>
      </div>
      {s.requestedDay ? <p className="text-sm font-medium text-ink-2">{t("yollash.now.requestedDay", { day: formatDate(s.requestedDay) })}</p> : null}
      {link ? (
        <a href={link} {...external} className={`${linkClass} text-sm font-semibold`}>
          {t("yollash.now.meetLink")}
          <ExternalLink className="size-3.5" aria-hidden />
        </a>
      ) : null}
      {now.lastTurn?.at ? (
        <p className="text-xs font-medium text-ink-3">
          {t(now.lastTurn.by === "person" ? "yollash.now.lastTurn.person" : "yollash.now.lastTurn.bot", { ago: timeAgo(now.lastTurn.at) })}
        </p>
      ) : null}
    </div>
  );
}

/** Telegram, phone, e-mail, who writes, where they live; the lookup by phone. */
export function NowContacts({ now, candidateId, canEdit = true }: { now: CardNow; candidateId: number; canEdit?: boolean }) {
  const t = useT();
  const find = useFindTelegram();
  const c = now.contacts;
  const tg = c.telegramUsername ? telegramHref(c.telegramUsername) : null;
  const lookup = now.lookup.state;
  const channel =
    c.channel === "ACCOUNT" && c.recruiterUsername
      ? t("yollash.now.channel.ACCOUNTnamed", { name: c.recruiterUsername.replace(/^@/, "") })
      : c.channel
        ? t(`yollash.now.channel.${c.channel}`)
        : t("yollash.now.channel.none");
  const ask = () =>
    find.mutate(candidateId, {
      onSuccess: (out) => toast.success(t(`yollash.now.find.${out.asked ?? "asked"}`)),
      onError: (error) => toast.error(errorMessage(error, t("yollash.now.find.error"))),
    });
  const row = "grid grid-cols-[132px_minmax(0,1fr)] items-start gap-3 text-sm";
  return (
    <div className="flex flex-col gap-3">
      <div className={row}>
        <span className="font-medium text-ink-3">{t("yollash.now.telegram")}</span>
        <span className="flex min-w-0 flex-col gap-2">
          {c.telegramUsername ? (
            tg ? (
              <a href={tg} {...external} className={`${linkClass} font-semibold`}>
                <Send className="size-4" strokeWidth={1.75} aria-hidden />@{c.telegramUsername}
              </a>
            ) : (
              <span className="font-semibold text-ink">@{c.telegramUsername}</span>
            )
          ) : c.telegramKnown ? (
            <span className="font-semibold text-ink">{t("yollash.now.lookup.found")}</span>
          ) : (
            <span className="font-medium text-ink-3">{t("yollash.now.telegramUnknown")}</span>
          )}
          {lookup && lookup !== "closed" && lookup !== "found" ? (
            <span className={cn("text-xs font-medium", lookup === "asked" ? "text-ink-3" : "text-warn")}>{t(`yollash.now.lookup.${lookup}`)}</span>
          ) : null}
          {c.lookupPossible && canEdit && lookup !== "asked" ? (
            <span className="flex flex-col gap-1.5">
              <Button variant="secondary" size="sm" className="self-start" leadingIcon={<Search />} loading={find.isPending} onClick={ask}>
                {t("yollash.now.find")}
              </Button>
              <span className="text-xs font-medium text-ink-3">{t("yollash.now.findHint")}</span>
            </span>
          ) : null}
        </span>
      </div>
      <div className={row}>
        <span className="font-medium text-ink-3">{t("yollash.now.channel")}</span>
        <span className="font-semibold text-ink">{channel}</span>
      </div>
      {c.phone ? (
        <div className={row}>
          <span className="font-medium text-ink-3">{t("common.label.phone")}</span>
          <span className="inline-flex items-center gap-2 font-semibold text-ink">
            <Phone className="size-4 text-ink-3" strokeWidth={1.75} aria-hidden />
            <a href={`tel:${c.phone.replace(/[^\d+]/g, "")}`} className="rounded-sm hover:text-brand">
              {c.phone}
            </a>
          </span>
        </div>
      ) : null}
      {c.email ? (
        <div className={row}>
          <span className="font-medium text-ink-3">{t("common.label.email")}</span>
          <span className="inline-flex min-w-0 items-center gap-2 font-semibold text-ink">
            <Mail className="size-4 shrink-0 text-ink-3" strokeWidth={1.75} aria-hidden />
            <a href={`mailto:${c.email}`} className="truncate rounded-sm hover:text-brand">
              {c.email}
            </a>
          </span>
        </div>
      ) : null}
      {c.residence ? (
        <div className={row}>
          <span className="font-medium text-ink-3">{t("yollash.now.residence")}</span>
          <span className="font-semibold text-ink">{c.residence}</span>
        </div>
      ) : null}
      {c.prefers === "ONLINE" || c.prefers === "OFFICE" ? (
        <div className={row}>
          <span className="font-medium text-ink-3">{t("yollash.now.prefers")}</span>
          <span className="font-semibold text-ink">{t(`yollash.now.prefers.${c.prefers}`)}</span>
        </div>
      ) : null}
    </div>
  );
}

/** «Shu telefon/Telegram bilan yana N nomzod bor» with a link to each (read only: never merged). */
export function NowDuplicates({ now }: { now: CardNow }) {
  const t = useT();
  if (now.duplicates.length === 0) return null;
  return (
    <Alert tone="warn" className="items-start">
      <div className="flex min-w-0 flex-col gap-2">
        <p className="font-semibold">{t("yollash.now.duplicates", { n: now.duplicates.length })}</p>
        <ul className="flex flex-col gap-1">
          {now.duplicates.map((d) => {
            const by = d.by.map((b) => t(`yollash.now.dupBy.${b}`)).join(", ");
            const label = [d.name, d.jobTitle, d.stageName].filter(Boolean).join(" · ");
            return (
              <li key={d.id} className="flex flex-wrap items-center gap-2">
                <Users className="size-4 shrink-0" strokeWidth={1.75} aria-hidden />
                {d.hasCard ? (
                  <Link to={`/recruitment/card/${d.id}`} className="font-semibold underline underline-offset-2">
                    {label}
                  </Link>
                ) : (
                  <span className="font-semibold">{label}</span>
                )}
                {by ? <span className="text-xs font-medium opacity-80">({by})</span> : null}
              </li>
            );
          })}
        </ul>
        <p className="text-xs font-medium opacity-80">{t("yollash.now.duplicatesHint")}</p>
      </div>
    </Alert>
  );
}

/** opinion.py's recommendation codes, said in the page's language. */
const REC = new Set(["invite", "reject", "clarify"]);

/** The recruiter's view of the person (opinion.py): why, strengths, risks, the recommendation. */
export function NowOpinionBlock({ opinion }: { opinion: NowOpinion | null }) {
  const t = useT();
  if (!opinion) return <p className="text-sm font-medium text-ink-3">{t("yollash.now.noOpinion")}</p>;
  const list = (title: string, items: string[]) =>
    items.length ? (
      <div>
        <p className="text-sm font-semibold text-ink">{title}</p>
        <ul className="mt-1 flex list-disc flex-col gap-1 pl-5 text-sm leading-6 text-ink-2">
          {items.map((item, i) => (
            <li key={i} className="break-words">
              {item}
            </li>
          ))}
        </ul>
      </div>
    ) : null;
  return (
    <div className="flex flex-col gap-3">
      {opinion.summary ? <p className="whitespace-pre-wrap break-words text-sm leading-6 text-ink-2">{opinion.summary}</p> : null}
      {list(t("yollash.now.strengths"), opinion.strengths)}
      {list(t("yollash.now.risks"), opinion.risks)}
      {opinion.recommendation ? (
        <p className="text-sm leading-6 text-ink-2">
          <span className="font-semibold text-ink">{t("yollash.now.recommendation")}:</span>{" "}
          {REC.has(opinion.recommendation) ? t(`yollash.now.rec.${opinion.recommendation}` as "yollash.now.rec.invite") : opinion.recommendation}
        </p>
      ) : null}
    </div>
  );
}

/** The invitation: when, where (or online with its link), who meets them, a reschedule asked for. */
export function NowInviteBlock({ invite }: { invite: NowInvite | null }) {
  const t = useT();
  if (!invite) return null;
  const link = safeHref(invite.meetLink);
  const rows: [string, string][] = [
    [t("yollash.now.invite.when"), [invite.date ? formatDate(invite.date) : "", invite.time ?? ""].filter(Boolean).join(", ")],
    [t("yollash.now.invite.where"), invite.mode === "ONLINE" ? t("yollash.now.invite.online") : invite.office],
    [t("yollash.now.invite.host"), invite.host],
    [t("yollash.now.invite.reschedule"), invite.reschedule ?? ""],
  ];
  return (
    <div className="flex flex-col gap-2.5">
      {rows
        .filter(([, value]) => value)
        .map(([label, value]) => (
          <div key={label} className="grid grid-cols-[132px_minmax(0,1fr)] gap-3 text-sm">
            <span className="font-medium text-ink-3">{label}</span>
            <span className="font-semibold text-ink">{value}</span>
          </div>
        ))}
      {invite.requestedDay ? <p className="text-sm font-medium text-ink-2">{t("yollash.now.requestedDay", { day: formatDate(invite.requestedDay) })}</p> : null}
      {link ? (
        <a href={link} {...external} className={`${linkClass} text-sm font-semibold`}>
          {t("yollash.now.meetLink")}
          <ExternalLink className="size-3.5" aria-hidden />
        </a>
      ) : null}
    </div>
  );
}

/** The interview's questions in their order: answered ones with the answer, points and why; the rest greyed. */
export function NowQuestions({ interview }: { interview: NowInterview | null }) {
  const t = useT();
  if (!interview || interview.questions.length === 0) return <p className="text-sm font-medium text-ink-2">{t("yollash.now.noInterview")}</p>;
  const active = interview.status === "ACTIVE";
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm font-medium text-ink-2">{t("yollash.now.interviewProgress", { answered: interview.answered, total: interview.total })}</p>
      <ol className="flex flex-col gap-3">
        {interview.questions.map((q) => {
          const now = active && !q.answered && q.position === interview.current;
          const ViaIcon = q.via === "VOICE" ? Mic : MessageSquareText;
          return (
            <li key={q.position} className={cn("flex flex-col gap-2 rounded-card border p-4", now ? "border-brand" : "border-line", !q.answered && !now && "opacity-70")}>
              <div className="flex items-start justify-between gap-3">
                <p className="min-w-0 whitespace-pre-wrap break-words text-sm font-semibold leading-6 text-ink">
                  {q.position}. {q.question}
                </p>
                {q.answered ? (
                  <span className="shrink-0 whitespace-nowrap rounded-sm bg-subtle px-2.5 py-1 text-sm font-bold tabular-nums text-ink">
                    {q.points ?? "—"} / {q.maxPoints ?? "—"}
                  </span>
                ) : (
                  <Badge size="sm" caps={false} tone={now ? "info" : "neutral"}>
                    {now ? t("yollash.now.askingNow") : t("yollash.now.notAsked")}
                  </Badge>
                )}
              </div>
              {q.answered ? (
                <div className="flex gap-3 rounded-control bg-subtle px-3.5 py-2.5">
                  <ViaIcon className="mt-0.5 size-4 shrink-0 text-ink-3" strokeWidth={1.75} aria-hidden />
                  <p className="min-w-0 whitespace-pre-wrap break-words text-sm leading-6 text-ink">{q.answer || "—"}</p>
                </div>
              ) : null}
              {q.flagged ? <Alert tone="warn" className="py-2">{t("yollash.card.flagged")}</Alert> : null}
              {q.rationale ? (
                <p className="whitespace-pre-wrap break-words text-sm leading-6 text-ink-2">
                  <span className="font-semibold text-ink">{t("yollash.card.rationale")}</span> {q.rationale}
                </p>
              ) : null}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
