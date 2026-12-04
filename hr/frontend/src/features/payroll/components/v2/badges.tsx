// Status and kind badges of the payroll v2 pages: one tone per value, labels from the payrollV2 dictionary.
import { Badge, type BadgeTone } from "@/components/ui/badge";
import { tEnum, useT } from "@/i18n";
import type { AdjustmentV2, AdvanceKind, AdvanceStatus, LineCategory, PeriodStatus } from "../../data/types-v2";

const PERIOD_TONE: Record<PeriodStatus, BadgeTone> = { DRAFT: "neutral", CALCULATED: "info", FROZEN: "violet", PAID: "success" };

export function PeriodStatusBadge({ status, stale = false }: { status: PeriodStatus; stale?: boolean }) {
  const t = useT();
  const badge = (
    <Badge tone={PERIOD_TONE[status] ?? "neutral"} fixed>
      {tEnum("payrollV2.periodStatus", status)}
    </Badge>
  );
  if (!stale) return badge;
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      {badge}
      <Badge tone="warn" fixed title={t("payrollV2.periods.staleHint")}>
        {t("payrollV2.periods.stale")}
      </Badge>
    </span>
  );
}

const KIND_TONE: Record<AdjustmentV2["kind"], BadgeTone> = { FINE: "danger", BONUS: "success", CORRECTION: "info" };

export function AdjustmentKindBadge({ kind }: { kind: AdjustmentV2["kind"] }) {
  useT();
  return <Badge tone={KIND_TONE[kind] ?? "neutral"}>{tEnum("payrollV2.kind", kind)}</Badge>;
}

export function AdjustmentStatusBadge({ status }: { status: AdjustmentV2["status"] }) {
  useT();
  return <Badge tone={status === "ACTIVE" ? "success" : "neutral"}>{tEnum("payrollV2.adjustmentStatus", status)}</Badge>;
}

const ADVANCE_KIND_TONE: Record<AdvanceKind, BadgeTone> = { ADVANCE: "orange", DEBT: "violet" };

export function AdvanceKindBadge({ kind }: { kind: AdvanceKind }) {
  useT();
  return <Badge tone={ADVANCE_KIND_TONE[kind] ?? "neutral"}>{tEnum("payrollV2.advanceKind", kind)}</Badge>;
}

const ADVANCE_STATUS_TONE: Record<AdvanceStatus, BadgeTone> = { OPEN: "info", CLOSED: "success", CANCELLED: "neutral" };

export function AdvanceStatusBadge({ status }: { status: AdvanceStatus }) {
  useT();
  return <Badge tone={ADVANCE_STATUS_TONE[status] ?? "neutral"}>{tEnum("payrollV2.advanceStatus", status)}</Badge>;
}

const CATEGORY_TONE: Partial<Record<LineCategory, BadgeTone>> = {
  RECURRING: "teal",
  ONE_OFF: "teal",
  OVERTIME: "teal",
  COMMISSION: "success",
  KPI: "success",
  SENIORITY: "success",
  BONUS: "success",
  OFFSET: "info",
  CORRECTION: "info",
  DEDUCTION: "orange",
  FINE: "danger",
  ADVANCE: "orange",
  DEBT: "violet",
};

export function LineCategoryBadge({ category }: { category: LineCategory | string }) {
  useT();
  return (
    <Badge tone={CATEGORY_TONE[category as LineCategory] ?? "neutral"} size="sm">
      {tEnum("payrollV2.category", category)}
    </Badge>
  );
}
