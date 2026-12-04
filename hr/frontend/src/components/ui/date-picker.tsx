import { forwardRef, useEffect, useState, type ReactNode } from "react";
import { format, isValid, parseISO } from "date-fns";
import { CalendarDays } from "lucide-react";
import type { DateRange as DayPickerRange } from "react-day-picker";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { formatDate, formatDateRange } from "@/lib/format";
import { Button } from "./button";
import { Calendar } from "./calendar";
import { useFieldControl } from "./field";
import { controlShell, type ControlSize } from "./input";
import { Popover, PopoverContent, PopoverTrigger } from "./popover";

const toDate = (iso: string | null | undefined) => {
  if (!iso) return undefined;
  const parsed = parseISO(iso);
  return isValid(parsed) ? parsed : undefined;
};
const toIso = (date: Date) => format(date, "yyyy-MM-dd");

interface SharedProps {
  placeholder?: string;
  /** Heading of the popover. Default "Sanani belgilash". */
  title?: string;
  /** Earliest / latest selectable day, ISO `yyyy-MM-dd`. */
  min?: string;
  max?: string;
  size?: ControlSize;
  variant?: "outline" | "filled";
  invalid?: boolean;
  disabled?: boolean;
  id?: string;
  className?: string;
  align?: "start" | "center" | "end";
  "aria-label"?: string;
  "aria-describedby"?: string;
  onBlur?: () => void;
}

interface TriggerProps extends SharedProps {
  text: string | null;
  open: boolean;
}

const DateTrigger = forwardRef<HTMLButtonElement, TriggerProps>(function DateTrigger(
  { text, open, placeholder, size = "md", variant, invalid: invalidProp, disabled = false, className, id, title: _title, min: _min, max: _max, align: _align, ...props },
  ref,
) {
  const field = useFieldControl();
  const invalid = invalidProp ?? Boolean(field.invalid);
  return (
    <button
      ref={ref}
      id={id ?? field.id}
      type="button"
      disabled={disabled}
      aria-invalid={invalid || undefined}
      aria-describedby={field.describedBy}
      className={cn(
        controlShell({ size, invalid, disabled, variant }),
        "justify-between text-left outline-none focus-visible:border-focus focus-visible:shadow-focus",
        open && !invalid && "border-focus",
        className,
      )}
      {...props}
    >
      <span className={cn("truncate", !text && "text-ink-3")}>{text ?? placeholder}</span>
      <CalendarDays className={cn("size-5 shrink-0", disabled ? "text-ink-3" : "text-ink")} strokeWidth={1.75} aria-hidden />
    </button>
  );
});

function PickerPanel({ title, children, onCancel, onSave, canSave }: { title: string; children: ReactNode; onCancel: () => void; onSave: () => void; canSave: boolean }) {
  const t = useT();
  return (
    <div className="w-[312px]">
      <p className="text-xl font-bold text-ink">{title}</p>
      <div className="mb-5 mt-4 h-px bg-line" />
      {children}
      <div className="mt-4 flex gap-5">
        <Button variant="secondary" size="md" className="min-w-0 flex-1" onClick={onCancel}>
          {t("common.action.cancel")}
        </Button>
        <Button size="md" className="min-w-0 flex-1" onClick={onSave} disabled={!canSave}>
          {t("common.action.save")}
        </Button>
      </div>
    </div>
  );
}

const disabledMatchers = (min?: string, max?: string) => {
  const before = toDate(min);
  const after = toDate(max);
  return [...(before ? [{ before }] : []), ...(after ? [{ after }] : [])];
};

export interface DatePickerProps extends SharedProps {
  /** ISO date `yyyy-MM-dd`, or null / undefined when empty. */
  value?: string | null;
  onChange?: (value: string | null) => void;
}

/** Date field + "Sanani belgilash" popover. The choice is applied on Save; Cancel discards it. */
export const DatePicker = forwardRef<HTMLButtonElement, DatePickerProps>(function DatePicker(
  { value, onChange, placeholder, title, min, max, align = "start", onBlur, ...trigger },
  ref,
) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<Date | undefined>(toDate(value));
  const [month, setMonth] = useState<Date>(toDate(value) ?? new Date());

  useEffect(() => {
    if (open) {
      const current = toDate(value);
      setDraft(current);
      setMonth(current ?? new Date());
    }
  }, [open, value]);

  const selected = toDate(value);
  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) onBlur?.();
      }}
    >
      <PopoverTrigger asChild>
        <DateTrigger ref={ref} open={open} text={selected ? formatDate(toIso(selected)) : null} placeholder={placeholder ?? t("common.date.selectDate")} {...trigger} />
      </PopoverTrigger>
      <PopoverContent padding="lg" align={align}>
        <PickerPanel
          title={title ?? t("common.date.setDate")}
          canSave={Boolean(draft)}
          onCancel={() => setOpen(false)}
          onSave={() => {
            onChange?.(draft ? toIso(draft) : null);
            setOpen(false);
          }}
        >
          <Calendar mode="single" selected={draft} onSelect={setDraft} month={month} onMonthChange={setMonth} disabled={disabledMatchers(min, max)} />
        </PickerPanel>
      </PopoverContent>
    </Popover>
  );
});

export interface DateRangeValue {
  /** ISO `yyyy-MM-dd` */
  from: string;
  /** ISO `yyyy-MM-dd` */
  to: string;
}

export interface DateRangePickerProps extends SharedProps {
  value?: DateRangeValue | null;
  onChange?: (value: DateRangeValue | null) => void;
}

/** Range field ("01.01.2023 – 10.03.2023") + "Sanani belgilash" popover with a pale green band between the two days. */
export const DateRangePicker = forwardRef<HTMLButtonElement, DateRangePickerProps>(function DateRangePicker(
  { value, onChange, placeholder, title, min, max, align = "start", onBlur, ...trigger },
  ref,
) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<DayPickerRange | undefined>(undefined);
  const [month, setMonth] = useState<Date>(toDate(value?.from) ?? new Date());

  useEffect(() => {
    if (open) {
      const from = toDate(value?.from);
      setDraft(from ? { from, to: toDate(value?.to) } : undefined);
      setMonth(from ?? new Date());
    }
  }, [open, value?.from, value?.to]);

  const from = toDate(value?.from);
  const to = toDate(value?.to);
  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) onBlur?.();
      }}
    >
      <PopoverTrigger asChild>
        <DateTrigger ref={ref} open={open} text={from && to ? formatDateRange(toIso(from), toIso(to)) : null} placeholder={placeholder ?? t("components.date.selectRange")} {...trigger} />
      </PopoverTrigger>
      <PopoverContent padding="lg" align={align}>
        <PickerPanel
          title={title ?? t("common.date.setDate")}
          canSave={Boolean(draft?.from && draft?.to)}
          onCancel={() => setOpen(false)}
          onSave={() => {
            onChange?.(draft?.from && draft?.to ? { from: toIso(draft.from), to: toIso(draft.to) } : null);
            setOpen(false);
          }}
        >
          <Calendar mode="range" selected={draft} onSelect={setDraft} month={month} onMonthChange={setMonth} disabled={disabledMatchers(min, max)} />
        </PickerPanel>
      </PopoverContent>
    </Popover>
  );
});
