// Detail Employee (frames 23–29): back title, profile card left, tabbed card right.
import { useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { toast } from "sonner";
import { useT, type MessageKey } from "@/i18n";
import { Button, Card, Skeleton, Tabs, TabsList, TabsTrigger } from "@/components/ui";
import { ConfirmDialog, EmptyState, Page, PageHeader, SplitLayout } from "@/components/shared";
import { useCan } from "@/app/use-nav";
import { AssignModal } from "@/features/materiallar/LessonsPage";
import { useTx } from "@/features/materiallar/texts";
import { useDeleteEmployee, useEmployee } from "../api/hooks";
import { EmployeeFormDrawer } from "../components/EmployeeFormDrawer";
import { ProfileCard } from "../components/detail/ProfileCard";
import { GeneralTab } from "../components/detail/GeneralTab";
import { JobTab } from "../components/detail/JobTab";
import { PayrollTab } from "../components/detail/PayrollTab";
import { DocumentsTab } from "../components/detail/DocumentsTab";
import { SettingTab } from "../components/detail/SettingTab";
import { RatingBreakdown } from "../reyting/breakdown";

const TABS = [
  { value: "general", labelKey: "employees.detail.tab.general" },
  { value: "job", labelKey: "employees.detail.tab.job" },
  { value: "payroll", labelKey: "employees.detail.tab.payroll" },
  { value: "documents", labelKey: "employees.detail.tab.documents" },
  { value: "setting", labelKey: "employees.detail.tab.setting" },
  { value: "reyting", labelKey: "reyting.tab" },
] as const satisfies readonly { value: string; labelKey: MessageKey }[];
type TabValue = (typeof TABS)[number]["value"];
/** The rating tab: for an account that may see at least one of its axes (the server decides which, hrapp/apps/hr/reyting). */
const RATING_PERMISSIONS = ["hr.attendance.view", "hr.checklists.view", "hr.time_off.view", "hr.payroll.view"] as const;
const isTab = (value: string | null): value is TabValue => TABS.some((tab) => tab.value === value);

function DetailSkeleton() {
  return (
    <SplitLayout asideWidth={292} aside={<Card className="flex flex-col items-center gap-4 py-8"><Skeleton shape="circle" className="size-24" /><Skeleton className="h-4 w-36" /><Skeleton className="h-3 w-24" /><Skeleton className="mt-4 h-3 w-48" /><Skeleton className="h-3 w-40" /><Skeleton className="h-3 w-28" /></Card>}>
      <Card className="flex flex-col gap-6">
        <Skeleton className="h-4 w-80" />
        <Skeleton shape="block" className="h-56 w-full rounded-card" />
        <Skeleton shape="block" className="h-44 w-full rounded-card" />
      </Card>
    </SplitLayout>
  );
}

export function EmployeeDetailPage() {
  const t = useT();
  const { employeeId = "" } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab: TabValue = isTab(params.get("tab")) ? (params.get("tab") as TabValue) : "general";
  const { data: employee, isLoading, isError } = useEmployee(employeeId);
  const remove = useDeleteEmployee();
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [lesson, setLesson] = useState(false);
  const can = useCan();
  const tx = useTx();
  const lessonId = employee ? Number(employee.id) : NaN;
  const givesLessons = can("hr.checklists.edit") && Number.isInteger(lessonId);

  const back = () => navigate("/employees");

  return (
    <Page>
      <PageHeader
        title={t("employees.detail.title")}
        onBack={back}
        actions={givesLessons ? <Button variant="secondary" onClick={() => setLesson(true)}>{tx("lessons.assign.title")}</Button> : undefined}
      />
      {isLoading ? (
        <DetailSkeleton />
      ) : isError || !employee ? (
        <Card>
          <EmptyState title={t("employees.detail.notFoundTitle")} description={t("employees.detail.notFoundDescription")} action={<Button onClick={back}>{t("employees.detail.backToList")}</Button>} />
        </Card>
      ) : (
        <SplitLayout asideWidth={292} aside={<ProfileCard employee={employee} onEdit={() => setEditing(true)} onDelete={() => setConfirmDelete(true)} />}>
          <Card>
            <Tabs<TabValue> value={tab} onValueChange={(next) => setParams(next === "general" ? {} : { tab: next }, { replace: true })}>
              <TabsList>
                {TABS.filter((item) => item.value !== "reyting" || RATING_PERMISSIONS.some((p) => can(p))).map((item) => (
                  <TabsTrigger key={item.value} value={item.value}>
                    {t(item.labelKey)}
                  </TabsTrigger>
                ))}
              </TabsList>
            </Tabs>
            <div key={tab} className="mt-6 flex animate-fade-in flex-col gap-6">
              {tab === "general" ? <GeneralTab employee={employee} /> : null}
              {tab === "job" ? <JobTab employee={employee} /> : null}
              {tab === "payroll" ? <PayrollTab employee={employee} /> : null}
              {tab === "documents" ? <DocumentsTab employee={employee} /> : null}
              {tab === "setting" ? <SettingTab employee={employee} /> : null}
              {tab === "reyting" ? <RatingBreakdown employeeRef={employeeId} /> : null}
            </div>
          </Card>
        </SplitLayout>
      )}

      {employee ? <EmployeeFormDrawer open={editing} onOpenChange={setEditing} employee={employee} /> : null}
      {lesson && givesLessons ? <AssignModal employeeId={lessonId} onClose={() => setLesson(false)} /> : null}
      <ConfirmDialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title={t("employees.confirm.deleteTitle")}
        description={employee ? t("employees.confirm.deleteDescription", { name: employee.name }) : undefined}
        confirmLabel={t("common.confirm.delete")}
        cancelLabel={t("common.confirm.cancel")}
        loading={remove.isPending}
        onConfirm={() => {
          if (!employee) return;
          remove.mutate(employee.id, {
            onSuccess: () => {
              toast.success(t("employees.toast.deleted", { name: employee.name }));
              navigate("/employees", { replace: true });
            },
            onError: () => toast.error(t("employees.toast.deleteError")),
          });
        }}
      />
    </Page>
  );
}
