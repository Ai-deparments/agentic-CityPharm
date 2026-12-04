import { Clock } from "lucide-react";
import { Avatar, Badge } from "@/components/ui";
import { employeeOr } from "@/lib/directory";
import { tEnum, useT } from "@/i18n";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/cn";
import type { NewsArticle } from "../data/news";

/** Author avatar + name, clock + date, optional status badge — the meta row of frames 92 and 93. */
export function NewsMeta({ article, showStatus = false, className }: { article: NewsArticle; showStatus?: boolean; className?: string }) {
  const t = useT();
  const author = employeeOr(article.authorId, article.authorName);
  const name = author?.name ?? t("news.card.unknownAuthor");
  return (
    <div className={cn("flex flex-wrap items-center gap-x-4 gap-y-2 text-sm font-medium text-ink-2", className)}>
      <span className="flex items-center gap-2">
        <Avatar name={name} tint={author?.avatarTint} size="xs" />
        <span className="text-ink">{name}</span>
      </span>
      <span className="flex items-center gap-1.5 text-ink-3">
        <Clock className="size-4" strokeWidth={1.75} aria-hidden />
        <time dateTime={article.date}>{formatDate(article.date)}</time>
      </span>
      {showStatus ? <NewsStatusBadge status={article.status} /> : null}
    </div>
  );
}

export function NewsStatusBadge({ status }: { status: NewsArticle["status"] }) {
  useT();
  return (
    <Badge tone={status === "PUBLISHED" ? "success" : "neutral"} size="sm">
      {tEnum("news.status", status)}
    </Badge>
  );
}
