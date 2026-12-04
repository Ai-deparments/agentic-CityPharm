import { CheckCheck } from "lucide-react";
import { differenceInMinutes, parseISO } from "date-fns";
import { Avatar, Skeleton } from "@/components/ui";
import { employeeById } from "@/data/people";
import { t, useT } from "@/i18n";
import { cn } from "@/lib/cn";
import type { ConversationSummary } from "../api/messages";
import { ME, type Message } from "../data/messages";

/** "Hozirgina", "45 daqiqa oldin", "3 soat oldin", "2 kun oldin" — the list-row timestamp of frame 129. */
export function agoLabel(iso: string) {
  const minutes = Math.max(0, differenceInMinutes(new Date(), parseISO(iso)));
  if (minutes < 1) return t("messages.time.justNow");
  if (minutes < 60) return t("messages.time.minutesAgo", { n: minutes });
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return t("messages.time.hoursAgo", { n: hours });
  return t("messages.time.daysAgo", { n: Math.floor(hours / 24) });
}

export function previewOf(message: Message | null) {
  if (!message) return t("messages.preview.none");
  const body = message.kind === "voice" ? t("messages.preview.voice") : message.kind === "image" ? (message.text ? message.text : t("messages.preview.photo")) : (message.text ?? "");
  return message.senderId === ME ? t("messages.preview.you", { text: body }) : body;
}

interface ConversationRowProps {
  conversation: ConversationSummary;
  selected: boolean;
  onSelect: (id: string) => void;
}

export function ConversationRow({ conversation, selected, onSelect }: ConversationRowProps) {
  const t = useT();
  const person = employeeById(conversation.participantId);
  const name = person?.name || conversation.participantName || t("messages.list.unknown");
  const mine = conversation.lastMessage?.senderId === ME;
  return (
    <button
      type="button"
      onClick={() => onSelect(conversation.id)}
      aria-current={selected ? "true" : undefined}
      className={cn(
        "flex w-full items-center gap-4 rounded-card px-4 py-4 text-left outline-none transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-brand/60",
        selected ? "bg-subtle" : "hover:bg-subtle/60",
      )}
    >
      <Avatar name={name} tint={person?.avatarTint} size="xl" online={conversation.online ? true : undefined} className="[&>span:first-child]:size-16 [&>span:first-child]:text-base" />
      <span className="min-w-0 flex-1">
        <span className="flex items-center justify-between gap-3">
          <span className="truncate text-base font-semibold text-ink">{name}</span>
          <span className="shrink-0 text-xs font-medium text-ink-3">{agoLabel(conversation.lastMessageAt)}</span>
        </span>
        <span className="mt-1.5 flex items-center justify-between gap-3">
          <span className={cn("truncate text-[13px] font-medium", conversation.unreadCount > 0 ? "text-ink" : "text-ink-2")}>{previewOf(conversation.lastMessage)}</span>
          {conversation.unreadCount > 0 ? (
            <span className="grid h-5 min-w-5 shrink-0 place-items-center rounded-full bg-danger px-1.5 text-[11px] font-bold text-white" aria-label={t("messages.list.unreadCount", { count: conversation.unreadCount })}>
              {conversation.unreadCount}
            </span>
          ) : mine ? (
            <CheckCheck
              className={cn("size-4 shrink-0", conversation.lastMessage?.status === "read" ? "text-ink-3" : "text-line-strong")}
              strokeWidth={1.75}
              aria-label={conversation.lastMessage?.status === "read" ? t("messages.status.read") : t("messages.status.sent")}
            />
          ) : null}
        </span>
      </span>
    </button>
  );
}

export function ConversationRowSkeleton() {
  return (
    <div className="flex items-center gap-4 px-4 py-4" aria-hidden>
      <Skeleton shape="circle" className="size-16" />
      <div className="flex-1">
        <div className="flex justify-between">
          <Skeleton className="h-4 w-32" />
          <Skeleton className="h-3 w-12" />
        </div>
        <Skeleton className="mt-3 h-3.5 w-4/5" />
      </div>
    </div>
  );
}
