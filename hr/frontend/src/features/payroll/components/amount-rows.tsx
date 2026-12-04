// The stacked compensation rows of the Detail Payroll page (frames 54–55):
// gray summary band, bordered static row, and bordered accordion sections with a value on the right.
import type { ReactNode } from "react";
import { AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { cn } from "@/lib/cn";

interface RowProps {
  label: ReactNode;
  value: ReactNode;
  className?: string;
}

/** "Total Compensation" — light-gray filled band, no chevron. */
export function SummaryRow({ label, value, className }: RowProps) {
  return (
    <div className={cn("flex min-h-[66px] items-center justify-between gap-6 rounded-card bg-app px-6 py-4", className)}>
      <span className="text-base font-semibold text-ink">{label}</span>
      <span className="text-base font-bold text-ink">{value}</span>
    </div>
  );
}

/** "Salary" — white bordered row, no chevron. */
export function StaticRow({ label, value, className }: RowProps) {
  return (
    <div className={cn("flex min-h-[66px] items-center justify-between gap-6 rounded-card border border-line bg-surface px-6 py-4", className)}>
      <span className="text-base font-semibold text-ink">{label}</span>
      <span className="text-base font-bold text-ink">{value}</span>
    </div>
  );
}

interface SectionRowProps {
  id: string;
  label: ReactNode;
  value?: ReactNode;
  className?: string;
  children: ReactNode;
}

/** Expandable row: label left, value + chevron right (shared Accordion item). */
export function SectionRow({ id, label, value, children, className }: SectionRowProps) {
  return (
    <AccordionItem value={id} className={className}>
      <AccordionTrigger className="min-h-[66px] py-3">
        <span className="flex items-center justify-between gap-6">
          <span className="text-base font-semibold text-ink">{label}</span>
          {value !== undefined ? <span className="text-base font-bold text-ink">{value}</span> : null}
        </span>
      </AccordionTrigger>
      <AccordionContent className="pt-0">{children}</AccordionContent>
    </AccordionItem>
  );
}
