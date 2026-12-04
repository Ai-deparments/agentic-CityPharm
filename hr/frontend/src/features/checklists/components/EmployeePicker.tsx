// Person-search input (frames 86 / 91: "Dildora Fayziyeva" with a magnifier). Local primitive — candidate for promotion to the kit.
import { useEffect, useMemo, useRef, useState } from "react";
import { Search } from "lucide-react";
import { employeeById } from "@/data/people";
import { namesOf, useDirectory } from "@/lib/directory";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { Avatar } from "@/components/ui/avatar";
import { FieldReset, useFieldControl } from "@/components/ui/field";
import { controlShell } from "@/components/ui/input";
import { Popover, PopoverAnchor, PopoverContent } from "@/components/ui/popover";

export interface EmployeePickerProps {
  value: string | null;
  onChange: (employeeId: string | null) => void;
  placeholder?: string;
  invalid?: boolean;
  disabled?: boolean;
  id?: string;
  onBlur?: () => void;
  className?: string;
}

export function EmployeePicker({ value, onChange, placeholder, invalid, disabled, id, onBlur, className }: EmployeePickerProps) {
  const directory = useDirectory();
  const EMPLOYEES = directory.employees;
  const t = useT();
  const field = useFieldControl();
  const inputId = id ?? field.id;
  const isInvalid = invalid ?? Boolean(field.invalid);
  const selected = employeeById(value);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState(selected?.name ?? "");
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  // Keep the text in sync when the value changes from outside (edit drawer re-opened).
  useEffect(() => {
    setQuery(selected?.name ?? "");
  }, [selected?.name]);

  const matches = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const list = needle && needle !== selected?.name.toLowerCase() ? EMPLOYEES.filter((e) => e.name.toLowerCase().includes(needle) || e.jobTitle.toLowerCase().includes(needle)) : EMPLOYEES;
    return list.slice(0, 8);
  }, [query, selected?.name]);

  const pick = (employeeId: string) => {
    onChange(employeeId);
    setQuery(employeeById(employeeId)?.name ?? "");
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
            aria-autocomplete="list"
            aria-invalid={isInvalid || undefined}
            aria-describedby={field.describedBy}
            autoComplete="off"
            disabled={disabled}
            value={query}
            placeholder={placeholder ?? t("checklists.taskForm.searchEmployee")}
            className="min-w-0 flex-1 bg-transparent text-sm font-medium text-ink outline-none placeholder:text-ink-3"
            onFocus={() => setOpen(true)}
            onChange={(event) => {
              setQuery(event.target.value);
              setActive(0);
              setOpen(true);
              if (value && event.target.value !== selected?.name) onChange(null);
            }}
            onBlur={() => {
              // Restore the chosen name if the text was edited but nothing new was picked.
              if (!value) setQuery("");
              else setQuery(selected?.name ?? "");
              onBlur?.();
            }}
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
              } else if (event.key === "Escape") {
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
          <ul role="listbox" aria-label={t("common.label.employees")} className="flex max-h-[296px] flex-col gap-0.5 overflow-y-auto">
            {matches.length === 0 ? <li className="px-3 py-2.5 text-sm font-medium text-ink-3">{t("checklists.taskForm.noEmployee")}</li> : null}
            {matches.map((employee, index) => (
              <li key={employee.id} role="option" aria-selected={employee.id === value}>
                <button
                  type="button"
                  onMouseDown={(event) => event.preventDefault()}
                  onMouseEnter={() => setActive(index)}
                  onClick={() => pick(employee.id)}
                  className={cn(
                    "flex w-full items-center gap-3 rounded-sm px-3 py-2 text-left transition-colors duration-150",
                    index === active && "bg-subtle",
                    employee.id === value && "text-brand",
                  )}
                >
                  <Avatar name={employee.name} tint={employee.avatarTint} size="sm" />
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-semibold text-ink">{employee.name}</span>
                    <span className="block truncate text-xs font-medium text-ink-3">{employee.jobTitle}</span>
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
