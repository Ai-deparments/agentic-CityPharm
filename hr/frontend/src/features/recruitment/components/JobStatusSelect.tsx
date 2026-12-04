import { useState } from "react";
import { Check, ChevronDown } from "lucide-react";
import { cn } from "@/lib/cn";
import { controlShell } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { tEnum, useT } from "@/i18n";
import { JOB_STATUSES, type JobStatus } from "../data/types";

export interface JobStatusSelectProps {
  value: JobStatus;
  onChange: (status: JobStatus) => void;
  disabled?: boolean;
  jobTitle: string;
}

/** The job card's status select: "Change Status" popover with Active / Unactive / Closed (frame 59). */
export function JobStatusSelect({ value, onChange, disabled = false, jobTitle }: JobStatusSelectProps) {
  const t = useT();
  const [open, setOpen] = useState(false);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          disabled={disabled}
          aria-label={t("recruitment.jobs.changeStatusOf", { title: jobTitle })}
          className={cn(
            controlShell({ size: "md", disabled }),
            "h-12 w-[136px] cursor-pointer justify-between gap-3 px-[18px] text-sm font-semibold text-ink outline-none transition-[border-color,box-shadow] focus-visible:border-focus focus-visible:shadow-focus data-[state=open]:border-focus",
          )}
        >
          <span className="truncate">{tEnum("recruitment.jobStatus", value)}</span>
          <ChevronDown aria-hidden className={cn("size-[18px] shrink-0 transition-transform duration-200 ease-out", open && "rotate-180")} strokeWidth={2} />
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" sideOffset={10} padding="sm" className="w-[196px] p-4">
        <p className="px-1 pb-3 text-base font-bold text-ink">{t("recruitment.jobs.changeStatus")}</p>
        <ul role="listbox" aria-label={t("recruitment.jobs.changeStatus")} className="flex flex-col gap-1">
          {JOB_STATUSES.map((option) => {
            const selected = option === value;
            return (
              <li key={option}>
                <button
                  type="button"
                  role="option"
                  aria-selected={selected}
                  onClick={() => {
                    setOpen(false);
                    if (!selected) onChange(option);
                  }}
                  className={cn(
                    "flex h-[52px] w-full items-center justify-between rounded-control px-4 text-sm font-semibold text-ink outline-none transition-colors duration-150",
                    selected ? "bg-subtle" : "hover:bg-subtle/70 focus-visible:bg-subtle/70",
                  )}
                >
                  {tEnum("recruitment.jobStatus", option)}
                  {selected ? <Check className="size-[18px] text-brand" strokeWidth={2.25} aria-hidden /> : null}
                </button>
              </li>
            );
          })}
        </ul>
      </PopoverContent>
    </Popover>
  );
}
