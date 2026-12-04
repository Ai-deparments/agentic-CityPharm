import type { HTMLAttributes, ReactNode } from "react";
import { Info } from "lucide-react";
import { Card, Tooltip } from "@/components/ui";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";

export interface HelpArticleCardProps extends Omit<HTMLAttributes<HTMLDivElement>, "title"> {
  title: ReactNode;
  /** Tooltip of the "(i)" icon next to the title. */
  info: string;
  /** Wrap children in the inner bordered box of frames 133–135. Off for the FAQ list, which draws its own item cards. */
  boxed?: boolean;
}

/** White card with "Section title (i)" and an inner bordered content box. */
export function HelpArticleCard({ title, info, boxed = true, className, children, ...props }: HelpArticleCardProps) {
  const t = useT();
  return (
    <Card className={cn("flex flex-col gap-6", className)} {...props}>
      <div className="flex items-center gap-2">
        <h2 className="text-xl font-semibold text-ink">{title}</h2>
        <Tooltip content={info}>
          <button type="button" aria-label={t("help-center.article.about")} className="grid size-6 place-items-center rounded-full text-ink-2 transition-colors duration-150 hover:text-ink">
            <Info className="size-[18px]" strokeWidth={1.5} />
          </button>
        </Tooltip>
      </div>
      {boxed ? <div className="rounded-card border border-line p-6">{children}</div> : children}
    </Card>
  );
}

/** Sub-heading + gray paragraph used by the article pages. */
export function ArticleBlock({ heading, children, className }: { heading: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn("flex flex-col gap-2.5", className)}>
      <h3 className="text-lg font-semibold leading-6 text-ink">{heading}</h3>
      <div className="text-sm font-medium leading-6 text-ink-2">{children}</div>
    </section>
  );
}
