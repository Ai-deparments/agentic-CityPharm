import { Fragment } from "react";
import { Button, Kbd } from "@/components/ui";
import { DataTable, EmptyState, Page, type DataTableColumn } from "@/components/shared";
import { t, useT } from "@/i18n";
import { formatInteger } from "@/lib/format";
import { useBrand, withAppName } from "@/lib/brand";
import { useShortcuts } from "../api/hooks";
import { SHORTCUT_NOTES, SHORTCUTS } from "../data/content";
import type { ShortcutItem } from "../data/types";
import { ArticleBlock, HelpArticleCard } from "../components/help-article-card";
import { HelpHeader, useHelpQuery } from "../components/help-header";

function KeyCombo({ keys }: { keys: readonly string[] }) {
  return (
    <span className="flex flex-wrap items-center gap-1.5">
      {keys.map((key, index) => (
        <Fragment key={`${key}-${index}`}>
          {index > 0 ? (
            <span className="text-xs font-semibold text-ink-3" aria-hidden>
              +
            </span>
          ) : null}
          <Kbd className="border border-line">{key}</Kbd>
        </Fragment>
      ))}
    </span>
  );
}

const COLUMNS: readonly DataTableColumn<ShortcutItem>[] = [
  { id: "windows", header: t("help-center.shortcuts.columnWindows"), accessor: (row) => row.windows.join(" + "), cell: (row) => <KeyCombo keys={row.windows} /> },
  { id: "mac", header: t("help-center.shortcuts.columnMac"), accessor: (row) => row.mac.join(" + "), cell: (row) => <KeyCombo keys={row.mac} /> },
  { id: "action", header: t("help-center.shortcuts.columnAction"), accessor: (row) => row.action },
];

/** Frame 134: "Keyboard Shortcut For <app> (i)", intro, sortable 3-column table, "Note :" block. */
export function KeyboardShortcutsPage() {
  const t = useT();
  const brand = useBrand();
  const [query, setQuery] = useHelpQuery();
  const shortcuts = useShortcuts(query);
  const total = shortcuts.data?.length ?? 0;

  return (
    <Page>
      <HelpHeader crumb={t("help-center.shortcuts.crumb")} query={query} onQueryChange={setQuery} />
      <HelpArticleCard title={t("help-center.shortcuts.title")} info={t("help-center.shortcuts.info")}>
        <div className="flex flex-col gap-6">
          <ArticleBlock heading={t("help-center.shortcuts.introHeading")}>
            <p>{query ? t("help-center.shortcuts.introMatching", { count: formatInteger(total) }) : t("help-center.shortcuts.introBody", { count: formatInteger(SHORTCUTS.length) })}</p>
          </ArticleBlock>
          {shortcuts.isError ? (
            <EmptyState size="sm" title={t("help-center.shortcuts.errorTitle")} action={<Button onClick={() => void shortcuts.refetch()}>{t("common.action.tryAgain")}</Button>} />
          ) : (
            <DataTable
              columns={COLUMNS}
              data={shortcuts.data ?? []}
              loading={shortcuts.isPending}
              skeletonRows={8}
              footer="none"
              density="sm"
              aria-label={t("help-center.shortcuts.tableAria")}
              empty={
                <EmptyState
                  size="sm"
                  title={t("help-center.shortcuts.emptyTitle", { query })}
                  description={t("help-center.shortcuts.emptyDescription")}
                  action={
                    <Button variant="outline" size="sm" onClick={() => setQuery("")}>
                      {t("help-center.index.clearSearch")}
                    </Button>
                  }
                />
              }
            />
          )}
          <ArticleBlock heading={t("help-center.shortcuts.notesHeading")}>
            <ul className="list-disc space-y-1.5 pl-5">
              {SHORTCUT_NOTES.map((note) => (
                <li key={note}>{withAppName(note, brand)}</li>
              ))}
            </ul>
          </ArticleBlock>
        </div>
      </HelpArticleCard>
    </Page>
  );
}
