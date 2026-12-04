import { useState } from "react";
import { Plus } from "lucide-react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { Button, Card, DateRangePicker, Select, type DateRangeValue } from "@/components/ui";
import { ConfirmDialog, EmptyState, PageHeader, Page } from "@/components/shared";
import { tEnum, useT } from "@/i18n";
import { useDeleteNews, useNewsList } from "../api/hooks";
import type { NewsArticle, NewsStatus } from "../data/news";
import { NewsCard, NewsCardSkeleton } from "../components/NewsCard";

const STATUS_VALUES: readonly NewsStatus[] = ["PUBLISHED", "DRAFT"];

// Reference shows "01 Jan 2023 - 10 Mar 2023"; the range ends today so newly created news is visible.
const DEFAULT_RANGE: DateRangeValue = { from: "2023-01-01", to: new Date().toISOString().slice(0, 10) };

/** Frame 92 (list) and 96 (empty). */
export function NewsListPage() {
  const t = useT();
  const navigate = useNavigate();
  const [status, setStatus] = useState<NewsStatus | "">("");
  const [range, setRange] = useState<DateRangeValue | null>(DEFAULT_RANGE);
  const [deleting, setDeleting] = useState<NewsArticle | null>(null);

  const params = { status, from: range?.from ?? null, to: range?.to ?? null };
  const { data, isLoading, isError, error, refetch } = useNewsList(params);
  const remove = useDeleteNews();

  const hasFilters = status !== "" || range !== DEFAULT_RANGE;
  const rows = data ?? [];

  const statusOptions = [{ value: "", label: t("common.label.allStatus") }, ...STATUS_VALUES.map((value) => ({ value, label: tEnum("news.status", value) }))];

  const confirmDelete = () => {
    if (!deleting) return;
    const article = deleting;
    remove.mutate(article.id, {
      onSuccess: () => {
        setDeleting(null);
        toast.success(t("news.toast.deleted"), { description: t("news.toast.deletedHint", { title: article.title }) });
      },
      onError: (err) => toast.error(t("news.toast.deleteError"), { description: err.message }),
    });
  };

  return (
    <Page>
      <Card className="flex flex-col gap-6" padding="lg">
        <PageHeader
          title={t("news.list.title")}
          subtitle={t("news.list.subtitle")}
          actions={
            <>
              <div className="flex items-center max-sm:w-full max-sm:flex-col max-sm:items-stretch max-sm:gap-2">
                <Select
                  aria-label={t("common.label.status")}
                  options={statusOptions}
                  value={status}
                  onValueChange={(value) => setStatus(value as NewsStatus | "")}
                  className="w-[176px] rounded-r-none max-sm:w-full max-sm:rounded-control"
                />
                <DateRangePicker aria-label={t("common.date.dateRange")} value={range} onChange={setRange} className="-ml-px w-[340px] rounded-l-none max-sm:ml-0 max-sm:w-full max-sm:rounded-control" />
              </div>
              <Button leadingIcon={<Plus />} onClick={() => navigate("new")}>
                {t("common.action.addNew")}
              </Button>
            </>
          }
        />

        {isLoading ? (
          <div className="flex flex-col gap-6" aria-busy="true" aria-label={t("news.list.loading")}>
            {[0, 1, 2, 3].map((key) => (
              <NewsCardSkeleton key={key} />
            ))}
          </div>
        ) : isError ? (
          <EmptyState
            framed
            title={t("news.list.loadError")}
            description={error instanceof Error ? error.message : t("news.list.loadErrorHint")}
            action={
              <Button variant="secondary" onClick={() => void refetch()}>
                {t("common.action.tryAgain")}
              </Button>
            }
          />
        ) : rows.length === 0 ? (
          hasFilters ? (
            <EmptyState
              framed
              size="lg"
              title={t("news.list.noMatchTitle")}
              description={t("news.list.noMatchHint")}
              action={
                <Button
                  variant="secondary"
                  onClick={() => {
                    setStatus("");
                    setRange(DEFAULT_RANGE);
                  }}
                >
                  {t("common.action.clearFilters")}
                </Button>
              }
            />
          ) : (
            <EmptyState
              framed
              size="lg"
              title={t("news.list.emptyTitle")}
              description={t("news.list.emptyHint")}
              action={
                <Button leadingIcon={<Plus />} onClick={() => navigate("new")}>
                  {t("common.action.addNew")}
                </Button>
              }
            />
          )
        ) : (
          <ul className="flex flex-col gap-6">
            {rows.map((article) => (
              <li key={article.id}>
                <NewsCard article={article} onDelete={setDeleting} />
              </li>
            ))}
          </ul>
        )}
      </Card>

      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("news.delete.title")}
        description={deleting ? t("news.delete.description", { title: deleting.title }) : undefined}
        confirmLabel={t("common.confirm.delete")}
        cancelLabel={t("common.confirm.cancel")}
        loading={remove.isPending}
        onConfirm={confirmDelete}
      />
    </Page>
  );
}
