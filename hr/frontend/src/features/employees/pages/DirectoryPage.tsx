// Directory (frame 30): title on the page background, 4-column grid of contact cards.
import { Link } from "react-router";
import { Mail, Phone } from "lucide-react";
import { useT } from "@/i18n";
import { Avatar, Button, Card, Skeleton } from "@/components/ui";
import { EmptyState, Page, PageHeader } from "@/components/shared";
import { useAllEmployees } from "../api/hooks";
import type { EmployeeRecord } from "../data/types";

function ContactCard({ employee }: { employee: EmployeeRecord }) {
  const t = useT();
  return (
    <Link to={`/employees/${employee.id}`} className="group/card block min-w-0 outline-none" aria-label={t("employees.directory.openAria", { name: employee.name })}>
      <Card
        padding="none"
        className="flex flex-col items-center px-5 pb-6 pt-6 text-center transition-[box-shadow,transform] duration-150 ease-out group-hover/card:shadow-raised group-focus-visible/card:outline-2 group-focus-visible/card:outline-offset-2 group-focus-visible/card:outline-brand"
      >
        <Avatar name={employee.name} tint={employee.avatarTint} size="lg" />
        <p className="mt-4 text-base font-bold text-ink">{employee.name}</p>
        <p className="mt-1.5 text-sm font-medium text-ink-3">{employee.jobTitle || "-"}</p>
        <span className="my-4 h-px w-full bg-line" aria-hidden />
        <p className="flex max-w-full items-center gap-2 text-[13px] font-medium text-ink">
          <Mail className="size-4 text-ink-3" strokeWidth={1.75} aria-hidden />
          <span className="truncate">{employee.email}</span>
        </p>
        <p className="mt-3 flex items-center gap-2 text-[13px] font-medium text-ink">
          <Phone className="size-4 text-ink-3" strokeWidth={1.75} aria-hidden />
          <span>{employee.phone || "-"}</span>
        </p>
      </Card>
    </Link>
  );
}

function ContactSkeleton() {
  return (
    <Card padding="none" className="flex flex-col items-center px-5 pb-6 pt-6">
      <Skeleton shape="circle" className="size-12" />
      <Skeleton className="mt-5 h-3.5 w-28" />
      <Skeleton className="mt-3 h-3 w-20" />
      <span className="my-4 h-px w-full bg-line" aria-hidden />
      <Skeleton className="h-3 w-32" />
      <Skeleton className="mt-4 h-3 w-24" />
    </Card>
  );
}

export function DirectoryPage() {
  const t = useT();
  const { data: people = [], isLoading, isError, refetch } = useAllEmployees();
  return (
    <Page>
      <PageHeader title={t("employees.directory.title")} subtitle={t("employees.directory.subtitle")} />
      {isError ? (
        <Card>
          <EmptyState title={t("employees.directory.errorTitle")} description={t("employees.directory.errorDescription")} action={<Button onClick={() => refetch()}>{t("common.action.tryAgain")}</Button>} />
        </Card>
      ) : !isLoading && people.length === 0 ? (
        <Card>
          <EmptyState title={t("employees.empty.title")} description={t("employees.directory.emptyDescription")} />
        </Card>
      ) : (
        <div className="grid grid-cols-2 gap-6 xl:grid-cols-4 lg:grid-cols-3">
          {isLoading ? Array.from({ length: 8 }, (_, i) => <ContactSkeleton key={i} />) : people.map((employee) => <ContactCard key={employee.id} employee={employee} />)}
        </div>
      )}
    </Page>
  );
}
