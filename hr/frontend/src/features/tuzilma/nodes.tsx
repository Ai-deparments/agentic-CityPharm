// The cards on the canvas: a department (a soft frame with its numbers and formulas), a person, and the owner's own
// blocks (a note, a future vacancy, a frame). Plain cards: one border, a soft shadow on hover, no stripes or glows.
import { createContext, memo, useContext } from "react";
import { Handle, NodeResizer, Position, type NodeProps } from "@xyflow/react";
import { Building2, StickyNote, UserPlus, Users } from "lucide-react";

import { Avatar } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatInteger, formatMoney } from "@/lib/format";
import { t, tEnum, type MessageKey } from "@/i18n";
import type { Block, ColorName, DepartmentInfo, Person } from "./api";

export interface ViewState {
  edit: boolean;
  compact: boolean;
  /** People that match the search and the branch filter; null = no filter (everyone bright). */
  match: Set<number> | null;
  departmentName: (id: number | null | undefined) => string;
}

export const ViewContext = createContext<ViewState>({ edit: false, compact: false, match: null, departmentName: () => "" });

export const TINT: Record<ColorName, { box: string; dot: string }> = {
  none: { box: "bg-surface border-line", dot: "bg-line-strong" },
  green: { box: "bg-brand-soft border-brand/25", dot: "bg-brand" },
  blue: { box: "bg-info-soft border-info/25", dot: "bg-info" },
  violet: { box: "bg-violet-soft border-violet/25", dot: "bg-violet" },
  orange: { box: "bg-orange-soft border-orange/30", dot: "bg-orange" },
  teal: { box: "bg-teal-soft border-teal/40", dot: "bg-teal" },
  yellow: { box: "bg-yellow-soft border-warn/30", dot: "bg-warn" },
  gray: { box: "bg-subtle border-line-strong", dot: "bg-ink-3" },
};

export const EDGE_COLOR: Record<ColorName, string> = {
  none: "var(--color-ink-2)",
  green: "var(--color-brand)",
  blue: "var(--color-info)",
  violet: "var(--color-violet)",
  orange: "var(--color-orange)",
  teal: "#12a594",
  yellow: "var(--color-warn)",
  gray: "var(--color-ink-3)",
};

const handle = "!size-2.5 !min-w-0 !rounded-full !border-2 !border-surface !bg-ink-3 transition-opacity duration-150";

function Handles({ edit }: { edit: boolean }) {
  const cls = cn(handle, edit ? "opacity-0 group-hover/node:opacity-100" : "!pointer-events-none opacity-0");
  return (
    <>
      <Handle id="t" type="target" position={Position.Top} className={cls} isConnectable={edit} />
      <Handle id="b" type="source" position={Position.Bottom} className={cls} isConnectable={edit} />
    </>
  );
}

// The four starting formulas carry their Uzbek name from the server; while it is unchanged, show it in the UI language.
const DEFAULT_LABEL: Record<string, string> = { jami: "Xodimlar", vakansiya: "Ochiq vakansiyalar", fot: "Ish haqi fondi", staj: "Oʻrtacha staj (yil)" };

export function formulaLabel(f: { key: string; label: string }): string {
  return DEFAULT_LABEL[f.key] === f.label ? t(`tuzilma.formula.default.${f.key}` as MessageKey) : f.label;
}

export function formulaText(value: number | null, money: boolean): string {
  if (value === null) return "—";
  if (money) return formatMoney(value);
  return Number.isInteger(value) ? formatInteger(value) : value.toLocaleString("ru-RU", { maximumFractionDigits: 2 });
}

// ------------------------------------------------------------------ department
export interface DeptData extends Record<string, unknown> { dept: DepartmentInfo; color: ColorName; head: string }

