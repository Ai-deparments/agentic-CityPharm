// Vazifalar: what one or many tasks can be told to do — the bulk request with its «done N, skipped M (why)» toast and
// «Bekor qilish» (~6 s, undone on the server), the due-date chooser (ertaga / +3 kun / +1 hafta / a day) and the round
// action buttons that a row shows on hover, on a sideways trackpad swipe, and behind a card swiped left on a phone.
import { useState, type ReactNode } from "react";
import { addDays, format, parseISO } from "date-fns";
import { toast } from "sonner";
import { Archive, CalendarClock, Check, RotateCcw } from "lucide-react";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { companyToday } from "@/lib/company-date";
import { Button } from "@/components/ui/button";
import { Calendar } from "@/components/ui/calendar";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Tooltip } from "@/components/ui/tooltip";
import { useBulkTasks, useUndoBatch } from "../api/hooks";
import type { BulkInput } from "../api/checklists-api";
import type { BulkResult, TaskRow } from "../data/types";

export function useUndoToast() {
  const t = useT();
  const undo = useUndoBatch();
  return (batch: string) =>
    undo.mutate(batch, {
      onSuccess: (out) =>
        out.done > 0 ? toast.success(t("checklists.tasks.toast.undone", { n: out.done })) : toast.error(t("checklists.tasks.toast.undoError")),
      onError: () => toast.error(t("checklists.tasks.toast.undoError")),
    });
}

/** Runs one bulk action and tells the result: how many, what was skipped and why, and «Bekor qilish» for ~6 s. */
export function useTaskActions() {
  const t = useT();
  const bulk = useBulkTasks();
  const undo = useUndoToast();

  const report = (out: BulkResult) => {
    const reasons = new Map<string, number>();
    for (const s of out.skipped) reasons.set(s.why, (reasons.get(s.why) ?? 0) + 1);
    const why = [...reasons].map(([reason, n]) => `${t(`checklists.tasks.skip.${reason as BulkResult["skipped"][number]["why"]}`)} (${n})`).join(", ");
    const title = out.done > 0 ? t(`checklists.tasks.result.${out.action}`, { n: out.done }) : t("checklists.tasks.result.none");
    const options = {
      description: out.skipped.length ? t("checklists.tasks.result.skipped", { n: out.skipped.length, why }) : undefined,
      duration: 6000,
      action: out.batch ? { label: t("checklists.tasks.toast.undo"), onClick: () => undo(out.batch) } : undefined,
    };
    if (out.done > 0) toast.success(title, options);
    else toast(title, options);
  };

  const run = (input: BulkInput, after?: () => void) =>
    bulk.mutate(input, {
      onSuccess: (out) => {
        after?.();
        report(out);
      },
      onError: () => toast.error(t("checklists.tasks.toast.bulkError")),
    });

  return { run, pending: bulk.isPending };
}

const iso = (date: Date) => format(date, "yyyy-MM-dd");

/** Ertaga / +3 kun / +1 hafta from the company's today, or a day on the calendar. */
export function DueChooser({ onPick }: { onPick: (date: string) => void }) {
  const t = useT();
  const today = parseISO(companyToday());
  const [picked, setPicked] = useState<Date | undefined>();
  const quick = [
    { label: t("checklists.tasks.due.tomorrow"), days: 1 },
    { label: t("checklists.tasks.due.plus3"), days: 3 },
    { label: t("checklists.tasks.due.plusWeek"), days: 7 },
  ];
  return (
    <div className="flex w-[296px] max-w-[calc(100vw-56px)] flex-col gap-3">
      <div className="grid grid-cols-3 gap-2">
        {quick.map((q) => (
          <Button key={q.days} size="sm" variant="outline" className="px-2" onClick={() => onPick(iso(addDays(today, q.days)))}>
            {q.label}
          </Button>
        ))}
      </div>
      <p className="text-xs font-medium text-ink-2">{t("checklists.tasks.due.pick")}</p>
      <Calendar mode="single" selected={picked} onSelect={setPicked} />
      <Button size="sm" disabled={!picked} onClick={() => picked && onPick(iso(picked))}>
        {t("checklists.tasks.due.apply")}
      </Button>
    </div>
  );
}

