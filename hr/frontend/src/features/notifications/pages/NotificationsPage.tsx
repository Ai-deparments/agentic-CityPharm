import { useState } from "react";
import { CheckCheck } from "lucide-react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { Button, Card, SearchInput } from "@/components/ui";
import { EmptyState, Page, PageHeader } from "@/components/shared";
import { useT } from "@/i18n";
import { useMarkAllRead, useMarkRead, useNotifications } from "../api/hooks";
import { NotificationItem, NotificationItemSkeleton } from "../components/NotificationItem";

/** Frame 128: "Notification / This is All your notification", search, stacked bordered cards. */
export function NotificationsPage() {
  const t = useT();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const { data, isLoading, isError, error, refetch } = useNotifications({ q });
  const markRead = useMarkRead();
  const markAll = useMarkAllRead();
  const rows = data ?? [];
  const unread = rows.filter((row) => !row.read).length;

  const markAllRead = () =>
    markAll.mutate(undefined, {
      onSuccess: (count) => toast.success(count > 0 ? t("notifications.toast.markedRead", { count }) : t("notifications.toast.allRead")),
      onError: (err) => toast.error(t("notifications.toast.markError"), { description: err.message }),
    });

  return (
    <Page>
      <PageHeader
        title={t("notifications.page.title")}
        subtitle={t("notifications.page.subtitle")}
        actions={
          <>
            <Button variant="secondary" leadingIcon={<CheckCheck />} onClick={markAllRead} loading={markAll.isPending} disabled={!isLoading && unread === 0}>
              {t("notifications.action.markAllRead")}
            </Button>
            <SearchInput placeholder={t("notifications.page.searchPlaceholder")} aria-label={t("notifications.page.searchAria")} value={q} onValueChange={setQ} wrapperClassName="w-[360px]" />
          </>
        }
      />
      <Card padding="lg">
        {isLoading ? (
          <div className="flex flex-col gap-6" aria-busy="true" aria-label={t("notifications.page.loading")}>
            {[0, 1, 2, 3, 4].map((key) => (
              <NotificationItemSkeleton key={key} />
            ))}
          </div>
        ) : isError ? (
          <EmptyState
            framed
            title={t("notifications.page.loadError")}
            description={error instanceof Error ? error.message : t("common.state.error")}
            action={
              <Button variant="secondary" onClick={() => void refetch()}>
                {t("common.action.tryAgain")}
              </Button>
            }
          />
        ) : rows.length === 0 ? (
          <EmptyState
            framed
            size="lg"
            title={q.trim() ? t("notifications.page.noMatchTitle") : t("notifications.page.emptyTitle")}
            description={q.trim() ? t("notifications.page.noMatchHint") : t("notifications.page.emptyHint")}
            action={
              q.trim() ? (
                <Button variant="secondary" onClick={() => setQ("")}>
                  {t("notifications.page.clearSearch")}
                </Button>
              ) : (
                <Button variant="secondary" onClick={() => navigate("settings")}>
                  {t("notifications.action.settings")}
                </Button>
              )
            }
          />
        ) : (
          <ul className="flex flex-col gap-6">
            {rows.map((notification) => (
              <li key={notification.id}>
                <NotificationItem
                  notification={notification}
                  onOpen={(item) => {
                    if (!item.read) markRead.mutate({ id: item.id }, { onError: (err) => toast.error(t("notifications.toast.updateError"), { description: err.message }) });
                  }}
                />
              </li>
            ))}
          </ul>
        )}
      </Card>
    </Page>
  );
}
