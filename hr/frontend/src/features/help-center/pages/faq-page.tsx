import { Button } from "@/components/ui";
import { EmptyState, Page } from "@/components/shared";
import { useT } from "@/i18n";
import { useFaqs, useToggleFaqLike } from "../api/hooks";
import { FaqList } from "../components/faq-list";
import { HelpArticleCard } from "../components/help-article-card";
import { HelpHeader, useHelpQuery } from "../components/help-header";

/** Frame 132: "Frequently Asked Questions (i)" with stacked question cards. */
export function FaqPage() {
  const t = useT();
  const [query, setQuery] = useHelpQuery();
  const faqs = useFaqs(query);
  const toggleLike = useToggleFaqLike(query);

  return (
    <Page>
      <HelpHeader crumb={t("help-center.faq.crumb")} query={query} onQueryChange={setQuery} />
      <HelpArticleCard title={t("help-center.faq.title")} info={t("help-center.faq.info")} boxed={false}>
        {faqs.isError ? (
          <EmptyState title={t("help-center.faq.errorTitle")} description={t("help-center.faq.errorDescription")} action={<Button onClick={() => void faqs.refetch()}>{t("common.action.tryAgain")}</Button>} />
        ) : (
          <FaqList items={faqs.data} loading={faqs.isPending} query={query} onToggleLike={(id) => toggleLike.mutate(id)} onClearSearch={() => setQuery("")} />
        )}
      </HelpArticleCard>
    </Page>
  );
}
