// Bordered section card used inside the detail tabs: title, optional pencil / plus action, divider.
import type { ReactNode } from "react";
import { Pencil, Plus } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { Card, IconButton } from "@/components/ui";

export interface SectionCardProps {
  title: ReactNode;
  /** edit = pencil, add = plus (frame 25 "Job Timeline"). */
  action?: "edit" | "add";
  actionLabel?: string;
  onAction?: () => void;
  /** Custom right slot instead of the icon button. */
  actions?: ReactNode;
  divider?: boolean;
  className?: string;
  children?: ReactNode;
}

export function SectionCard({ title, action, actionLabel, onAction, actions, divider = true, className, children }: SectionCardProps) {
  const t = useT();
  const titleText = typeof title === "string" ? title : t("employees.section.fallbackTitle");
  const label = actionLabel ?? t(action === "add" ? "employees.section.addAria" : "employees.section.editAria", { title: titleText });
  return (
    <Card variant="bordered" className={cn("flex flex-col", className)}>
      <div className={cn("flex items-center justify-between gap-4", divider && "border-b border-line pb-4")}>
        <h3 className="text-lg font-semibold text-ink">{title}</h3>
        {actions ??
          (action ? (
            <IconButton variant="ghost" size="md" aria-label={label} onClick={onAction} className="-my-1 -mr-2 text-ink-3">
              {action === "add" ? <Plus strokeWidth={1.75} /> : <Pencil strokeWidth={1.75} />}
            </IconButton>
          ) : null)}
      </div>
      {children ? <div className={cn(divider ? "pt-5" : "pt-4")}>{children}</div> : null}
    </Card>
  );
}
