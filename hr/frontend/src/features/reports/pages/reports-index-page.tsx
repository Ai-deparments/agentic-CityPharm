import { Link } from "react-router";
import { Button, Card, Skeleton } from "@/components/ui";
import { EmptyState, Page, PageHeader } from "@/components/shared";
import { useT } from "@/i18n";
import { useReportCatalogue } from "../api/hooks";

/** Frame 97: "Hisobotlar" + subtitle on the gray background, 2-column grid of report cards. */
export function ReportsIndexPage() {
  const t = useT();
  const catalogue = useReportCatalogue();

  return (
    <Page>
      <PageHeader title={t("reports.index.title")} subtitle={t("reports.index.subtitle")} />
      {catalogue.isError ? (
        <Card>
          <EmptyState
            title={t("reports.index.errorTitle")}
            description={t("reports.index.errorDescription")}
            action={<Button onClick={() => void catalogue.refetch()}>{t("common.action.tryAgain")}</Button>}
          />
        </Card>
      ) : (
        <ul className="grid grid-cols-1 gap-6 xl:grid-cols-2" aria-busy={catalogue.isPending} aria-label={catalogue.isPending ? t("common.state.loading") : undefined}>
          {catalogue.isPending
            ? Array.from({ length: 8 }, (_, index) => (
                <li key={index}>
                  <Card className="px-8 py-7" aria-hidden>
                    <Skeleton shape="circle" className="size-[68px]" />
                    <Skeleton className="mt-7 h-4 w-56" />
                    <Skeleton className="mt-5 h-3 w-80" />
                  </Card>
                </li>
              ))
            : catalogue.data?.map((report) => {
                const Icon = report.icon;
                return (
                  <li key={report.id}>
                    <Link
                      to={report.id}
                      className="group block h-full rounded-card outline-none transition-transform duration-150 ease-out focus-visible:shadow-focus active:scale-[0.995]"
                      aria-label={t("reports.index.open", { title: report.title })}
                    >
                      <Card interactive className="flex h-full flex-col px-8 py-7">
                        <span className="grid size-[68px] place-items-center rounded-full border border-line bg-surface text-brand transition-colors duration-150 group-hover:bg-brand-soft">
                          <Icon className="size-6" strokeWidth={1.5} />
                        </span>
                        <h2 className="mt-7 whitespace-nowrap text-xl font-semibold leading-7 text-ink">{report.title}</h2>
                        <p className="mt-3 whitespace-nowrap text-sm font-medium leading-5 text-ink-2">{report.description}</p>
                      </Card>
                    </Link>
                  </li>
                );
              })}
        </ul>
      )}
    </Page>
  );
}
