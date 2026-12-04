// The recruiter's conversation with a candidate in one feed (01.12): the first message the company account sent
// (hr_outreach_message), the conversation after it (hr_bot_chat talk: the candidate bot's or the account's, by role
// and time) and — in the drawer — the e-mails sent from templates, each marked with its channel. Read-only.
import { Badge } from "@/components/ui/badge";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import type { CardDetail } from "../api/yollash-api";
import type { SentEmail } from "../data/types";
import { htmlToText } from "../data/helpers";

type Channel = "BOT" | "ACCOUNT" | "EMAIL";

interface TalkItem {
  key: string;
  at: string | null;
  from: "recruiter" | "candidate";
  channel: Channel;
  text: string;
  subject?: string;
  first?: boolean;
  forHr?: boolean;
}

const CHANNEL_TONE = { BOT: "violet", ACCOUNT: "info", EMAIL: "teal" } as const;
const DELIVERED = new Set(["SENT", "UNKNOWN"]);

const stamp = (at: string | null) => {
  const ms = at ? Date.parse(at) : NaN;
  return Number.isNaN(ms) ? Number.POSITIVE_INFINITY : ms;
};

/** Everything said, oldest first (a turn without a time keeps its place after the dated ones). */
export function talkItems(card: Pick<CardDetail, "origin" | "outreach" | "dialog"> | undefined, emails: readonly SentEmail[] = []): TalkItem[] {
  const items: TalkItem[] = [];
  for (const row of card?.outreach ?? []) {
    if (!DELIVERED.has(row.status)) continue; // a draft or a refused one never reached the person
    items.push({ key: `o${row.id}`, at: row.sentAt ?? row.createdAt, from: "recruiter", channel: "ACCOUNT", text: row.text, first: true });
  }
  (card?.dialog ?? []).forEach((turn, index) => {
    const channel: Channel = turn.channel ?? (card?.origin === "BOT" ? "BOT" : "ACCOUNT");
    items.push({ key: `d${index}`, at: turn.at, from: turn.by === "person" ? "candidate" : "recruiter", channel, text: turn.text, forHr: turn.forHr });
  });
  for (const mail of emails) {
    items.push({ key: `e${mail.id}`, at: mail.at, from: "recruiter", channel: "EMAIL", text: htmlToText(mail.body), subject: mail.subject });
  }
  return items.map((item, order) => ({ item, order })).sort((a, b) => stamp(a.item.at) - stamp(b.item.at) || a.order - b.order).map((x) => x.item);
}

export function RecruiterTalk({ card, emails = [], className }: { card: Pick<CardDetail, "origin" | "outreach" | "dialog"> | undefined; emails?: readonly SentEmail[]; className?: string }) {
  const t = useT();
  const items = talkItems(card, emails);
  const answered = items.some((item) => item.from === "candidate");

  if (items.length === 0) {
    return <p className={cn("text-sm font-medium text-ink-2", className)}>{t("yollash.talk.nobodyWrote")}</p>;
  }
  return (
    <div className={cn("flex flex-col gap-3", className)}>
      <ol className="flex flex-col gap-3" aria-label={t("yollash.talk.title")}>
        {items.map((item) => {
          const mine = item.from === "candidate";
          return (
            <li key={item.key} className={cn("flex", mine ? "justify-start" : "justify-end")}>
              <div className={cn("flex max-w-[88%] min-w-0 flex-col gap-1.5 rounded-card border px-4 py-3", mine ? "border-line bg-surface" : "border-transparent bg-subtle")}>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs font-medium text-ink-3">
                  <span className="font-semibold text-ink-2">{mine ? t("yollash.talk.candidate") : t("yollash.talk.recruiter")}</span>
                  <Badge size="sm" caps={false} tone={CHANNEL_TONE[item.channel]}>
                    {t(`yollash.talk.channel.${item.channel}` as "yollash.talk.channel.BOT")}
                  </Badge>
                  {item.first ? <Badge size="sm" caps={false} tone="neutral">{t("yollash.talk.first")}</Badge> : null}
                  {item.forHr ? <Badge size="sm" caps={false} tone="warn">{t("yollash.talk.forHr")}</Badge> : null}
                  {item.at ? <span>{formatDateTime(item.at)}</span> : null}
                </div>
                {item.subject ? <p className="text-sm font-semibold text-ink">{item.subject}</p> : null}
                <p className="whitespace-pre-wrap break-words text-sm leading-6 text-ink">{item.text}</p>
              </div>
            </li>
          );
        })}
      </ol>
      {answered ? null : <p className="text-sm font-medium text-ink-3">{t("yollash.talk.noReply")}</p>}
    </div>
  );
}
