import { useState } from "react";
import { cn } from "@/lib/cn";
import { tEnum, useT } from "@/i18n";
import { Badge, Button, Drawer, Switch } from "@/components/ui";
import { PLANS } from "../data/seed";
import type { BillingCycle, Plan } from "../data/types";
import { PlanCard } from "./PlanCard";

export interface PickPlanDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onPick: (plan: Plan, cycle: BillingCycle) => void;
  currentPlanId?: string;
}

/** Frame 121 — "Pick a Plan" wide drawer with the MONTHLY / ANNUAL switch and three plan cards. */
export function PickPlanDrawer({ open, onOpenChange, onPick, currentPlanId }: PickPlanDrawerProps) {
  const t = useT();
  const [cycle, setCycle] = useState<BillingCycle>("annual");
  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      size="lg"
      title={t("settings.pickPlan.title")}
      headerExtra={
        <div className="flex items-center gap-3 pt-1 normal-case tracking-normal">
          <span className={cn("text-xs font-bold uppercase tracking-[0.04em]", cycle === "monthly" ? "text-ink" : "text-ink-3")}>{tEnum("settings.billingCycle", "monthly")}</span>
          <Switch aria-label={t("settings.pickPlan.annualAria")} checked={cycle === "annual"} onCheckedChange={(on) => setCycle(on ? "annual" : "monthly")} />
          <span className={cn("text-xs font-bold uppercase tracking-[0.04em]", cycle === "annual" ? "text-ink" : "text-ink-3")}>{tEnum("settings.billingCycle", "annual")}</span>
          <Badge tone="warn" size="sm">
            {t("settings.pickPlan.save")}
          </Badge>
        </div>
      }
    >
      <div className="flex flex-col gap-6">
        {PLANS.map((plan) => (
          <PlanCard
            key={plan.id}
            plan={plan}
            cycle={cycle}
            action={
              <Button onClick={() => onPick(plan, cycle)} className="min-w-[200px] shrink-0" variant={plan.id === currentPlanId ? "secondary" : "primary"}>
                {plan.id === currentPlanId ? t("settings.pickPlan.current") : t("settings.pickPlan.pick")}
              </Button>
            }
          />
        ))}
      </div>
    </Drawer>
  );
}
