import type { FormEventHandler, ReactNode } from "react";
import { Dialog as DialogPrimitive } from "radix-ui";
import { AnimatePresence, MotionConfig, motion } from "motion/react";
import { ChevronRight } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { EASE_IN, EASE_OUT, OverlayBackdrop } from "./dialog";

export type DrawerSize = "sm" | "md" | "lg";

const WIDTH: Record<DrawerSize, string> = {
  sm: "w-[min(400px,100vw)]",
  md: "w-[min(560px,100vw)]",
  lg: "w-[min(760px,100vw)]",
};

export interface DrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  /** Right side of the header row, e.g. "STEP 1 OF 2". */
  headerExtra?: ReactNode;
  /** Rendered under the title and above the scroll area (Stepper, Tabs). */
  subheader?: ReactNode;
  children?: ReactNode;
  /** Sticky footer, usually Cancel + primary. sm: equal-width pair. md / lg: right-aligned, min 150 px each. */
  footer?: ReactNode;
  /** sm 400 (single-column form, frame 21) · md 560 · lg 760 (two-column form, frame 66) */
  size?: DrawerSize;
  /** Exact width in px; overrides `size`. */
  width?: number;
  /** When set the panel is a `<form>`; a footer `<Button type="submit">` submits it. */
  onSubmit?: FormEventHandler<HTMLFormElement>;
  /** false = backdrop click and Esc do nothing. The round handle still closes. */
  dismissible?: boolean;
  /** Removes the body padding (full-bleed lists, chat). */
  flush?: boolean;
  className?: string;
}

/** Right-side panel for create / edit flows. Slides in from the right; the white round ">" handle on its left edge closes it. */
export function Drawer({
  open,
  onOpenChange,
  title,
  description,
  headerExtra,
  subheader,
  children,
  footer,
  size = "sm",
  width,
  onSubmit,
  dismissible = true,
  flush = false,
  className,
}: DrawerProps) {
  const t = useT();
  const narrow = size === "sm" && !width;
  const pad = narrow ? "px-9" : "px-9";

  const inner = (
    <>
      <header className={cn("flex shrink-0 items-start justify-between gap-6 pb-2 pt-9", pad)}>
        <div className="min-w-0">
          <DialogPrimitive.Title className="text-2xl font-bold text-ink">{title}</DialogPrimitive.Title>
          {description ? (
            <DialogPrimitive.Description className="mt-2 text-sm font-medium text-ink-2">{description}</DialogPrimitive.Description>
          ) : null}
        </div>
        {headerExtra ? <div className="shrink-0 pt-1.5 text-sm font-semibold uppercase tracking-wide text-ink-3">{headerExtra}</div> : null}
      </header>
      {subheader ? <div className={cn("shrink-0 pt-4", pad)}>{subheader}</div> : null}
      <div className={cn("min-h-0 flex-1 overflow-y-auto overscroll-contain", flush ? "" : cn(pad, "pb-6 pt-6"))}>{children}</div>
      {footer ? (
        <footer
          className={cn(
            "flex shrink-0 gap-5 bg-surface pt-4",
            narrow ? "px-6 pb-6 [&>*]:min-w-0 [&>*]:flex-1" : "justify-end px-9 pb-9 [&>*]:min-w-[150px]",
          )}
        >
          {footer}
        </footer>
      ) : null}
    </>
  );

  const panelClass = cn("flex h-full flex-col bg-surface shadow-drawer outline-none", width ? "max-w-[100vw]" : WIDTH[size], className);

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <MotionConfig reducedMotion="user">
        <AnimatePresence>
          {open ? (
            <DialogPrimitive.Portal forceMount>
              <OverlayBackdrop />
              <DialogPrimitive.Content
                asChild
                forceMount
                aria-describedby={undefined}
                onPointerDownOutside={(event) => !dismissible && event.preventDefault()}
                onEscapeKeyDown={(event) => !dismissible && event.preventDefault()}
                onInteractOutside={(event) => !dismissible && event.preventDefault()}
              >
                <motion.div
                  className="fixed inset-y-0 right-0 z-50 outline-none"
                  initial={{ x: "100%" }}
                  animate={{ x: 0, transition: { duration: 0.3, ease: EASE_OUT } }}
                  exit={{ x: "100%", transition: { duration: 0.22, ease: EASE_IN } }}
                >
                  <DialogPrimitive.Close
                    aria-label={t("components.drawer.close")}
                    className="absolute right-full top-1/2 mr-6 hidden size-14 -translate-y-1/2 place-items-center rounded-full bg-surface text-ink shadow-raised transition-transform duration-150 ease-out hover:scale-105 active:scale-95 sm:grid"
                  >
                    <ChevronRight className="size-6" strokeWidth={2} />
                  </DialogPrimitive.Close>
                  {onSubmit ? (
                    <form onSubmit={onSubmit} noValidate className={panelClass} style={width ? { width } : undefined}>
                      {inner}
                    </form>
                  ) : (
                    <div className={panelClass} style={width ? { width } : undefined}>
                      {inner}
                    </div>
                  )}
                </motion.div>
              </DialogPrimitive.Content>
            </DialogPrimitive.Portal>
          ) : null}
        </AnimatePresence>
      </MotionConfig>
    </DialogPrimitive.Root>
  );
}
