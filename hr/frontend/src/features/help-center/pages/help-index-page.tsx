import { Link } from "react-router";
import { Button, Card, Skeleton } from "@/components/ui";
import { EmptyState, Page } from "@/components/shared";
import { useT } from "@/i18n";
import { useHelpCategories } from "../api/hooks";
import { HelpHeader, useHelpQuery } from "../components/help-header";

/** Frame 131: header with search on the gray background, 3 × 3 grid of category cards. */
export function HelpIndexPage() {
  const t = useT();
  const [query, setQuery] = useHelpQuery();
  const categories = useHelpCategories(query);

  return (
    <Page>
      <HelpHeader query={query} onQueryChange={setQuery} />
      {categories.isError ? (
        <Card>
          <EmptyState title={t("help-center.index.errorTitle")} description={t("help-center.index.errorDescription")} action={<Button onClick={() => void categories.refetch()}>{t("common.action.tryAgain")}</Button>} />
        </Card>
      ) : categories.data && categories.data.length === 0 ? (
        <Card>
          <EmptyState
            title={t("help-center.index.emptyTitle", { query })}
            description={t("help-center.index.emptyDescription")}
            action={
              <span className="flex flex-wrap justify-center gap-3">
                <Button variant="outline" onClick={() => setQuery("")}>
                  {t("help-center.index.clearSearch")}
                </Button>
                <Button asChild>
                  <Link to={`faq?q=${encodeURIComponent(query)}`}>{t("help-center.index.searchFaq")}</Link>
                </Button>
              </span>
            }
          />
        </Card>
      ) : (
        <ul className="grid grid-cols-1 gap-6 md:grid-cols-2 xl:grid-cols-3" aria-busy={categories.isPending} aria-label={categories.isPending ? t("common.state.loading") : undefined}>
          {categories.isPending
            ? Array.from({ length: 9 }, (_, index) => (
                <li key={index}>
                  <Card aria-hidden>
                    <Skeleton shape="circle" className="size-[52px]" />
                    <Skeleton className="mt-7 h-4 w-40" />
                    <Skeleton className="mt-4 w-56" />
                  </Card>
                </li>
              ))
            : categories.data?.map((category) => {
                const Icon = category.icon;
                return (
                  <li key={category.id}>
                    <Link to={category.to} className="group block rounded-card outline-none focus-visible:shadow-focus" aria-label={t("help-center.index.openCategory", { title: category.title })}>
                      <Card interactive className="h-full">
                        <span className="grid size-[52px] place-items-center rounded-full bg-subtle text-brand transition-colors duration-150 group-hover:bg-brand-soft">
                          <Icon className="size-5" strokeWidth={1.5} />
                        </span>
                        <h2 className="mt-6 text-xl font-semibold leading-7 text-ink">{category.title}</h2>
                        <p className="mt-3 text-sm font-medium leading-5 text-ink-2">{category.description}</p>
                      </Card>
                    </Link>
                  </li>
                );
              })}
        </ul>
      )}
      {!categories.isPending && !categories.isError ? (
        <p className="text-sm font-medium text-ink-2">
          {t("help-center.index.privacyPrefix")}
          <Link to="privacy-policy" className="font-semibold text-brand underline underline-offset-2 transition-colors duration-150 hover:text-brand-hover">
            {t("help-center.index.privacyLink")}
          </Link>
          {t("help-center.index.privacySuffix")}
        </p>
      ) : null}
    </Page>
  );
}
