import { useState } from "react";
import { Pencil, Trash2 } from "lucide-react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";
import { Button, Card, IconButton, Skeleton } from "@/components/ui";
import { ConfirmDialog, EmptyState, Page, PageHeader, RichTextContent } from "@/components/shared";
import { useT } from "@/i18n";
import { useDeleteNews, useNewsArticle } from "../api/hooks";
import { NewsMeta } from "../components/NewsMeta";

/** Frame 93: article title, breadcrumb "List News > Detail", meta row with edit / delete, bordered body. */
export function NewsDetailPage() {
  const t = useT();
  const { newsId } = useParams<{ newsId: string }>();
  const navigate = useNavigate();
  const { data: article, isLoading, isError, error } = useNewsArticle(newsId);
  const remove = useDeleteNews();
  const [confirming, setConfirming] = useState(false);

  const breadcrumb = [{ label: t("news.detail.breadcrumbList"), to: "/news" }, { label: t("news.detail.breadcrumbDetail") }];

  if (isLoading) {
    return (
      <Page>
        <Card padding="lg" aria-busy="true" aria-label={t("news.detail.loading")}>
          <Skeleton className="h-7 w-80" />
          <Skeleton className="mt-4 h-3.5 w-32" />
          <div className="mt-7 flex items-center gap-4">
            <Skeleton shape="circle" className="size-6" />
            <Skeleton className="h-3.5 w-24" />
            <Skeleton className="h-3.5 w-28" />
            <Skeleton className="h-5 w-20" />
          </div>
          <Skeleton shape="block" className="mt-8 h-[420px] w-full" />
        </Card>
      </Page>
    );
  }

  if (isError || !article) {
    return (
      <Page>
        <Card padding="lg">
          <PageHeader title={t("news.detail.title")} breadcrumb={breadcrumb} />
          <EmptyState
            className="mt-6"
            framed
            title={t("news.error.notFoundTitle")}
            description={error instanceof Error ? error.message : t("news.error.notFound")}
            action={
              <Button variant="secondary" onClick={() => navigate("/news")}>
                {t("news.action.backToList")}
              </Button>
            }
          />
        </Card>
      </Page>
    );
  }

  const confirmDelete = () =>
    remove.mutate(article.id, {
      onSuccess: () => {
        toast.success(t("news.toast.deleted"), { description: t("news.toast.deletedHint", { title: article.title }) });
        navigate("/news", { replace: true });
      },
      onError: (err) => toast.error(t("news.toast.deleteError"), { description: err.message }),
    });

  return (
    <Page>
      <Card padding="lg">
        <PageHeader title={article.title} breadcrumb={breadcrumb} />
        <div className="mt-7 flex items-center justify-between gap-6">
          <NewsMeta article={article} showStatus />
          <div className="flex items-center gap-2">
            <IconButton variant="ghost" tone="neutral" aria-label={t("news.detail.edit")} className="text-ink" onClick={() => navigate("edit")}>
              <Pencil strokeWidth={1.75} />
            </IconButton>
            <IconButton variant="ghost" tone="delete" aria-label={t("news.detail.delete")} onClick={() => setConfirming(true)}>
              <Trash2 strokeWidth={1.75} />
            </IconButton>
          </div>
        </div>

        <div className="mt-6 overflow-hidden rounded-card border border-line">
          {article.coverUrl ? <img src={article.coverUrl} alt="" className="max-h-[360px] w-full object-cover" /> : null}
          <RichTextContent html={article.body} className="px-7 py-7 text-sm font-medium leading-relaxed text-ink" />
        </div>
      </Card>

      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={t("news.delete.title")}
        description={t("news.delete.description", { title: article.title })}
        confirmLabel={t("common.confirm.delete")}
        cancelLabel={t("common.confirm.cancel")}
        loading={remove.isPending}
        onConfirm={confirmDelete}
      />
    </Page>
  );
}
