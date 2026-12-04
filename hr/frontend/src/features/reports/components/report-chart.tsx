import { useState } from "react";
import { Skeleton } from "@/components/ui";
import { ChartLegend, DonutChart, TrackBarChart } from "@/components/shared/charts";
import { t } from "@/i18n";
import { formatInteger, formatPercent } from "@/lib/format";
import type { ChartSpec } from "../data/types";

const DONUT_SIZE = 236;

export function ReportChartSkeleton({ kind }: { kind: "donut" | "bar" | undefined }) {
  if (kind === "bar") {
    return (
      <div aria-busy aria-label={t("reports.page.chartLoading")}>
        <Skeleton shape="block" className="h-[380px] w-full" />
      </div>
    );
  }
  return (
    <div className="flex flex-col items-center gap-7 py-1" aria-busy aria-label={t("reports.page.chartLoading")}>
      <Skeleton shape="circle" style={{ width: DONUT_SIZE, height: DONUT_SIZE }} />
      <Skeleton className="h-3 w-72" />
    </div>
  );
}

/** Renders a report's chart spec with the shared chart kit: thick donut + inline legend (98, 99, 102) or monthly track bars (101, 103, 104). */
export function ReportChart({ spec }: { spec: ChartSpec }) {
  const [active, setActive] = useState<number | null>(null);

  if (spec.kind === "donut") {
    const total = spec.data.reduce((sum, datum) => sum + datum.value, 0);
    return (
      <div className="flex flex-col items-center gap-7 py-1">
        <DonutChart
          data={spec.data}
          size={DONUT_SIZE}
          thickness={Math.round(DONUT_SIZE * 0.27)}
          gap={3.5}
          rounded={false}
          activeIndex={active}
          onActiveIndexChange={setActive}
          valueFormatter={(value) => formatInteger(value)}
        />
        <ChartLegend
          activeIndex={active}
          onHover={setActive}
          items={spec.data.map((datum) => ({
            label: datum.name,
            color: datum.color,
            value: spec.showShare ? formatPercent(total > 0 ? Math.round((datum.value / total) * 100) : 0, 0) : undefined,
          }))}
        />
      </div>
    );
  }

  const highest = spec.data.reduce((top, datum) => Math.max(top, datum.value ?? 0), 0);
  const percent = spec.unit === "percent";
  // Four whole-number steps, never below the reference axis of 0–4 (frames 101, 103, 104).
  const step = Math.max(1, Math.ceil(highest / 4));
  const ceiling = step * 4;
  const ticks = [0, 1, 2, 3, 4].map((index) => index * step);
  return (
    <TrackBarChart
      data={spec.data}
      height={380}
      max={ceiling}
      yTicks={ticks}
      yTickFormatter={(value) => (percent ? formatPercent(value) : formatInteger(value))}
      valueFormatter={(value) => (percent ? formatPercent(value) : formatInteger(value))}
    />
  );
}
