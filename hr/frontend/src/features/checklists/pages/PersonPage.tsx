// A person's tasks on a full page (not a modal): tasks given to them, tasks about them, and their checklists with
// «Boshlash» for a new one. Reached from the task list (a name) or the employee's own page.
import { useState } from "react";
import { useParams } from "react-router";
import { Play, Plus } from "lucide-react";
import { employeeById } from "@/data/people";
import { useT } from "@/i18n";
import { formatDate } from "@/lib/format";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { ProgressBar } from "@/components/ui/progress-bar";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader } from "@/components/shared/page";
import { useCan } from "@/app/use-nav";
import { NewTaskDrawer } from "../components/NewTaskDrawer";
import { StartRunDrawer } from "../components/StartRunDrawer";
import { TaskTable } from "../components/TaskTable";
import { usePersonTasks } from "../api/hooks";
import { TEMPLATE_KINDS, runStatusLabel, type TemplateKind } from "../data/types";

export function PersonPage() {
  const t = useT();
  const { employeeId = "" } = useParams();
  const canEdit = useCan()("hr.checklists.edit");
  const { data, isLoading, isError } = usePersonTasks(employeeId);
  const [starting, setStarting] = useState<TemplateKind | null>(null);
  const [giving, setGiving] = useState(false);
  const person = employeeById(employeeId);
  const name = person?.name ?? data?.about[0]?.aboutName ?? data?.given[0]?.assigneeName ?? t("checklists.common.unknownEmployee");

  if (isError) {
    return (
      <Page>
        <PageHeader title={t("checklists.person.title")} backTo="/checklist/tasks" />
        <Card>
          <EmptyState title={t("checklists.person.notFound")} />
        </Card>
      </Page>
    );
  }

  return (
    <Page>
      <PageHeader
        title={
          <span className="flex items-center gap-3">
            <Avatar name={name} tint={person?.avatarTint} size="sm" />
            {name}
          </span>
        }
        subtitle={[person?.jobTitle, person?.department].filter(Boolean).join(" · ") || t("checklists.person.title")}
        backTo="/checklist/tasks"
        actions={
          canEdit ? (
            <>
              <Button variant="secondary" leadingIcon={<Plus />} onClick={() => setGiving(true)}>
                {t("checklists.tasks.new")}
              </Button>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button leadingIcon={<Play />}>{t("checklists.start.button")}</Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  {TEMPLATE_KINDS.map((kind) => (
                    <DropdownMenuItem key={kind} onSelect={() => setStarting(kind)}>
                      {t(`checklists.kind.${kind}`)}
                    </DropdownMenuItem>
                  ))}
                </DropdownMenuContent>
              </DropdownMenu>
            </>
          ) : null
        }
      />

      <Card className="flex flex-col gap-6">
        <CardHeader title={t("checklists.person.given")} />
        <TaskTable rows={data?.given ?? []} loading={isLoading} hide={["assignee"]} empty={<EmptyState size="sm" title={t("checklists.person.noGiven")} />} />
      </Card>

      <Card className="flex flex-col gap-6">
        <CardHeader title={t("checklists.person.about")} />
        <TaskTable rows={data?.about ?? []} loading={isLoading} hide={["about"]} empty={<EmptyState size="sm" title={t("checklists.person.noAbout")} />} />
      </Card>

      <Card className="flex flex-col gap-6">
        <CardHeader title={t("checklists.person.runs")} />
        {!isLoading && !data?.runs.length ? (
          <EmptyState size="sm" title={t("checklists.person.noRuns")} />
        ) : (
          <ul className="flex flex-col gap-4">
            {(data?.runs ?? []).map((run) => {
              const done = run.tasks.filter((task) => task.completed).length;
              const total = run.tasks.length;
              return (
                <li key={run.id}>
                  <Card variant="bordered" className="flex flex-wrap items-center justify-between gap-6 px-6 py-5">
                    <div className="flex min-w-0 flex-col gap-2">
                      <span className="flex items-center gap-2.5">
                        <span className="text-base font-semibold text-ink">{t(`checklists.kind.${run.kind}`)}</span>
                        <Badge tone={run.status === "COMPLETED" ? "success" : "neutral"}>{runStatusLabel(run.status)}</Badge>
                      </span>
                      <span className="text-xs font-medium text-ink-3">
                        {t("checklists.person.keyDate")}: {run.keyDate ? formatDate(run.keyDate) : "-"}
                      </span>
                    </div>
                    <div className="flex w-[260px] items-center gap-3">
                      <ProgressBar value={total ? Math.round((done / total) * 100) : 0} className="flex-1" />
                      <span className="whitespace-nowrap text-xs font-semibold text-ink-2">{t("checklists.runs.progress", { done, total })}</span>
                    </div>
                  </Card>
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      {starting ? <StartRunDrawer open onOpenChange={(open) => !open && setStarting(null)} kind={starting} employeeId={employeeId} /> : null}
      <NewTaskDrawer open={giving} onOpenChange={setGiving} aboutId={employeeId} />
    </Page>
  );
}
