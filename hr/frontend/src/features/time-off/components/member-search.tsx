// "Assign To" field: type a colleague's name, pick from the suggestions (frame 34 "Search member name").
import { useMemo, useState } from "react";
import { Search, X } from "lucide-react";
import { currentEmployeeId, employeeById } from "@/lib/directory";
import { namesOf, useDirectory } from "@/lib/directory";
import { Avatar, Input, Popover, PopoverAnchor, PopoverContent, useFieldControl } from "@/components/ui";
import { useT } from "@/i18n";

interface MemberSearchProps {
  value: string | null;
  onChange: (employeeId: string | null) => void;
  onBlur?: () => void;
  placeholder?: string;
}

export function MemberSearch({ value, onChange, onBlur, placeholder }: MemberSearchProps) {
  const directory = useDirectory();
  const EMPLOYEES = directory.employees;
  const t = useT();
  const field = useFieldControl();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const selected = value ? employeeById(value) : undefined;

  const matches = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return EMPLOYEES.filter((e) => e.id !== currentEmployeeId())
      .filter((e) => !needle || e.name.toLowerCase().includes(needle) || e.email.toLowerCase().includes(needle))
      .slice(0, 6);
  }, [query]);

  const clear = () => {
    onChange(null);
    setQuery("");
  };

  return (
    <Popover open={open && !selected} onOpenChange={setOpen}>
      <PopoverAnchor asChild>
        <div className="relative">
          {selected ? (
            <div className="flex h-[52px] items-center gap-3 rounded-control border border-line bg-surface pl-3 pr-2 text-sm font-medium text-ink">
              <Avatar name={selected.name} tint={selected.avatarTint} size="sm" />
              <span className="min-w-0 flex-1 truncate">
                {selected.name} <span className="text-ink-3">· {selected.jobTitle}</span>
              </span>
              <button
                type="button"
                aria-label={t("time-off.form.removeAssignee")}
                onClick={clear}
                className="grid size-8 place-items-center rounded-sm text-icon transition-colors duration-150 hover:bg-subtle hover:text-ink"
              >
                <X className="size-4" />
              </button>
            </div>
          ) : (
            <Input
              id={field?.id}
              placeholder={placeholder ?? t("time-off.form.searchMember")}
              value={query}
              autoComplete="off"
              onChange={(event) => {
                setQuery(event.target.value);
                setOpen(true);
              }}
              onFocus={() => setOpen(true)}
              onBlur={onBlur}
              trailing={<Search />}
            />
          )}
        </div>
      </PopoverAnchor>
      <PopoverContent
        padding="sm"
        align="start"
        className="w-[var(--radix-popover-trigger-width)] min-w-[320px]"
        onOpenAutoFocus={(event) => event.preventDefault()}
        onInteractOutside={() => setOpen(false)}
      >
        {matches.length === 0 ? (
          <p className="px-3 py-2 text-sm text-ink-3">{t("time-off.form.noMember", { query })}</p>
        ) : (
          <ul className="flex flex-col" role="listbox" aria-label={t("time-off.form.members")}>
            {matches.map((employee) => (
              <li key={employee.id}>
                <button
                  type="button"
                  role="option"
                  aria-selected={false}
                  onClick={() => {
                    onChange(employee.id);
                    setOpen(false);
                  }}
                  className="flex w-full items-center gap-3 rounded-sm px-3 py-2 text-left transition-colors duration-150 hover:bg-subtle"
                >
                  <Avatar name={employee.name} tint={employee.avatarTint} size="sm" />
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-semibold text-ink">{employee.name}</span>
                    <span className="block truncate text-xs text-ink-3">{employee.jobTitle}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </PopoverContent>
    </Popover>
  );
}
