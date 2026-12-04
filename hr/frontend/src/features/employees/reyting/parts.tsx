// The rating's building blocks: the score square, the radar (plain SVG), the axis rows with their source numbers and
// the «?» with each axis' formula. Colours only by meaning (the palette's ok / warn / bad); no strips, no glow.
import { Link } from "react-router";
import { CircleHelp } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui";
import { useLocaleStore, useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatDate, formatInteger, formatMoney } from "@/lib/format";
import { linkFor, pick, radar, rings, shape, toneOf, toneOfScore, type Tone } from "./lib";
import type { AxisMeta, AxisValue, Fact, Grade, RatedPerson } from "./types";

const TONE_BOX: Record<Tone, string> = {
  ok: "bg-[var(--hr-ok-soft)] text-[var(--hr-ok)]",
  warn: "bg-[var(--hr-warn-soft)] text-[var(--hr-warn)]",
  bad: "bg-[var(--hr-bad-soft)] text-[var(--hr-bad)]",
  none: "bg-subtle text-ink-3",
};
const TONE_TEXT: Record<Tone, string> = {
  ok: "text-[var(--hr-ok)]",
  warn: "text-[var(--hr-warn)]",
  bad: "text-[var(--hr-bad)]",
  none: "text-ink-3",
};

export function useLocale(): string {
  return useLocaleStore((s) => s.locale);
}

/** The big score in its square with the grade under it (A'LO / YAXSHI / …); «—» when nothing could be counted. */
export function ScoreBox({ score, grade, size = "md" }: { score: number | null; grade: Grade | null; size?: "md" | "lg" }) {
  const t = useT();
  const tone = toneOf(grade);
  return (
    <div className={cn("flex shrink-0 flex-col items-center justify-center rounded-xl", TONE_BOX[tone], size === "lg" ? "size-24" : "size-[68px]")}>
      <span className={cn("font-bold leading-none tabular-nums", size === "lg" ? "text-4xl" : "text-[26px]")}>{score ?? "—"}</span>
      <span className={cn("mt-1 font-semibold tracking-wide", size === "lg" ? "text-xs" : "text-[10px]")}>
        {grade ? t(`reyting.grade.${grade}`) : t("reyting.noScore")}
      </span>
    </div>
  );
}

/** The radar of the scored axes: rings at 25/50/75/100, a spoke per axis, the shape through the axes WITH a score
 * only (an axis without data is a hollow mark at its label, never a point at 0). */
export function Radar({ axes, values, size = 220, labels = true, className }: {
  axes: readonly AxisMeta[];
  values: Record<string, AxisValue | undefined>;
  size?: number;
  labels?: boolean;
  className?: string;
}) {
  const locale = useLocale();
  const pad = labels ? 46 : 8;
  const pts = radar(axes, values, size, pad);
  if (pts.length < 3) return null;
  const poly = shape(pts);
  const marks = pts.filter((p) => p.px !== null);
  const label = (key: string) => pick(locale, axes.find((a) => a.key === key)?.label);
  return (
    <svg viewBox={`0 0 ${size} ${size}`} className={cn("block h-auto w-full overflow-visible", className)} role="img"
         aria-label={pts.map((p) => `${label(p.key)}: ${values[p.key]?.score ?? "—"}`).join(", ")}>
      {rings(pts, size).map((r, i) => (
        <polygon key={i} points={r} fill="none" stroke="var(--color-line-strong)" strokeWidth={i === 3 ? 1 : 0.75} />
      ))}
      {pts.map((p) => (
        <line key={p.key} x1={size / 2} y1={size / 2} x2={p.x} y2={p.y} stroke="var(--color-line)" strokeWidth={0.75} />
      ))}
      {marks.length >= 3 ? (
        <polygon points={poly} fill="var(--color-brand)" fillOpacity={0.14} stroke="var(--color-brand)" strokeWidth={1.75} strokeLinejoin="round" />
      ) : marks.length === 2 ? (
        <polyline points={poly} fill="none" stroke="var(--color-brand)" strokeWidth={1.75} />
      ) : null}
      {marks.map((p) => (
        <circle key={p.key} cx={p.px!} cy={p.py!} r={3} fill="var(--color-surface)" stroke="var(--color-brand)" strokeWidth={1.75} />
      ))}
      {pts.filter((p) => p.px === null).map((p) => (
        <circle key={`n-${p.key}`} cx={p.x} cy={p.y} r={3} fill="var(--color-surface)" stroke="var(--color-ink-3)" strokeWidth={1} strokeDasharray="2 1.5" />
      ))}
      {labels
        ? pts.map((p) => {
            const v = values[p.key];
            const has = v?.status === "ok" && v.score !== null;
            return (
              <text key={`l-${p.key}`} x={p.lx} y={p.ly} textAnchor={p.anchor} dominantBaseline="middle" className="fill-ink-2 text-[10px] font-medium">
                {label(p.key)}
                <tspan className={cn("font-bold", has ? "fill-ink" : "fill-ink-3")} dx={4}>{has ? v!.score : "—"}</tspan>
              </text>
            );
          })
        : null}
    </svg>
  );
}

