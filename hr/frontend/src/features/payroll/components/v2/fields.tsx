// Form controls of the payroll v2 dialogs: the employee picker (numeric HR ids), the month select and the so'm input.
import { forwardRef, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { Search } from "lucide-react";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { Avatar } from "@/components/ui/avatar";
import { FieldReset, useFieldControl } from "@/components/ui/field";
import { Input, controlShell, type InputProps } from "@/components/ui/input";
import { Popover, PopoverAnchor, PopoverContent } from "@/components/ui/popover";
import { Select } from "@/components/ui/select";
import { usePayrollEmployees } from "../../api/queries-v2";
import { monthLabel, monthRange } from "../../lib/v2";

// ---------------------------------------------------------------- employee picker
export interface EmployeeSelectProps {
  value: number | null;
  onChange: (employeeId: number | null) => void;
  invalid?: boolean;
  disabled?: boolean;
  id?: string;
  className?: string;
}

/** Search-as-you-type picker over everyone on the payroll list; the value is the numeric HR employee id. */
export function EmployeeSelect({ value, onChange, invalid, disabled, id, className }: EmployeeSelectProps) {
  const t = useT();
  const field = useFieldControl();
  const employees = usePayrollEmployees();
  const list = useMemo(() => employees.data ?? [], [employees.data]);
  const selected = list.find((employee) => employee.id === value) ?? null;
  const inputId = id ?? field.id;
  const isInvalid = invalid ?? Boolean(field.invalid);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState(selected?.name ?? "");
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listId = `${inputId ?? "employee"}-list`;

  useEffect(() => {
    setQuery(selected?.name ?? "");
  }, [selected?.name]);

  const matches = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const filtered =
      needle && needle !== selected?.name.toLowerCase()
        ? list.filter((e) => e.name.toLowerCase().includes(needle) || e.employeeNo.toLowerCase().includes(needle) || e.department.toLowerCase().includes(needle))
        : list;
    return filtered.slice(0, 30);
  }, [list, query, selected?.name]);

  const pick = (employeeId: number) => {
    onChange(employeeId);
    setQuery(list.find((e) => e.id === employeeId)?.name ?? "");
    setOpen(false);
  };

  return (
    <Popover open={open && !disabled} onOpenChange={setOpen}>
      <PopoverAnchor asChild>
        <div className={cn(controlShell({ invalid: isInvalid, disabled }), className)}>
          <input
            ref={inputRef}
            id={inputId}
            role="combobox"
            aria-expanded={open}
            aria-controls={listId}
            aria-autocomplete="list"
            aria-invalid={isInvalid || undefined}
            aria-describedby={field.describedBy}
            autoComplete="off"
            disabled={disabled}
            value={query}
            placeholder={employees.isPending ? t("payrollV2.employee.loading") : t("payrollV2.employee.search")}
            className="min-w-0 flex-1 bg-transparent text-sm font-medium text-ink outline-none placeholder:text-ink-3"
            onFocus={() => setOpen(true)}
            onChange={(event) => {
              setQuery(event.target.value);
              setActive(0);
              setOpen(true);
              if (value !== null && event.target.value !== selected?.name) onChange(null);
            }}
            onBlur={() => setQuery(selected?.name ?? "")}
            onKeyDown={(event) => {
              if (event.key === "ArrowDown") {
                event.preventDefault();
                setOpen(true);
                setActive((index) => Math.min(index + 1, matches.length - 1));
              } else if (event.key === "ArrowUp") {
                event.preventDefault();
                setActive((index) => Math.max(index - 1, 0));
              } else if (event.key === "Enter" && open && matches[active]) {
                event.preventDefault();
                pick(matches[active].id);
              } else if (event.key === "Escape" && open) {
                event.stopPropagation();
                setOpen(false);
              }
            }}
          />
          <Search aria-hidden className="size-5 shrink-0 text-ink" strokeWidth={1.75} />
        </div>
      </PopoverAnchor>
      <PopoverContent
        padding="sm"
        align="start"
        className="w-[var(--radix-popover-trigger-width)] min-w-[280px]"
        onOpenAutoFocus={(event) => event.preventDefault()}
        onInteractOutside={(event) => {
          if (event.target instanceof Node && inputRef.current?.contains(event.target)) event.preventDefault();
        }}
      >
        <FieldReset>
          <ul id={listId} role="listbox" aria-label={t("payrollV2.employee.listAria")} className="flex max-h-[296px] flex-col gap-0.5 overflow-y-auto">
            {employees.isError ? <li className="px-3 py-2.5 text-sm font-medium text-danger">{t("payrollV2.employee.loadError")}</li> : null}
            {!employees.isError && matches.length === 0 ? (
              <li className="px-3 py-2.5 text-sm font-medium text-ink-3">{employees.isPending ? t("payrollV2.employee.loading") : t("payrollV2.employee.none")}</li>
            ) : null}
            {matches.map((employee, index) => (
              <li key={employee.id} role="option" aria-selected={employee.id === value}>
                <button
                  type="button"
                  onMouseDown={(event) => event.preventDefault()}
                  onMouseEnter={() => setActive(index)}
                  onClick={() => pick(employee.id)}
                  className={cn("flex w-full items-center gap-3 rounded-sm px-3 py-2 text-left transition-colors duration-150", index === active && "bg-subtle")}
                >
                  <Avatar name={employee.name} size="sm" />
                  <span className="min-w-0">
                    <span className={cn("block truncate text-sm font-semibold", employee.id === value ? "text-brand" : "text-ink")}>{employee.name}</span>
                    <span className="block truncate text-xs font-medium text-ink-3">{[employee.employeeNo, employee.department].filter(Boolean).join(" · ")}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </FieldReset>
      </PopoverContent>
    </Popover>
  );
}

// ---------------------------------------------------------------- month select
export interface MonthSelectProps {
  value: string;
  onValueChange: (month: string) => void;
  /** Months before / after the current one offered. */
  back?: number;
  ahead?: number;
  /** Adds an "all months" option with the value "". */
  allLabel?: string;
  size?: "sm" | "md";
  disabled?: boolean;
  className?: string;
  "aria-label"?: string;
}

/** "YYYY-MM" chosen from a list of named months (newest first); a value outside the range is still offered. */
export function MonthSelect({ value, onValueChange, back = 24, ahead = 3, allLabel, size = "md", disabled, className, ...aria }: MonthSelectProps) {
  useT();
  const options = useMemo(() => {
    const months = monthRange(back, ahead);
    if (value && !months.includes(value)) months.push(value);
    months.sort((a, b) => b.localeCompare(a));
    const list = months.map((month) => ({ value: month, label: monthLabel(month) }));
    return allLabel ? [{ value: "", label: allLabel }, ...list] : list;
  }, [back, ahead, value, allLabel]);
  return <Select options={options} value={value} onValueChange={onValueChange} size={size} disabled={disabled} className={className} {...aria} />;
}

// ---------------------------------------------------------------- labelled group
/** Label + control for controls that are groups themselves (segmented choices, checkbox lists): no `for`, a named group. */
export function GroupField({ label, hint, children, className }: { label: ReactNode; hint?: ReactNode; children: ReactNode; className?: string }) {
  const id = useId();
  return (
    <div role="group" aria-labelledby={`${id}-label`} className={cn("flex min-w-0 flex-col gap-2.5", className)}>
      <span id={`${id}-label`} className="block text-sm font-medium leading-5 text-ink">
        {label}
      </span>
      {children}
      {hint ? <p className="text-xs font-medium leading-4 text-ink-3">{hint}</p> : null}
    </div>
  );
}

// ---------------------------------------------------------------- so'm input
export interface SomInputProps extends Omit<InputProps, "type" | "inputMode" | "trailing"> {}

/** Text input for whole so'm with the unit on the right; the form parses it with `parseSom`. */
export const SomInput = forwardRef<HTMLInputElement, SomInputProps>(function SomInput(props, ref) {
  const t = useT();
  return (
    <Input
      ref={ref}
      inputMode="numeric"
      autoComplete="off"
      placeholder="0"
      trailing={<span className="text-sm font-medium text-ink-3">{t("payrollV2.money.unit")}</span>}
      {...props}
    />
  );
});

/** Text input for a percent ("3", "4.5") with "%" on the right. */
export const PercentInput = forwardRef<HTMLInputElement, SomInputProps>(function PercentInput(props, ref) {
  return <Input ref={ref} inputMode="decimal" autoComplete="off" placeholder="0" trailing={<span className="text-sm font-medium text-ink-3">%</span>} {...props} />;
});