export const DepartmentNode = memo(function DepartmentNode({ data, selected }: NodeProps & { data: DeptData }) {
  const view = useContext(ViewContext);
  const { dept, color, head } = data;
  const count = dept.stats.count ?? 0;
  const formulas = dept.formulas.filter((f) => !f.hidden);
  const name = dept.id === null ? t("tuzilma.noDepartment") : dept.name;
  return (
    <div
      className={cn(
        "group/node h-full w-full rounded-[22px] border transition-[box-shadow,border-color] duration-200 ease-out",
        TINT[color].box,
        selected && "shadow-[0_0_0_2px_var(--color-brand)]",
      )}
    >
      <Handles edit={view.edit} />
      <div className="flex items-start gap-3 px-5 pt-4">
        <span className="grid size-9 shrink-0 place-items-center rounded-full bg-app text-icon">
          <Building2 className="size-[18px]" strokeWidth={1.75} aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-[15px] font-bold leading-5 text-ink" title={name}>{name}</p>
          <p className="mt-0.5 truncate text-xs font-medium text-ink-2">
            {t("tuzilma.peopleCount", { count })}
            {head ? <span className="text-ink-3"> · {t("tuzilma.head", { name: head })}</span> : null}
          </p>
        </div>
      </div>
      {formulas.length ? (
        <div className="mx-4 mt-3 grid grid-cols-2 gap-2">
          {formulas.map((f) => (
            <div key={f.key} className="min-w-0 rounded-[14px] bg-app/80 px-3 py-1.5" title={f.error || formulaLabel(f)}>
              <p className="truncate text-[11px] font-medium leading-4 text-ink-3">{formulaLabel(f)}</p>
              <p className={cn("truncate text-sm font-bold tabular-nums leading-5", f.error ? "text-danger" : "text-ink")}>
                {f.error ? t("tuzilma.formula.error") : formulaText(f.value, f.money)}
              </p>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
});

// ------------------------------------------------------------------ person
export interface PersonData extends Record<string, unknown> { person: Person }

const STATUS_DOT: Record<string, string> = {
  ACTIVE: "bg-brand",
  ONBOARDING: "bg-info",
  PROBATION: "bg-violet",
  ON_LEAVE: "bg-warn",
  OFFBOARDING: "bg-orange",
  INACTIVE: "bg-ink-3",
};

export const PersonNode = memo(function PersonNode({ data, selected }: NodeProps & { data: PersonData }) {
  const view = useContext(ViewContext);
  const p = data.person;
  const dim = view.match !== null && !view.match.has(p.id);
  const hit = view.match !== null && view.match.has(p.id);
  return (
    <div
      className={cn(
        "group/node flex h-full w-full cursor-pointer items-center gap-3 rounded-[18px] border bg-surface px-3.5",
        "transition-[opacity,box-shadow,border-color,transform] duration-200 ease-out hover:border-line-strong hover:shadow-raised",
        dim ? "opacity-30" : "opacity-100",
        hit ? "border-brand shadow-[0_0_0_3px_var(--color-brand-soft)]" : "border-line",
        selected && "border-brand",
      )}
      title={t("tuzilma.openPerson", { name: p.name })}
    >
      <Handles edit={view.edit} />
      <Avatar name={p.name} src={p.avatarUrl || undefined} tint={p.avatarTint} size="md" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold leading-5 text-ink">{p.name}</p>
        <p className="truncate text-xs font-medium leading-4 text-ink-2">{p.jobTitle || t("tuzilma.noJob")}</p>
        <p className="mt-0.5 flex items-center gap-1.5 truncate text-[11px] font-medium leading-4 text-ink-3">
          <span className={cn("size-1.5 shrink-0 rounded-full", STATUS_DOT[p.status] ?? "bg-ink-3")} aria-hidden />
          <span className="truncate">{p.status === "ACTIVE" ? p.office || tEnum("tuzilma.status", p.status) : tEnum("tuzilma.status", p.status)}</span>
        </p>
      </div>
    </div>
  );
});

// ------------------------------------------------------------------ own blocks
export interface BlockData extends Record<string, unknown> { block: Block }

export const NoteNode = memo(function NoteNode({ data, selected }: NodeProps & { data: BlockData }) {
  const view = useContext(ViewContext);
  const b = data.block;
  const tint = TINT[b.color === "none" ? "yellow" : b.color];
  return (
    <div className={cn("group/node h-full w-full rounded-[18px] border px-4 py-3 shadow-card", tint.box, selected && "shadow-[0_0_0_2px_var(--color-brand)]")}>
      <Handles edit={view.edit} />
      <p className="mb-1 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-ink-3">
        <StickyNote className="size-3.5" strokeWidth={2} aria-hidden /> {t("tuzilma.block.note")}
      </p>
      <p className="line-clamp-5 whitespace-pre-wrap break-words text-sm font-medium leading-5 text-ink">{b.text || t("tuzilma.block.emptyText")}</p>
    </div>
  );
});

export const VacancyNode = memo(function VacancyNode({ data, selected }: NodeProps & { data: BlockData }) {
  const view = useContext(ViewContext);
  const b = data.block;
  const tint = TINT[b.color];
  return (
    <div
      className={cn(
        "group/node flex h-full w-full items-center gap-3 rounded-[18px] border border-dashed px-3.5",
        b.color === "none" ? "border-line-strong bg-surface/70" : tint.box,
        selected && "border-solid border-brand",
      )}
    >
      <Handles edit={view.edit} />
      <span className="grid size-10 shrink-0 place-items-center rounded-full border border-dashed border-line-strong text-icon">
        <UserPlus className="size-[18px]" strokeWidth={1.75} aria-hidden />
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold leading-5 text-ink">{b.text || t("tuzilma.block.vacancy")}</p>
        <p className="truncate text-xs font-medium leading-4 text-ink-2">{t("tuzilma.vacancy.places", { count: b.count ?? 1 })}</p>
        <p className="truncate text-[11px] font-medium leading-4 text-ink-3">{view.departmentName(b.departmentId) || t("tuzilma.vacancy.future")}</p>
      </div>
    </div>
  );
});

export const FrameNode = memo(function FrameNode({ data, selected }: NodeProps & { data: BlockData }) {
  const view = useContext(ViewContext);
  const b = data.block;
  return (
    <div className={cn("group/node h-full w-full rounded-[28px] border", b.color === "none" ? "border-line-strong bg-transparent" : TINT[b.color].box)}>
      <NodeResizer isVisible={view.edit && selected} minWidth={120} minHeight={80} lineClassName="!border-brand" handleClassName="!size-2.5 !rounded-full !border-2 !border-surface !bg-brand" />
      <Handles edit={view.edit} />
      <p className="flex items-center gap-1.5 px-5 pt-3.5 text-sm font-bold text-ink-2">
        <Users className="size-4" strokeWidth={1.75} aria-hidden />
        {b.text || t("tuzilma.block.frame")}
      </p>
    </div>
  );
});

export const NODE_TYPES = { department: DepartmentNode, person: PersonNode, note: NoteNode, vacancy: VacancyNode, frame: FrameNode };
