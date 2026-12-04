import { Bell, Settings, Users } from "lucide-react";
import { differenceInMinutes, isToday, isYesterday, parseISO } from "date-fns";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { t, useT } from "@/i18n";
import { Skeleton } from "@/components/ui";
import type { Notification, NotificationKind } from "../data/notifications";

const ICON: Record<NotificationKind, { className: string; Icon: typeof Bell }> = {
  alert: { className: "bg-danger-soft text-danger", Icon: Bell },
  system: { className: "bg-subtle text-ink", Icon: Settings },
  people: { className: "bg-brand-soft text-brand", Icon: Users },
};

/** "Hozir" (< 5 min), "{n} daqiqa oldin", "{n} soat oldin" (today), "Kecha" or dd.MM.yyyy — the time column of frames 126 / 128. */
export function notificationTime(iso: string) {
  const date = parseISO(iso);
  const minutes = Math.max(0, differenceInMinutes(new Date(), date));
  if (minutes < 5) return t("notifications.time.now");
  if (minutes < 60) return t("notifications.time.minutesAgo", { n: minutes });
  if (isToday(date)) return t("notifications.time.hoursAgo", { n: Math.floor(minutes / 60) });
  if (isYesterday(date)) return t("notifications.time.yesterday");
  return formatDate(iso);
}

export function NotificationIcon({ kind, size = "md" }: { kind: NotificationKind; size?: "sm" | "md" }) {
  const { className, Icon } = ICON[kind];
  return (
    <span className={cn("grid shrink-0 place-items-center rounded-full", size === "md" ? "size-12" : "size-11", className)} aria-hidden>
      <Icon className={size === "md" ? "size-5" : "size-[18px]"} strokeWidth={1.75} />
    </span>
  );
}

interface NotificationItemProps {
  notification: Notification;
  /** compact = popover row (frame 126), card = list page row (frame 128). */
  variant?: "compact" | "card";
  onOpen?: (notification: Notification) => void;
}

export function NotificationItem({ notification, variant = "card", onOpen }: NotificationItemProps) {
  const t = useT();
  const time = notificationTime(notification.createdAt);
  const ariaLabel = notification.read ? notification.title : t("notifications.item.unread", { title: notification.title });
  if (variant === "compact") {
    return (
      <button
        type="button"
        onClick={() => onOpen?.(notification)}
        aria-label={ariaLabel}
        className="flex w-full items-start gap-4 rounded-sm px-1 py-5 text-left outline-none transition-colors duration-150 hover:bg-subtle/60 focus-visible:ring-2 focus-visible:ring-brand/60"
      >
        <NotificationIcon kind={notification.kind} size="sm" />
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline justify-between gap-3">
            <span className="truncate text-sm font-semibold text-ink">{notification.title}</span>
            <span className="shrink-0 text-xs font-medium text-ink-3">{time}</span>
          </span>
          <span className="mt-1.5 flex items-center gap-3">
            <span className="min-w-0 flex-1 truncate text-xs font-medium text-ink-3">{notification.description}</span>
            {!notification.read ? <span className="size-2 shrink-0 rounded-full bg-danger" aria-hidden /> : null}
          </span>
        </span>
      </button>
    );
  }
  return (
    <article
      className={cn(
        "flex items-start gap-5 rounded-card border border-line bg-surface px-6 py-6 transition-[border-color,box-shadow] duration-150 ease-out",
        onOpen && "cursor-pointer hover:border-line-strong hover:shadow-raised",
      )}
      onClick={() => onOpen?.(notification)}
      aria-label={ariaLabel}
    >
      <NotificationIcon kind={notification.kind} />
      <div className="min-w-0 flex-1">
        <div className="flex items-start justify-between gap-4">
          <h3 className="flex items-center gap-2.5 text-lg font-semibold leading-6 text-ink">
            {notification.title}
            {!notification.read ? <span className="size-2 rounded-full bg-danger" aria-hidden /> : null}
          </h3>
          <span className="shrink-0 pt-0.5 text-sm font-medium text-ink-3">{time}</span>
        </div>
        <p className="mt-3 text-sm font-medium leading-6 text-ink-2">{notification.description}</p>
      </div>
    </article>
  );
}

export function NotificationItemSkeleton({ variant = "card" }: { variant?: "compact" | "card" }) {
  if (variant === "compact") {
    return (
      <div className="flex items-start gap-4 px-1 py-5" aria-hidden>
        <Skeleton shape="circle" className="size-11" />
        <div className="flex-1">
          <Skeleton className="h-3.5 w-2/3" />
          <Skeleton className="mt-3 h-3 w-full" />
        </div>
      </div>
    );
  }
  return (
    <div className="flex items-start gap-5 rounded-card border border-line px-6 py-6" aria-hidden>
      <Skeleton shape="circle" className="size-12" />
      <div className="flex-1">
        <div className="flex justify-between">
          <Skeleton className="h-4 w-60" />
          <Skeleton className="h-3.5 w-20" />
        </div>
        <Skeleton className="mt-4 h-3.5 w-full" />
        <Skeleton className="mt-2 h-3.5 w-1/3" />
      </div>
    </div>
  );
}
