// Content of the top-bar notification popover (frame 126). The shell supplies the trigger and the 400 px panel.
import { MoreHorizontal } from "lucide-react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { Button, DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger, IconButton } from "@/components/ui";
import { CheckCheck, Settings } from "lucide-react";
import { useT } from "@/i18n";
import { useMarkAllRead, useMarkRead, useNotifications } from "./api/hooks";
import { NotificationItem, NotificationItemSkeleton } from "./components/NotificationItem";

export default function NotificationPopoverContent({ onNavigate }: { onNavigate?: () => void }) {
  const t = useT();
  const navigate = useNavigate();
  const { data, isLoading, isError } = useNotifications({ limit: 3 });
  const markRead = useMarkRead();
  const markAll = useMarkAllRead();
  const rows = data ?? [];

  const go = (to: string) => {
    onNavigate?.();
    navigate(to);
  };

  return (
    <div className="px-6 pb-6 pt-5">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-bold text-ink">{t("notifications.popover.title")}</h2>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <IconButton variant="ghost" tone="neutral" size="md" aria-label={t("notifications.popover.options")} className="-mr-2 text-ink">
              <MoreHorizontal />
            </IconButton>
          </DropdownMenuTrigger>
          <DropdownMenuContent className="w-[300px]">
            <DropdownMenuItem
              icon={<CheckCheck />}
              onSelect={() =>
                markAll.mutate(undefined, {
                  onSuccess: (count) => toast.success(count > 0 ? t("notifications.toast.markedRead", { count }) : t("notifications.toast.allRead")),
                  onError: (err) => toast.error(t("notifications.toast.markError"), { description: err.message }),
                })
              }
            >
              {t("notifications.action.markAllRead")}
            </DropdownMenuItem>
            <DropdownMenuItem icon={<Settings />} onSelect={() => go("/notifications/settings")}>
              {t("notifications.action.settings")}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      <ul className="mt-1 divide-y divide-line">
        {isLoading ? (
          [0, 1, 2].map((key) => (
            <li key={key}>
              <NotificationItemSkeleton variant="compact" />
            </li>
          ))
        ) : isError ? (
          <li className="py-8 text-center text-sm font-medium text-ink-2">{t("notifications.popover.loadError")}</li>
        ) : rows.length === 0 ? (
          <li className="py-8 text-center text-sm font-medium text-ink-2">{t("notifications.popover.empty")}</li>
        ) : (
          rows.map((notification) => (
            <li key={notification.id}>
              <NotificationItem
                variant="compact"
                notification={notification}
                onOpen={(item) => {
                  if (!item.read) markRead.mutate({ id: item.id });
                  go("/notifications");
                }}
              />
            </li>
          ))
        )}
      </ul>

      <Button fullWidth className="mt-4" onClick={() => go("/notifications")}>
        {t("notifications.popover.showAll")}
      </Button>
    </div>
  );
}