// Flat fills, no gradients: green «done», the company's blue «due», grey «archive» (as Telegram's Pin / Delete / Archive).
const TONE = {
  done: "bg-[var(--hr-ok)] text-[var(--hr-surface)]",
  due: "bg-brand-nav text-white",
  archive: "bg-[var(--hr-muted)] text-[var(--hr-surface)]",
} as const;

function RoundAction({ tone, label, icon, onClick, labelled, asTrigger = false }: { tone: keyof typeof TONE; label: string; icon: ReactNode; onClick?: () => void; labelled: boolean; asTrigger?: boolean }) {
  const circle = (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      onPointerDown={(event) => event.stopPropagation()}
      className={cn(
        "grid shrink-0 place-items-center rounded-full outline-none transition-transform duration-150 ease-out active:scale-90 focus-visible:shadow-focus [&_svg]:size-[18px]",
        labelled ? "size-11" : "size-8 [&_svg]:size-4",
        TONE[tone],
      )}
    >
      {icon}
    </button>
  );
  if (!labelled) return asTrigger ? circle : <Tooltip content={label}>{circle}</Tooltip>;
  return (
    <span className="flex w-[72px] flex-col items-center gap-1.5">
      {circle}
      <span className="max-w-full truncate text-[11px] font-semibold leading-none text-ink-2">{label}</span>
    </span>
  );
}

export interface RowActionsProps {
  row: TaskRow;
  canEdit: boolean;
  /** swipe = big circles with words under them (a phone card) · hover = small circles with tooltips (a table row) */
  variant: "swipe" | "hover";
  onAct: (input: Omit<BulkInput, "ids">) => void;
}

/** Bajarildi (Qayta ochish on a closed one) · Muddat · Arxiv — the three round buttons of a row. */
export function RowActions({ row, canEdit, variant, onAct }: RowActionsProps) {
  const t = useT();
  const [dueOpen, setDueOpen] = useState(false);
  const labelled = variant === "swipe";
  const open = row.status === "open";
  const dueButton = (
    <RoundAction tone="due" label={t("checklists.tasks.action.dueShort")} icon={<CalendarClock strokeWidth={2} />} labelled={labelled} asTrigger />
  );
  return (
    <div className={cn("flex items-center", labelled ? "gap-0" : "gap-2")} onClick={(event) => event.stopPropagation()}>
      {open ? (
        <RoundAction tone="done" label={t("checklists.tasks.action.done")} icon={<Check strokeWidth={2.5} />} labelled={labelled} onClick={() => onAct({ action: "done" })} />
      ) : row.status === "done" || canEdit ? (
        <RoundAction tone="done" label={t("checklists.tasks.action.reopen")} icon={<RotateCcw strokeWidth={2} />} labelled={labelled} onClick={() => onAct({ action: "reopen" })} />
      ) : null}
      {canEdit && open ? (
        <Popover open={dueOpen} onOpenChange={setDueOpen}>
          {labelled ? (
            <PopoverTrigger asChild>
              <span>{dueButton}</span>
            </PopoverTrigger>
          ) : (
            <Tooltip content={t("checklists.tasks.action.dueShort")}>
              <PopoverTrigger asChild>
                <span className="inline-flex">{dueButton}</span>
              </PopoverTrigger>
            </Tooltip>
          )}
          <PopoverContent align="end" onClick={(event) => event.stopPropagation()}>
            <DueChooser
              onPick={(date) => {
                setDueOpen(false);
                onAct({ action: "due", dueDate: date });
              }}
            />
          </PopoverContent>
        </Popover>
      ) : null}
      {canEdit && row.status !== "archived" ? (
        <RoundAction tone="archive" label={t("checklists.tasks.action.archiveShort")} icon={<Archive strokeWidth={2} />} labelled={labelled} onClick={() => onAct({ action: "archive" })} />
      ) : null}
    </div>
  );
}
