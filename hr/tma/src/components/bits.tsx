// Small pieces shared by the employee and the HR screens.
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { tEnum } from "@/i18n";
import type { BoardStatus, CorrectionStatus, DayKind } from "@/api/types";
import { Pill, type Tone } from "./ui";

const kindTone: Record<DayKind, Tone> = {
  ON_TIME: "success", LATE: "info", ABSENT: "danger", ON_LEAVE: "neutral", HOLIDAY: "neutral", OFF: "neutral",
  FUTURE: "neutral", TODAY: "neutral", NONE: "neutral",
};
export const KindPill = ({ kind }: { kind: DayKind }) => <Pill tone={kindTone[kind]}>{tEnum("kind", kind)}</Pill>;

const corrTone: Record<CorrectionStatus, Tone> = { PENDING: "info", APPROVED: "success", REJECTED: "danger" };
export const CorrectionPill = ({ status }: { status: CorrectionStatus }) => <Pill tone={corrTone[status]}>{tEnum("corr.status", status)}</Pill>;

const boardTone: Record<BoardStatus, Tone> = { came: "success", late: "info", not_yet: "danger", left: "neutral", off: "neutral", leave: "neutral" };
export const BoardPill = ({ status }: { status: BoardStatus }) => <Pill tone={boardTone[status]}>{tEnum("status", status)}</Pill>;

/** A number with its label, for the rows of totals at the top of a screen. */
export function Tile({ label, value, tone, active, onClick }: { label: string; value: ReactNode; tone?: "danger" | "info" | "success"; active?: boolean; onClick?: () => void }) {
  const body = (
    <>
      <span className={cn("text-[22px] font-bold leading-7 tabular-nums", tone === "danger" && "text-danger", tone === "info" && "text-violet", tone === "success" && "text-brand")}>{value}</span>
      <span className="mt-0.5 truncate text-[11px] font-semibold text-ink-2">{label}</span>
    </>
  );
  const cls = cn("flex min-w-0 flex-col rounded-control bg-surface px-2.5 py-2 text-left shadow-card", active && "ring-2 ring-brand");
  return onClick ? (
    <button type="button" onClick={onClick} aria-pressed={active} className={cn("press min-h-[60px]", cls)}>{body}</button>
  ) : (
    <div className={cls}>{body}</div>
  );
}

export function Chip({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={active} className={cn("press h-9 shrink-0 whitespace-nowrap rounded-full border px-3.5 text-[13px] font-semibold", active ? "border-primary bg-primary text-primary-fg" : "border-line bg-surface text-ink")}>
      {children}
    </button>
  );
}

export function SectionTitle({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="mb-2 mt-5 flex items-center gap-2 px-1">
      <h2 className="flex-1 text-[13px] font-bold uppercase tracking-wide text-ink-2">{children}</h2>
      {aside}
    </div>
  );
}

/** One label–value line of a card. */
export function Line({ label, value, strong, tone }: { label: string; value: ReactNode; strong?: boolean; tone?: "danger" }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1.5">
      <span className="text-ink-2">{label}</span>
      <span className={cn("text-right tabular-nums", strong ? "text-[15px] font-bold" : "font-semibold", tone === "danger" && "text-danger")}>{value}</span>
    </div>
  );
}
