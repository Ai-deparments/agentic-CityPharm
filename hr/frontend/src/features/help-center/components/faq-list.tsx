import { useEffect, useState } from "react";
import { differenceInCalendarDays, parseISO } from "date-fns";
import { CalendarDays, ThumbsUp } from "lucide-react";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger, Button, Skeleton } from "@/components/ui";
import { EmptyState } from "@/components/shared";
import { t, useT } from "@/i18n";
import { cn } from "@/lib/cn";
import type { FaqItem } from "../data/types";

export function updatedLabel(iso: string): string {
  const days = differenceInCalendarDays(new Date(), parseISO(iso));
  if (days <= 0) return t("help-center.faq.updatedToday");
  if (days === 1) return t("help-center.faq.updatedYesterday");
  if (days <= 7) return t("help-center.faq.updatedDaysAgo", { days });
  return t("help-center.faq.updatedLongAgo");
}

export interface FaqListProps {
  items: readonly FaqItem[] | undefined;
  loading: boolean;
  query: string;
  onToggleLike: (id: string) => void;
  onClearSearch: () => void;
}

/** Accordion of FAQ cards. Every answer starts expanded, as the reference draws them (frame 132); a click collapses it. */
export function FaqList({ items, loading, query, onToggleLike, onClearSearch }: FaqListProps) {
  const t = useT();
  const [open, setOpen] = useState<string[]>([]);
  // Every item opens the first time it appears (initial load and new search hits); items the user closed stay closed.
  const [known, setKnown] = useState<Set<string>>(new Set());
  useEffect(() => {
    if (!items) return;
    const fresh = items.filter((faq) => !known.has(faq.id)).map((faq) => faq.id);
    if (fresh.length) {
      setKnown((prev) => new Set([...prev, ...fresh]));
      setOpen((prev) => [...prev, ...fresh.filter((id) => !prev.includes(id))]);
    }
  }, [items, known]);

  if (loading && !items) {
    return (
      <div className="flex flex-col gap-4" aria-busy aria-label={t("common.state.loading")}>
        {Array.from({ length: 3 }, (_, index) => (
          <div key={index} className="rounded-card border border-line p-6">
            <Skeleton className="h-4 w-80" />
            <Skeleton className="mt-5 w-full" />
            <Skeleton className="mt-3 w-2/3" />
            <div className="mt-6 flex justify-between">
              <Skeleton className="w-40" />
              <Skeleton className="w-10" />
            </div>
          </div>
        ))}
      </div>
    );
  }

  if (!items?.length) {
    return (
      <EmptyState
        title={query ? t("help-center.faq.emptyQueryTitle", { query }) : t("help-center.faq.emptyTitle")}
        description={query ? t("help-center.faq.emptyQueryDescription") : t("help-center.faq.emptyDescription")}
        action={
          query ? (
            <Button variant="outline" onClick={onClearSearch}>
              {t("help-center.index.clearSearch")}
            </Button>
          ) : undefined
        }
      />
    );
  }

  return (
    <Accordion type="multiple" value={open} onValueChange={setOpen} aria-label={t("help-center.faq.listAria")}>
      {items.map((faq) => (
        <AccordionItem key={faq.id} value={faq.id}>
          <AccordionTrigger className="min-h-[56px] py-4 text-base">{faq.question}</AccordionTrigger>
          <AccordionContent>
            <p>{faq.answer}</p>
            <div className="mt-5 flex items-center justify-between gap-4">
              <span className="flex items-center gap-2 text-xs font-medium text-ink-2">
                <CalendarDays className="size-4" strokeWidth={1.5} aria-hidden />
                {updatedLabel(faq.updatedAt)}
              </span>
              <button
                type="button"
                aria-pressed={faq.liked}
                aria-label={faq.liked ? t("help-center.faq.unlikeAria") : t("help-center.faq.likeAria")}
                onClick={() => onToggleLike(faq.id)}
                className={cn(
                  "flex items-center gap-2 rounded-sm px-1 text-sm font-semibold outline-none transition-colors duration-150 focus-visible:shadow-focus",
                  faq.liked ? "text-brand" : "text-ink hover:text-brand",
                )}
              >
                <ThumbsUp className={cn("size-[18px] transition-transform duration-150 active:scale-95", faq.liked && "fill-brand-soft")} strokeWidth={1.5} aria-hidden />
                <span className="tabular-nums">{faq.likes}</span>
              </button>
            </div>
          </AccordionContent>
        </AccordionItem>
      ))}
    </Accordion>
  );
}
