import { forwardRef, type ComponentPropsWithoutRef, type ReactNode } from "react";
import { DropdownMenu as MenuPrimitive } from "radix-ui";
import { Check } from "lucide-react";
import { cn } from "@/lib/cn";

export const DropdownMenu = MenuPrimitive.Root;
export const DropdownMenuTrigger = MenuPrimitive.Trigger;
export const DropdownMenuGroup = MenuPrimitive.Group;
export const DropdownMenuRadioGroup = MenuPrimitive.RadioGroup;

export interface DropdownMenuContentProps extends ComponentPropsWithoutRef<typeof MenuPrimitive.Content> {}

export const DropdownMenuContent = forwardRef<HTMLDivElement, DropdownMenuContentProps>(function DropdownMenuContent(
  { className, align = "end", sideOffset = 8, collisionPadding = 16, ...props },
  ref,
) {
  return (
    <MenuPrimitive.Portal>
      <MenuPrimitive.Content
        ref={ref}
        align={align}
        sideOffset={sideOffset}
        collisionPadding={collisionPadding}
        className={cn(
          "hr-pop z-[70] flex min-w-[200px] flex-col gap-0.5 overflow-hidden rounded-card bg-surface p-2 text-ink shadow-popover outline-none",
          className,
        )}
        {...props}
      />
    </MenuPrimitive.Portal>
  );
});

const itemClass =
  "relative flex min-h-11 cursor-pointer select-none items-center gap-3 rounded-sm px-3.5 py-2 text-sm font-semibold outline-none " +
  "transition-colors duration-150 data-[highlighted]:bg-subtle data-[disabled]:cursor-not-allowed data-[disabled]:opacity-45";

export interface DropdownMenuItemProps extends ComponentPropsWithoutRef<typeof MenuPrimitive.Item> {
  icon?: ReactNode;
  /** danger = red label and icon (Delete). */
  tone?: "default" | "danger";
  /** Right-aligned hint, e.g. a shortcut. */
  trailing?: ReactNode;
}

export const DropdownMenuItem = forwardRef<HTMLDivElement, DropdownMenuItemProps>(function DropdownMenuItem(
  { className, icon, tone = "default", trailing, children, ...props },
  ref,
) {
  return (
    <MenuPrimitive.Item
      ref={ref}
      className={cn(itemClass, tone === "danger" ? "text-danger data-[highlighted]:bg-danger-soft" : "text-ink", className)}
      {...props}
    >
      {icon ? <span className={cn("inline-flex shrink-0 [&_svg]:size-[18px]", tone === "danger" ? "text-danger" : "text-ink-2")}>{icon}</span> : null}
      <span className="min-w-0 flex-1">{children}</span>
      {trailing ? <span className="shrink-0 text-xs font-medium text-ink-3">{trailing}</span> : null}
    </MenuPrimitive.Item>
  );
});

export interface DropdownMenuCheckboxItemProps extends ComponentPropsWithoutRef<typeof MenuPrimitive.CheckboxItem> {}

export const DropdownMenuCheckboxItem = forwardRef<HTMLDivElement, DropdownMenuCheckboxItemProps>(function DropdownMenuCheckboxItem(
  { className, children, ...props },
  ref,
) {
  return (
    <MenuPrimitive.CheckboxItem ref={ref} className={cn(itemClass, "pr-10 text-ink data-[state=checked]:bg-subtle", className)} {...props}>
      <span className="min-w-0 flex-1">{children}</span>
      <MenuPrimitive.ItemIndicator className="absolute right-3.5">
        <Check className="size-[18px] text-brand" strokeWidth={2.25} aria-hidden />
      </MenuPrimitive.ItemIndicator>
    </MenuPrimitive.CheckboxItem>
  );
});

export interface DropdownMenuRadioItemProps extends ComponentPropsWithoutRef<typeof MenuPrimitive.RadioItem> {}

/** Same "subtle row + green check" treatment as Select options (status menus in tables). */
export const DropdownMenuRadioItem = forwardRef<HTMLDivElement, DropdownMenuRadioItemProps>(function DropdownMenuRadioItem(
  { className, children, ...props },
  ref,
) {
  return (
    <MenuPrimitive.RadioItem ref={ref} className={cn(itemClass, "pr-10 text-ink data-[state=checked]:bg-subtle", className)} {...props}>
      <span className="min-w-0 flex-1">{children}</span>
      <MenuPrimitive.ItemIndicator className="absolute right-3.5">
        <Check className="size-[18px] text-brand" strokeWidth={2.25} aria-hidden />
      </MenuPrimitive.ItemIndicator>
    </MenuPrimitive.RadioItem>
  );
});

export function DropdownMenuLabel({ className, ...props }: ComponentPropsWithoutRef<typeof MenuPrimitive.Label>) {
  return <MenuPrimitive.Label className={cn("px-3.5 pb-1 pt-2 text-xs font-semibold uppercase tracking-wide text-ink-3", className)} {...props} />;
}

export function DropdownMenuSeparator({ className, ...props }: ComponentPropsWithoutRef<typeof MenuPrimitive.Separator>) {
  return <MenuPrimitive.Separator className={cn("mx-1 my-1 h-px bg-line", className)} {...props} />;
}
