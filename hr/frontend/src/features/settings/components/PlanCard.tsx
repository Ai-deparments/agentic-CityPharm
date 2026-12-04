import type { ReactNode } from "react";
import { Check, ChevronDown } from "lucide-react";
import { cn } from "@/lib/cn";
import { Badge, Card } from "@/components/ui";
import { tEnum, useT } from "@/i18n";
import { formatMoney } from "@/lib/format";
import type { BillingCycle, Plan } from "../data/types";

export const planUnitPrice = (plan: Plan, cycle: BillingCycle) => (cycle === "annual" ? plan.annualMonthlyPrice : plan.monthlyPrice);

export interface PlanCardProps {
  plan: Plan;
  cycle: BillingCycle;
  /** Right side of the header: the "Pick Plan" button or a collapse chevron. */
  action?: ReactNode;
  /** Hide the feature list (collapsed card in the amount drawer). */
  collapsed?: boolean;
  onToggleCollapsed?: () => void;
  className?: string;
}

/** Frames 121–122 — pricing plan card: name + badge, tagline, big green price, check list, trial footnote. */
export function PlanCard({ plan, cycle, action, collapsed = false, onToggleCollapsed, className }: PlanCardProps) {
  const t = useT();
  return (
    <Card variant="bordered" padding="md" className={cn("flex flex-col", className)}>
      <div className="flex items-start justify-between gap-6">
        <div className="min-w-0">
          <div className="flex items-center gap-3">
            <h3 className="text-xl font-semibold text-ink">{tEnum("settings.planId", plan.id, plan.name)}</h3>
            {plan.badge ? (
              <Badge variant="solid" tone={plan.badge.tone}>
                {plan.badge.label}
              </Badge>
            ) : null}
          </div>
          <p className="mt-2.5 text-sm font-medium text-ink-2">{plan.tagline}</p>
        </div>
        {onToggleCollapsed ? (
          <button
            type="button"
            aria-expanded={!collapsed}
            aria-label={collapsed ? t("settings.plan.showDetails") : t("settings.plan.hideDetails")}
            onClick={onToggleCollapsed}
            className="grid size-8 shrink-0 place-items-center rounded-sm text-ink outline-none transition-colors duration-150 hover:bg-subtle focus-visible:shadow-focus"
          >
            <ChevronDown className={cn("size-5 transition-transform duration-200 ease-out", collapsed && "-rotate-90")} strokeWidth={2} aria-hidden />
          </button>
        ) : (
          action
        )}
      </div>
      <div className="my-5 h-px bg-line" />
      <div className="flex items-baseline gap-3">
        <span className="text-[32px] font-bold leading-none text-brand">{formatMoney(planUnitPrice(plan, cycle))}</span>
        <span className="text-sm font-medium text-ink-3">{t("settings.plan.perEmployeeMonth")}</span>
      </div>
      {!collapsed ? (
        <>
          <div className="my-5 h-px bg-line" />
          {plan.lead ? <p className="mb-4 text-base font-semibold text-ink">{plan.lead}</p> : null}
          <ul className="flex flex-col gap-3.5">
            {plan.features.map((feature) => (
              <li key={feature} className="flex items-center gap-3 text-base font-medium text-ink">
                <Check className="size-[18px] shrink-0 text-brand" strokeWidth={2.25} aria-hidden />
                {feature}
              </li>
            ))}
          </ul>
          {plan.trial ? (
            <>
              <div className="my-5 h-px bg-line" />
              <p className="text-sm font-medium text-ink-3">{t("settings.plan.trial")}</p>
            </>
          ) : null}
        </>
      ) : null}
    </Card>
  );
}
