import { useState } from "react";
import { useNavigate } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useSession } from "@/lib/session";
import { useT } from "@/i18n";
import { Card, Skeleton } from "@/components/ui";
import { Page, PageHeader } from "@/components/shared";
import { cn } from "@/lib/cn";
import { EmployeeFormDrawer } from "@/features/employees/components/EmployeeFormDrawer";
import { DepartmentDrawer } from "@/features/settings/components/DepartmentDrawer";
import { useDepartments } from "@/features/settings/api/queries";
import { JobFormDrawer } from "@/features/recruitment/components/JobFormDrawer";
import { boshKey, useBosh } from "../api/bosh-api";
import { HomeCharts } from "../components/HomeCharts";
import { MoneyCard } from "../components/MoneyCard";
import { PeopleCard } from "../components/PeopleCard";
import { QuickActions, type DeskDrawer } from "../components/QuickActions";
import { SetupCard } from "../components/SetupCard";
import { TodoToday } from "../components/TodoToday";
import { WelcomeDialog } from "../components/WelcomeDialog";
import { dayMonth } from "../components/desk-kit";

/** Home as an HR lead's desk (owner 26.11: «самое важное … а не просто цифры»): first steps while the company is empty,
 *  then «Bugun nima qilish kerak» on top (ux-0412: a few large to-dos, not a wall of numbers), quick actions, the
 *  month's payroll, the people in short, then the section charts.
 *  Order is the same at every width; on a phone it is one column. */
export function HomePage() {
  const t = useT();
  const user = useSession((state) => state.user);
  const firstName = user?.name?.trim().split(/\s+/)[0];
  const desk = useBosh();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [drawer, setDrawer] = useState<DeskDrawer | null>(null);
  const departments = useDepartments();

  const close = () => {
    setDrawer(null);
    void queryClient.invalidateQueries({ queryKey: boshKey });
  };

  const d = desk.data;
  const title = firstName ? t("home.header.greeting", { name: firstName }) : t("home.header.greetingAnonymous");
  const setup = d?.setup && !d.setup.complete ? d.setup : null;
  const freshCompany = Boolean(setup && (setup.done === 0 || d?.people.total === 0));

  return (
    <Page className="max-sm:px-4 max-sm:py-6">
      <PageHeader title={title} subtitle={d ? t("home.desk.subtitle", { date: dayMonth(d.asOf) }) : t("home.header.subtitle")} />

      {desk.isPending ? (
        <DeskSkeleton />
      ) : desk.isError || !d ? (
        <Card className="text-sm text-ink-2">{t("home.loadError")}</Card>
      ) : (
        <>
          {setup && freshCompany ? <SetupCard setup={setup} compact={false} onOpen={setDrawer} /> : null}
          <TodoToday desk={d} />
          <QuickActions desk={d} onOpen={setDrawer} />
          {setup && !freshCompany ? <SetupCard setup={setup} compact onOpen={setDrawer} /> : null}

          <div className={cn("grid grid-cols-1 items-stretch gap-6", d.money && "2xl:grid-cols-2")}>
            {d.money ? <MoneyCard money={d.money} /> : null}
            <PeopleCard people={d.people} canAdd={d.can.addEmployee} onAdd={() => setDrawer("employee")} />
          </div>

          {d.people.total > 0 ? <HomeCharts /> : null}
        </>
      )}

      <EmployeeFormDrawer open={drawer === "employee"} onOpenChange={(open) => (open ? setDrawer("employee") : close())} />
      <DepartmentDrawer state={drawer === "department" ? { mode: "create", parent: null } : null} onClose={close} departments={departments.data ?? []} />
      <JobFormDrawer
        open={drawer === "job"}
        onOpenChange={(open) => (open ? setDrawer("job") : close())}
        onCreated={(job) => {
          close();
          navigate(`/recruitment/jobs/${job.id}`);
        }}
      />

      <WelcomeDialog />
    </Page>
  );
}

function DeskSkeleton() {
  return (
    <div className="flex flex-col gap-6" aria-busy>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-6">
        {Array.from({ length: 6 }, (_, i) => <Skeleton key={i} shape="block" className="h-[116px] rounded-card" />)}
      </div>
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
        <Skeleton shape="block" className="h-[340px] rounded-card" />
        <Skeleton shape="block" className="h-[340px] rounded-card" />
      </div>
      <Skeleton shape="block" className="h-[300px] rounded-card" />
    </div>
  );
}
