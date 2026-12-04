import { Button, Skeleton } from "@/components/ui";
import { EmptyState, Page } from "@/components/shared";
import { useT } from "@/i18n";
import { formatDate } from "@/lib/format";
import { usePrivacySections } from "../api/hooks";
import { ArticleBlock, HelpArticleCard } from "../components/help-article-card";
import { HelpHeader, useHelpQuery } from "../components/help-header";

/** ISO date of the last policy edit (shown through `formatDate`). */
const PRIVACY_UPDATED_AT = "2023-10-30";

/** Frame 133: "Maxfiylik siyosati (i)" with a bordered long-form article. */
export function PrivacyPolicyPage() {
  const t = useT();
  const [query, setQuery] = useHelpQuery();
  const sections = usePrivacySections(query);

  return (
    <Page>
      <HelpHeader crumb={t("help-center.privacy.crumb")} query={query} onQueryChange={setQuery} />
      <HelpArticleCard title={t("help-center.privacy.title")} info={t("help-center.privacy.info", { date: formatDate(PRIVACY_UPDATED_AT) })}>
        {sections.isPending ? (
          <div className="flex flex-col gap-8" aria-busy aria-label={t("common.state.loading")}>
            {Array.from({ length: 4 }, (_, index) => (
              <div key={index}>
                <Skeleton className="h-4 w-64" />
                <Skeleton className="mt-4 w-full" />
                <Skeleton className="mt-3 w-full" />
                <Skeleton className="mt-3 w-3/4" />
              </div>
            ))}
          </div>
        ) : sections.isError ? (
          <EmptyState size="sm" title={t("help-center.privacy.errorTitle")} action={<Button onClick={() => void sections.refetch()}>{t("common.action.tryAgain")}</Button>} />
        ) : sections.data?.length ? (
          <div className="flex flex-col gap-7">
            {sections.data.map((section) => (
              <ArticleBlock key={section.id} heading={section.heading}>
                <p>{section.body}</p>
              </ArticleBlock>
            ))}
          </div>
        ) : (
          <EmptyState
            size="sm"
            title={t("help-center.privacy.emptyTitle", { query })}
            description={t("help-center.privacy.emptyDescription")}
            action={
              <Button variant="outline" size="sm" onClick={() => setQuery("")}>
                {t("help-center.index.clearSearch")}
              </Button>
            }
          />
        )}
      </HelpArticleCard>
    </Page>
  );
}
