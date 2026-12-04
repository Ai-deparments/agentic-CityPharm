import { DayPicker, type DayPickerProps } from "react-day-picker";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { cn } from "@/lib/cn";
import { dateFnsLocale, formatMonthYear, formatWeekdayShort } from "@/lib/format";

export type CalendarProps = DayPickerProps;

/**
 * Month grid styled like the reference "Sanani belgilash" popover: Monday first, Uzbek month / weekday names,
 * selected day = green rounded square, range = pale green band. Accepts every react-day-picker v9 prop (`mode="single" | "range" | "multiple"`).
 */
export function Calendar({ className, classNames, showOutsideDays = true, weekStartsOn = 1, locale = dateFnsLocale, formatters, components, ...props }: CalendarProps) {
  return (
    <DayPicker
      showOutsideDays={showOutsideDays}
      weekStartsOn={weekStartsOn}
      locale={locale}
      className={cn("relative select-none", className)}
      formatters={{ formatWeekdayName: (date) => formatWeekdayShort(date), formatCaption: (date) => formatMonthYear(date), ...formatters }}
      classNames={{
        months: "relative flex flex-col",
        month: "w-full",
        month_caption: "flex h-9 items-center justify-center",
        caption_label: "text-base font-medium text-ink",
        nav: "absolute inset-x-1 top-0 z-10 flex h-9 items-center justify-between",
        button_previous:
          "grid size-8 place-items-center rounded-sm text-ink transition-colors duration-150 hover:bg-subtle disabled:pointer-events-none disabled:text-ink-3/50",
        button_next:
          "grid size-8 place-items-center rounded-sm text-ink transition-colors duration-150 hover:bg-subtle disabled:pointer-events-none disabled:text-ink-3/50",
        month_grid: "mt-3 w-full table-fixed border-collapse",
        weekday: "h-10 text-center text-sm font-medium text-ink-3",
        day: cn(
          "relative h-11 p-0 text-center text-ink",
          "[&[data-today]:not([data-selected])>button]:font-bold [&[data-today]:not([data-selected])>button]:text-brand",
        ),
        day_button:
          "relative z-[1] mx-auto grid size-9 place-items-center rounded-sm text-sm font-medium text-inherit outline-none transition-colors duration-150 ease-out hover:bg-subtle focus-visible:shadow-focus",
        outside: "[&:not([data-selected])>button]:text-line-strong",
        disabled: "[&>button]:pointer-events-none [&>button]:text-line-strong",
        hidden: "invisible",
        selected: "[&>button]:bg-brand [&>button]:font-semibold [&>button]:text-white [&>button]:hover:bg-brand-hover",
        range_start: "before:absolute before:inset-y-1 before:left-1/2 before:right-0 before:bg-brand-soft last:before:hidden",
        range_end: "before:absolute before:inset-y-1 before:left-0 before:right-1/2 before:bg-brand-soft first:before:hidden",
        range_middle: cn(
          "before:absolute before:inset-x-0 before:inset-y-1 before:bg-brand-soft first:before:rounded-l-sm last:before:rounded-r-sm",
          "[&>button]:bg-transparent! [&>button]:font-medium! [&>button]:text-brand! [&>button]:hover:bg-brand/10!",
        ),
        ...classNames,
      }}
      components={{
        Chevron: ({ orientation, className: chevronClass }) =>
          orientation === "left" ? (
            <ChevronLeft className={cn("size-4", chevronClass)} strokeWidth={2} />
          ) : (
            <ChevronRight className={cn("size-4", chevronClass)} strokeWidth={2} />
          ),
        ...components,
      }}
      {...props}
    />
  );
}
