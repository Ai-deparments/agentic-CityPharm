import { useEffect, useMemo, useRef, useState } from "react";
import { BellOff, CheckCheck, MoreVertical, UserRound } from "lucide-react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { Avatar, Card, DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger, IconButton, SearchInput, Skeleton, Tabs, TabsList, TabsTrigger } from "@/components/ui";
import { EmptyState, Page, PageHeader } from "@/components/shared";
import { employeeById, type Employee } from "@/data/people";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { useConversations, useMarkConversationRead, useSendMessage, useThread, useToggleReaction } from "../api/hooks";
import { Composer } from "../components/Composer";
import { ConversationRow, ConversationRowSkeleton } from "../components/ConversationList";
import { MessageBubble } from "../components/MessageBubble";

type Tab = "all" | "unread";

/** Frames 129 / 130: two-pane messaging card — conversation list (search, All / Unread) and the chat thread with composer. */
export function MessagesPage() {
  const t = useT();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [tab, setTab] = useState<Tab>("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const conversationsQuery = useConversations({ unreadOnly: tab === "unread" });
  const conversations = useMemo(() => {
    const rows = conversationsQuery.data ?? [];
    const needle = q.trim().toLowerCase();
    if (!needle) return rows;
    return rows.filter((row) => {
      const name = (employeeById(row.participantId)?.name ?? row.participantName).toLowerCase();
      const preview = row.lastMessage?.text?.toLowerCase() ?? "";
      return name.includes(needle) || preview.includes(needle);
    });
  }, [conversationsQuery.data, q]);

  // Default to the second row (the open thread of the reference) once the list is loaded.
  useEffect(() => {
    if (selectedId === null && conversationsQuery.data && conversationsQuery.data.length > 0) {
      setSelectedId(conversationsQuery.data[1]?.id ?? conversationsQuery.data[0]?.id ?? null);
    }
  }, [conversationsQuery.data, selectedId]);

  const selected = (conversationsQuery.data ?? []).find((row) => row.id === selectedId) ?? null;
  // A colleague outside this account's directory still has the name the server sent with the conversation.
  const person: Pick<Employee, "id" | "name"> & { avatarTint?: Employee["avatarTint"] } | undefined = selected
    ? (employeeById(selected.participantId) ?? (selected.participantName ? { id: selected.participantId, name: selected.participantName } : undefined))
    : undefined;
  const thread = useThread(selectedId);
  const send = useSendMessage();
  const markRead = useMarkConversationRead();
  const react = useToggleReaction(selectedId);

  const bottomRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [thread.data?.length, selectedId]);

  const openConversation = (id: string) => {
    setSelectedId(id);
    const row = (conversationsQuery.data ?? []).find((item) => item.id === id);
    if (row && row.unreadCount > 0) markRead.mutate(id, { onError: (err) => toast.error(t("messages.toast.updateError"), { description: err.message }) });
  };

  return (
    <Page>
      <PageHeader title={t("messages.page.title")} />
      <Card padding="none" className="grid h-[calc(100dvh-96px-64px-24px-40px)] min-h-[640px] grid-cols-[352px_minmax(0,1fr)] overflow-hidden">
        {/* Left: conversations */}
        <aside className="flex min-h-0 flex-col border-r border-line">
          <div className="px-6 pt-7">
            <SearchInput placeholder={t("messages.page.searchPlaceholder")} aria-label={t("messages.page.searchAria")} value={q} onValueChange={setQ} />
            <Tabs value={tab} onValueChange={setTab} className="mt-4">
              <TabsList>
                <TabsTrigger value="all" className="min-w-0 px-2">
                  {t("common.label.all")}
                </TabsTrigger>
                <TabsTrigger value="unread" className="min-w-0 px-2">
                  {t("messages.tab.unread")}
                </TabsTrigger>
              </TabsList>
            </Tabs>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto px-3 pb-4 pt-2">
            {conversationsQuery.isLoading ? (
              <div aria-busy="true" aria-label={t("messages.list.loading")}>
                {[0, 1, 2, 3, 4, 5].map((key) => (
                  <ConversationRowSkeleton key={key} />
                ))}
              </div>
            ) : conversationsQuery.isError ? (
              <EmptyState size="sm" illustration={false} title={t("messages.list.loadError")} description={conversationsQuery.error instanceof Error ? conversationsQuery.error.message : undefined} />
            ) : conversations.length === 0 ? (
              <EmptyState
                size="sm"
                title={tab === "unread" && !q.trim() ? t("messages.list.noUnread") : t("messages.list.noResults")}
                description={q.trim() ? t("messages.list.noResultsHint") : t("messages.list.allCaughtUp")}
              />
            ) : (
              <ul className="flex flex-col gap-1">
                {conversations.map((conversation) => (
                  <li key={conversation.id}>
                    <ConversationRow conversation={conversation} selected={conversation.id === selectedId} onSelect={openConversation} />
                  </li>
                ))}
              </ul>
            )}
          </div>
        </aside>

        {/* Right: thread */}
        <section className="flex min-h-0 flex-col" aria-label={t("messages.thread.aria")}>
          {selected && person ? (
            <>
              <header className="flex items-center justify-between gap-4 border-b border-line px-8 py-5">
                <div className="flex items-center gap-4">
                  <Avatar name={person.name} tint={person.avatarTint} size="lg" />
                  <div>
                    <h2 className="text-lg font-bold text-ink">{person.name}</h2>
                    <p className="mt-0.5 text-sm font-medium text-ink-3">{selected.online ? t("messages.thread.online") : t("messages.thread.lastSeen", { time: selected.lastSeen })}</p>
                  </div>
                </div>
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <IconButton variant="ghost" tone="neutral" size="md" aria-label={t("messages.thread.options")} className="text-ink-2">
                      <MoreVertical />
                    </IconButton>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent className="w-[220px]">
                    <DropdownMenuItem icon={<UserRound />} onSelect={() => navigate(`/employees/${person.id}`)}>
                      {t("messages.thread.viewProfile")}
                    </DropdownMenuItem>
                    <DropdownMenuItem icon={<CheckCheck />} onSelect={() => markRead.mutate(selected.id, { onSuccess: () => toast.success(t("messages.toast.markedRead")) })}>
                      {t("messages.thread.markRead")}
                    </DropdownMenuItem>
                    <DropdownMenuItem icon={<BellOff />} onSelect={() => toast.info(t("messages.toast.muted"))}>
                      {t("messages.thread.mute")}
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </header>

              <div className="min-h-0 flex-1 overflow-y-auto px-8 pb-5 pt-4">
                {thread.isLoading ? (
                  <div className="flex flex-col gap-6" aria-busy="true" aria-label={t("messages.thread.loading")}>
                    {[0, 1, 2, 3].map((key) => (
                      <div key={key} className={cn("flex", key % 2 === 0 ? "justify-end" : "justify-start")}>
                        <Skeleton shape="block" className={cn("h-12 rounded-2xl", key % 2 === 0 ? "w-72" : "w-56")} />
                      </div>
                    ))}
                  </div>
                ) : thread.isError ? (
                  <EmptyState size="sm" illustration={false} title={t("messages.thread.loadError")} description={thread.error instanceof Error ? thread.error.message : undefined} />
                ) : (thread.data ?? []).length === 0 ? (
                  <EmptyState size="md" title={t("messages.thread.emptyTitle")} description={t("messages.thread.emptyHint", { name: person.name.split(" ")[0] ?? person.name })} />
                ) : (
                  <ul className="flex flex-col gap-3">
                    {(thread.data ?? []).map((message) => (
                      <li key={message.id}>
                        <MessageBubble
                          message={message}
                          onReact={(messageId, emoji) => react.mutate({ messageId, emoji }, { onError: (err) => toast.error(t("messages.toast.reactionError"), { description: err.message }) })}
                        />
                      </li>
                    ))}
                  </ul>
                )}
                <div ref={bottomRef} />
              </div>

              <Composer
                conversationId={selected.id}
                pending={send.isPending}
                onSend={(input) =>
                  send.mutate(input, {
                    onError: (err) => toast.error(t("messages.toast.sendError"), { description: err.message }),
                  })
                }
              />
            </>
          ) : conversationsQuery.isLoading ? (
            <div className="flex-1" aria-hidden />
          ) : (
            <div className="flex flex-1 items-center justify-center">
              <EmptyState title={t("messages.thread.selectTitle")} description={t("messages.thread.selectHint")} />
            </div>
          )}
        </section>
      </Card>
    </Page>
  );
}
