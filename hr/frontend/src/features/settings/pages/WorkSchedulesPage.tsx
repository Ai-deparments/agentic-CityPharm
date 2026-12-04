import { useState } from "react";
import { toast } from "sonner";
import { tEnum, useT } from "@/i18n";
import { CalendarDays, ChevronDown, MoreVertical, Pencil, Plus, Star, Trash2 } from "lucide-react";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
  Badge,
  Button,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  IconButton,
  SearchInput,
  Switch,
} from "@/components/ui";
import { ConfirmDialog, EmptyState } from "@/components/shared";
import { useWorkScheduleMutations, useWorkSchedules } from "../api/queries";
import { formatMinutes } from "../data/format";
import type { WorkSchedule } from "../data/types";
import { SettingsCard } from "../components/SettingsCard";
import { CardListSkeleton, SettingsErrorState } from "../components/SettingsStates";
import { WorkScheduleDrawer } from "../components/WorkScheduleDrawer";

type DrawerState = { mode: "create" } | { mode: "edit"; schedule: WorkSchedule } | null;

export const weeklyMinutes = (schedule: Pick<WorkSchedule, "days">) => schedule.days.reduce((sum, d) => sum + (d.enabled ? d.minutes : 0), 0);

/** Frames 112–113 — Work Schedule accordion list and the "Add New Work Schedule" drawer. */
export function WorkSchedulesPage() {
  const t = useT();
  const [search, setSearch] = useState("");
  const schedules = useWorkSchedules(search);
  const { update, remove, setDefault } = useWorkScheduleMutations();
  const [expanded, setExpanded] = useState<string>("ws-40");
  const [drawer, setDrawer] = useState<DrawerState>(null);
  const [deleting, setDeleting] = useState<WorkSchedule | null>(null);

  const confirmDelete = () => {
    if (!deleting) return;
    remove.mutate(deleting.id, {
      onSuccess: () => {
        toast.success(t("settings.schedules.toast.deleted", { name: deleting.name }));
        setDeleting(null);
      },
      onError: () => toast.error(t("settings.schedules.toast.deleteFailed")),
    });
  };

  return (
    <SettingsCard
      title={t("settings.schedules.title")}
      actions={
        <>
          <SearchInput aria-label={t("settings.schedules.searchPlaceholder")} placeholder={t("settings.schedules.searchPlaceholder")} value={search} onValueChange={setSearch} wrapperClassName="w-[300px]" />
          <Button leadingIcon={<Plus />} onClick={() => setDrawer({ mode: "create" })}>
            {t("common.action.addNew")}
          </Button>
        </>
      }
    >
      {schedules.isLoading ? (
        <CardListSkeleton count={2} height={120} />
      ) : schedules.isError ? (
        <SettingsErrorState onRetry={() => schedules.refetch()} />
      ) : schedules.data && schedules.data.length > 0 ? (
        <Accordion type="single" collapsible value={expanded} onValueChange={setExpanded} className="gap-6">
          {schedules.data.map((schedule) => {
            const open = expanded === schedule.id;
            return (
              <AccordionItem key={schedule.id} value={schedule.id} className="group/item">
                <AccordionTrigger
                  className="[&>svg]:hidden"
                  actions={
                    <>
                      <Switch
                        aria-label={t("settings.schedules.activeAria", { name: schedule.name })}
                        checked={schedule.active}
                        onCheckedChange={(active) =>
                          update.mutate({ id: schedule.id, patch: { active } }, { onSuccess: () => toast.success(t(active ? "settings.schedules.toast.activated" : "settings.schedules.toast.deactivated", { name: schedule.name })) })
                        }
                      />
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <IconButton variant="ghost" size="md" aria-label={t("settings.schedules.actionsFor", { name: schedule.name })}>
                            <MoreVertical />
                          </IconButton>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent>
                          <DropdownMenuItem icon={<Pencil />} onSelect={() => setDrawer({ mode: "edit", schedule })}>
                            {t("common.action.edit")}
                          </DropdownMenuItem>
                          {!schedule.isDefault ? (
                            <DropdownMenuItem icon={<Star />} onSelect={() => setDefault.mutate(schedule.id, { onSuccess: () => toast.success(t("settings.schedules.toast.defaultSet", { name: schedule.name })) })}>
                              {t("settings.schedules.setDefault")}
                            </DropdownMenuItem>
                          ) : null}
                          <DropdownMenuSeparator />
                          <DropdownMenuItem icon={<Trash2 />} tone="danger" disabled={schedule.isDefault} onSelect={() => setDeleting(schedule)}>
                            {t("common.action.delete")}
                          </DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                      <button
                        type="button"
                        aria-label={t(open ? "settings.schedules.collapse" : "settings.schedules.expand", { name: schedule.name })}
                        aria-expanded={open}
                        onClick={() => setExpanded(open ? "" : schedule.id)}
                        className="grid size-8 place-items-center rounded-sm text-ink-2 outline-none transition-colors duration-150 hover:bg-subtle focus-visible:shadow-focus"
                      >
                        <ChevronDown className={cn("size-5 transition-transform duration-200 ease-out", open && "rotate-180")} strokeWidth={1.75} aria-hidden />
                      </button>
                    </>
                  }
                >
                  <span className="flex items-center gap-3">
                    <span className="text-lg font-semibold text-ink">{schedule.name}</span>
                    {schedule.isDefault ? <Badge tone="neutral">{t("settings.schedules.default")}</Badge> : null}
                  </span>
                </AccordionTrigger>
                <AccordionContent>
                  <div className="h-px bg-line" />
                  <dl className="flex flex-col gap-4 pt-6">
                    <Row label={t("settings.schedules.standardHours")} value={formatMinutes(schedule.standardMinutesPerDay)} />
                    <Row label={t("settings.schedules.effectiveFrom")} value={formatDate(schedule.effectiveFrom)} />
                    <Row label={t("settings.schedules.type")} value={tEnum("settings.scheduleType", schedule.type)} />
                    <Row label={t("settings.schedules.weeklyTotal")} value={formatMinutes(weeklyMinutes(schedule))} />
                    <Row
                      label={t("settings.schedules.dailyHours")}
                      value={
                        <span className="flex flex-col gap-2">
                          {schedule.days
                            .filter((d) => d.enabled)
                            .map((d) => (
                              <span key={d.day} className="flex items-center gap-6">
                                <span className="w-[100px] font-semibold text-ink">{tEnum("settings.weekday", d.day)}</span>
                                <span className="font-medium text-ink-3">{schedule.type === "clock" ? `${d.start} – ${d.end}` : formatMinutes(d.minutes)}</span>
                              </span>
                            ))}
                        </span>
                      }
                    />
                  </dl>
                </AccordionContent>
              </AccordionItem>
            );
          })}
        </Accordion>
      ) : (
        <EmptyState
          illustration={<CalendarDays className="size-12 text-ink-3" strokeWidth={1.25} />}
          title={search ? t("settings.schedules.emptySearchTitle") : t("settings.schedules.emptyTitle")}
          description={search ? t("settings.schedules.emptySearchDescription") : t("settings.schedules.emptyDescription")}
          action={
            search ? (
              <Button variant="secondary" size="sm" onClick={() => setSearch("")}>
                {t("settings.schedules.clearSearch")}
              </Button>
            ) : (
              <Button leadingIcon={<Plus />} onClick={() => setDrawer({ mode: "create" })}>
                {t("common.action.addNew")}
              </Button>
            )
          }
        />
      )}

      <WorkScheduleDrawer open={drawer !== null} onOpenChange={(open) => !open && setDrawer(null)} schedule={drawer?.mode === "edit" ? drawer.schedule : null} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("settings.schedules.deleteTitle")}
        description={t("settings.schedules.deleteDescription", { name: deleting?.name ?? t("settings.schedules.thisSchedule") })}
        confirmLabel={t("common.confirm.delete")}
        cancelLabel={t("common.confirm.cancel")}
        loading={remove.isPending}
        onConfirm={confirmDelete}
      />
    </SettingsCard>
  );
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-start gap-4 text-sm">
      <dt className="w-[min(268px,40%)] shrink-0 font-medium text-ink-3">{label}</dt>
      <dd className="min-w-0 font-semibold text-ink">{value}</dd>
    </div>
  );
}
