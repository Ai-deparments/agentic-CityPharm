import { useSearchParams } from "react-router";
import { SearchInput } from "@/components/ui";
import { PageHeader } from "@/components/shared";
import { useT } from "@/i18n";

/** The `?q=` search shared by every Help Center page. */
export function useHelpQuery(): [string, (next: string) => void] {
  const [params, setParams] = useSearchParams();
  const query = params.get("q") ?? "";
  const setQuery = (next: string) => {
    const copy = new URLSearchParams(params);
    if (next) copy.set("q", next);
    else copy.delete("q");
    setParams(copy, { replace: true });
  };
  return [query, setQuery];
}

export interface HelpHeaderProps {
  /** Last breadcrumb item; omitted on the landing page (subtitle instead). */
  crumb?: string;
  query: string;
  onQueryChange: (next: string) => void;
}

/** "Yordam markazi" title with subtitle or breadcrumb and the right-aligned search field (frames 131–135). */
export function HelpHeader({ crumb, query, onQueryChange }: HelpHeaderProps) {
  const t = useT();
  return (
    <PageHeader
      title={t("help-center.header.title")}
      subtitle={crumb ? undefined : t("help-center.header.subtitle")}
      breadcrumb={crumb ? [{ label: t("help-center.header.title"), to: "/help" }, { label: crumb }] : undefined}
      actions={<SearchInput aria-label={t("help-center.header.searchAria")} placeholder={t("help-center.header.searchPlaceholder")} wrapperClassName="w-[410px] max-lg:w-full" value={query} onValueChange={onQueryChange} />}
    />
  );
}
