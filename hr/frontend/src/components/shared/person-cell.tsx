import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export interface PersonCellProps {
  name: string;
  /** Second line: email, job title, "Join Date · 23 Feb 2023"… */
  secondary?: ReactNode;
  /** Pass the kit `<Avatar>` here, e.g. `<Avatar name={e.name} tint={e.avatarTint} size="xs" />`. */
  avatar?: ReactNode;
  className?: string;
}

/** Avatar + name + light-gray second line — the reference "Employee Name" cell. */
export function PersonCell({ name, secondary, avatar, className }: PersonCellProps) {
  return (
    <div className={cn("flex min-w-0 items-center gap-3", className)}>
      {avatar}
      <div className="min-w-0 text-left">
        <p className="truncate text-[13px] font-semibold leading-[18px] text-ink">{name}</p>
        {secondary ? <p className="truncate text-[11px] font-medium leading-4 text-ink-3">{secondary}</p> : null}
      </div>
    </div>
  );
}
