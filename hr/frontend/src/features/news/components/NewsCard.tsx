import { Pencil, Trash2 } from "lucide-react";
import { useNavigate } from "react-router";
import { IconButton, Skeleton } from "@/components/ui";
import { useT } from "@/i18n";
import type { NewsArticle } from "../data/news";
import { NewsMeta, NewsStatusBadge } from "./NewsMeta";

interface NewsCardProps {
  article: NewsArticle;
  onDelete: (article: NewsArticle) => void;
}

/** Bordered list row of frame 92: title, author / date, status badge, pencil + trash. */
export function NewsCard({ article, onDelete }: NewsCardProps) {
  const t = useT();
  const navigate = useNavigate();
  const open = () => navigate(article.id);
  return (
    <article
      className="group flex cursor-pointer items-start justify-between gap-6 rounded-card border border-line bg-surface px-9 py-8 transition-[border-color,box-shadow] duration-150 ease-out hover:border-line-strong hover:shadow-raised focus-within:border-line-strong"
      onClick={open}
    >
      <div className="min-w-0">
        <h3 className="text-xl font-semibold text-ink">
          <button
            type="button"
            className="rounded-sm text-left outline-none focus-visible:ring-2 focus-visible:ring-brand/60"
            onClick={(event) => {
              event.stopPropagation();
              open();
            }}
          >
            {article.title}
          </button>
        </h3>
        <NewsMeta article={article} className="mt-5" />
      </div>
      <div className="flex shrink-0 flex-col items-end gap-4" onClick={(event) => event.stopPropagation()}>
        <NewsStatusBadge status={article.status} />
        <div className="flex items-center gap-2">
          <IconButton variant="ghost" tone="neutral" aria-label={t("news.card.edit", { title: article.title })} className="text-ink" onClick={() => navigate(`${article.id}/edit`)}>
            <Pencil strokeWidth={1.75} />
          </IconButton>
          <IconButton variant="ghost" tone="delete" aria-label={t("news.card.delete", { title: article.title })} onClick={() => onDelete(article)}>
            <Trash2 strokeWidth={1.75} />
          </IconButton>
        </div>
      </div>
    </article>
  );
}

export function NewsCardSkeleton() {
  return (
    <div className="flex items-start justify-between gap-6 rounded-card border border-line px-9 py-8" aria-hidden>
      <div className="flex-1">
        <Skeleton className="h-5 w-72" />
        <div className="mt-6 flex items-center gap-4">
          <Skeleton shape="circle" className="size-6" />
          <Skeleton className="h-3.5 w-24" />
          <Skeleton className="h-3.5 w-28" />
        </div>
      </div>
      <div className="flex flex-col items-end gap-5">
        <Skeleton className="h-5 w-20" />
        <Skeleton className="h-7 w-20" />
      </div>
    </div>
  );
}
