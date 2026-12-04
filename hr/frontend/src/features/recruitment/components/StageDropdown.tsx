import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { useT } from "@/i18n";
import type { Stage } from "../data/types";

export interface StageDropdownProps {
  stages: readonly Stage[];
  value: string;
  onChange: (stageId: string) => void;
  /** inline = text + small chevron inside a table cell (frame 60) · button = "Move To ⌄" outline button (frame 63). */
  variant?: "inline" | "button";
  disabled?: boolean;
  candidateName: string;
}

/** Stage picker: the inline "Stages" cell dropdown and the candidate drawer's "Move To" menu share this list. */
export function StageDropdown({ stages, value, onChange, variant = "inline", disabled = false, candidateName }: StageDropdownProps) {
  const t = useT();
  const current = stages.find((s) => s.id === value);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild disabled={disabled}>
        {variant === "button" ? (
          <Button variant="secondary" size="md" trailingIcon={<ChevronDown />} aria-label={t("recruitment.stage.moveToAria", { name: candidateName })} className="min-w-[150px]">
            {t("recruitment.stage.moveTo")}
          </Button>
        ) : (
          <button
            type="button"
            aria-label={t("recruitment.stage.changeAria", { name: candidateName })}
            onClick={(event) => event.stopPropagation()}
            className={cn(
              "group/stage inline-flex h-8 min-w-[136px] items-center justify-between gap-3 rounded-sm px-1.5 text-xs font-medium text-ink outline-none transition-colors duration-150",
              "hover:bg-subtle focus-visible:shadow-focus data-[state=open]:bg-subtle disabled:cursor-not-allowed disabled:opacity-50",
            )}
          >
            <span className="truncate">{current?.name ?? "-"}</span>
            <ChevronDown className="size-3.5 shrink-0 text-ink-3 transition-transform duration-200 group-data-[state=open]/stage:rotate-180" aria-hidden />
          </button>
        )}
      </DropdownMenuTrigger>
      <DropdownMenuContent align={variant === "button" ? "end" : "start"} className="min-w-[200px]" onClick={(event) => event.stopPropagation()}>
        <DropdownMenuLabel>{variant === "button" ? t("recruitment.stage.moveToLabel") : t("recruitment.stage.label")}</DropdownMenuLabel>
        <DropdownMenuRadioGroup value={value} onValueChange={(next) => next !== value && onChange(next)}>
          {stages.map((stage) => (
            <DropdownMenuRadioItem key={stage.id} value={stage.id}>
              {stage.name}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
