import { useState } from "react";
import { Link } from "react-router";
import { Check, Power, X } from "lucide-react";
import { toast } from "sonner";
import { formatDateTime } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/misc";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader } from "@/components/shared/page";
import { tEnum, useT } from "@/i18n";
import type { Lesson, LessonAction, LessonStatus } from "../api/yollash-api";
import { useLessonAction, useLessons, useSaveLessonsAuto } from "../api/yollash-hooks";
import { LoadError, errorMessage } from "../components/yollash-ui";

const TABS: LessonStatus[] = ["PROPOSED", "ACCEPTED", "OFF", "REJECTED"];

/** The buttons a lesson shows in its status: a person decides, the server checks the text again. */
const ACTIONS: Record<LessonStatus, LessonAction[]> = {
  PROPOSED: ["accept", "reject"],
  ACCEPTED: ["off"],
  OFF: ["on"],
  REJECTED: [],
};

/** Recruitment → «Darslar / Уроки»: rules the recruiter drew from its own finished dialogs, accepted by a person. */
export function LessonsPage() {
  const t = useT();
  const [tab, setTab] = useState<LessonStatus>("PROPOSED");
  const lessons = useLessons(tab);
  const act = useLessonAction();
  const saveAuto = useSaveLessonsAuto();
  const data = lessons.data;

  const run = (lesson: Lesson, action: LessonAction) =>
    act.mutate(
      { id: lesson.id, action },
      {
        onSuccess: () => toast.success(t("yollash.lessons.saved")),
        onError: (error) => toast.error(errorMessage(error, t("yollash.lessons.failed"))),
      },
    );

  const flipAuto = (value: boolean) =>
    saveAuto.mutate(value, { onError: (error) => toast.error(errorMessage(error, t("yollash.lessons.failed"))) });

  return (
    <Page>
      <PageHeader title={t("yollash.lessons.title")} subtitle={t("yollash.lessons.subtitle")} />

      <Card className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex min-w-0 max-w-xl flex-col gap-1">
          <span className="text-sm font-medium text-ink">{t("yollash.lessons.auto")}</span>
          <span className="text-xs leading-5 text-ink-3">{t("yollash.lessons.autoHint")}</span>
        </div>
        <div className="flex flex-wrap items-center gap-6">
          {data ? (
            <span className="text-sm text-ink-2">
              {t("yollash.lessons.active", { n: data.active, max: data.activeMax })}
              {" · "}
              {data.ranAt ? t("yollash.lessons.ranAt", { at: formatDateTime(data.ranAt) }) : t("yollash.lessons.never")}
            </span>
          ) : null}
          <Switch
            aria-label={t("yollash.lessons.auto")}
            checked={Boolean(data?.auto)}
            disabled={!data || saveAuto.isPending}
            onCheckedChange={(value) => flipAuto(Boolean(value))}
          />
        </div>
      </Card>

      <Card className="flex flex-col gap-6">
        <Tabs value={tab} onValueChange={(value) => setTab(value as LessonStatus)}>
          <TabsList>
            {TABS.map((value) => (
              <TabsTrigger key={value} value={value}>
                {tEnum("yollash.lessons.tab", value)}
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>

        {lessons.isError ? (
          <LoadError error={lessons.error} onRetry={() => lessons.refetch()} />
        ) : !data ? (
          <div className="flex flex-col gap-3">
            <Skeleton className="h-20 w-full" />
            <Skeleton className="h-20 w-full" />
          </div>
        ) : data.items.length === 0 ? (
          <EmptyState size="sm" title={t("yollash.lessons.emptyTitle")} description={t("yollash.lessons.emptyDescription")} />
        ) : (
          <ul className="flex flex-col divide-y divide-line">
            {data.items.map((lesson) => (
              <li key={lesson.id} className="flex flex-wrap items-start justify-between gap-4 py-4 first:pt-0 last:pb-0">
                <div className="flex min-w-0 flex-1 flex-col gap-2">
                  {/* Plain text, as written: React escapes it, nothing is ever read as HTML. */}
                  <p className="text-sm leading-6 text-ink">{lesson.rule}</p>
                  {lesson.example ? (
                    <p className="text-xs leading-5 text-ink-2">{t("yollash.lessons.example", { text: lesson.example })}</p>
                  ) : null}
                  <div className="flex flex-wrap items-center gap-2">
                    {lesson.signals.map((signal) => (
                      <Badge key={signal} variant="tinted" tone="neutral" size="md">
                        {tEnum("yollash.lessons.signal", signal)}
                      </Badge>
                    ))}
                    {lesson.auto ? (
                      <Badge variant="tinted" tone="info" size="md">
                        {t("yollash.lessons.autoBadge")}
                      </Badge>
                    ) : null}
                    {lesson.candidateId ? (
                      <Link to={`/recruitment/card/${lesson.candidateId}`} className="text-xs text-brand hover:underline">
                        {lesson.candidateName
                          ? t("yollash.lessons.fromDialog", { name: lesson.candidateName })
                          : t("yollash.lessons.fromDialogNoName")}
                      </Link>
                    ) : null}
                    {lesson.createdAt ? <span className="text-xs text-ink-3">{formatDateTime(lesson.createdAt)}</span> : null}
                  </div>
                </div>
                <div className="flex shrink-0 flex-wrap gap-2">
                  {ACTIONS[lesson.status].map((action) => (
                    <Button
                      key={action}
                      size="sm"
                      variant={action === "accept" ? "primary" : "outline"}
                      leadingIcon={action === "accept" ? <Check /> : action === "reject" ? <X /> : <Power />}
                      disabled={act.isPending}
                      onClick={() => run(lesson, action)}
                    >
                      {t(`yollash.lessons.${action}`)}
                    </Button>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </Page>
  );
}