/** The «?» with an axis' formula (one sentence with an example, from the server). */
export function Formula({ axis, className }: { axis: AxisMeta; className?: string }) {
  const t = useT();
  const locale = useLocale();
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button type="button" aria-label={`${t("reyting.howCounted")}: ${pick(locale, axis.label)}`}
                className={cn("grid size-6 shrink-0 place-items-center rounded-full text-icon transition-colors duration-150 hover:bg-subtle hover:text-ink-2", className)}>
          <CircleHelp className="size-4" strokeWidth={1.75} />
        </button>
      </PopoverTrigger>
      <PopoverContent padding="md" className="max-w-[300px]">
        <p className="text-xs font-semibold uppercase tracking-wide text-ink-3">{t("reyting.howCounted")}</p>
        <p className="mt-1.5 text-sm text-ink">{pick(locale, axis.formula)}</p>
      </PopoverContent>
    </Popover>
  );
}

export function factText(f: Fact, t: ReturnType<typeof useT>): string {
  if (f.value === null || f.value === undefined) return "—";
  if (f.kind === "money" && typeof f.value === "number") return formatMoney(f.value);
  if (f.kind === "percent" && typeof f.value === "number") return `${formatInteger(f.value)}%`;
  if (f.kind === "minutes" && typeof f.value === "number") return t("reyting.minutes", { n: formatInteger(f.value) });
  if (f.kind === "date" && typeof f.value === "string") return formatDate(f.value);
  if (f.kind === "text" && f.value === "not_kept") return t("reyting.fact.notKept");
  return typeof f.value === "number" ? formatInteger(f.value) : String(f.value);
}

/** One axis' value as a short word: its score, or why there is none. */
export function AxisScore({ value, className }: { value: AxisValue | undefined; className?: string }) {
  const t = useT();
  if (!value || value.status === "no_data") return <span className={cn("whitespace-nowrap text-xs font-medium text-ink-3", className)}>{t("reyting.status.no_data")}</span>;
  if (value.status === "not_connected") return <span className={cn("whitespace-nowrap text-xs font-medium text-ink-3", className)}>{t("reyting.status.not_connected")}</span>;
  if (value.status === "info") return <span className={cn("whitespace-nowrap text-xs font-medium text-ink-3", className)}>{t("reyting.status.info")}</span>;
  return <span className={cn("text-sm font-bold tabular-nums", TONE_TEXT[toneOfScore(value.score)], className)}>{value.score}</span>;
}

/** The axis rows of a card: name (a link to its HR section), score or status, a thin bar for a score. */
export function AxisRows({ axes, person, month, compact = false }: { axes: readonly AxisMeta[]; person: RatedPerson; month: string; compact?: boolean }) {
  const t = useT();
  const locale = useLocale();
  return (
    <ul className={cn("flex flex-col", compact ? "gap-1.5" : "gap-2.5")}>
      {axes.map((a) => {
        const v = person.axes[a.key];
        const scored = v?.status === "ok" && v.score !== null;
        return (
          <li key={a.key} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3">
            <Link to={linkFor(a, person.ref, month)} title={t("reyting.goTo", { axis: pick(locale, a.label) })}
                  className="truncate text-sm text-ink-2 underline-offset-2 hover:text-ink hover:underline">
              {pick(locale, a.label)}
            </Link>
            <AxisScore value={v} />
            {!compact && a.scored ? (
              <div className="col-span-2 mt-1 h-1 overflow-hidden rounded-full bg-subtle">
                {scored ? <div className={cn("h-full rounded-full", toneOfScore(v!.score) === "ok" ? "bg-[var(--hr-ok)]" : toneOfScore(v!.score) === "warn" ? "bg-[var(--hr-warn)]" : "bg-[var(--hr-bad)]")} style={{ width: `${v!.score}%` }} /> : null}
              </div>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}
