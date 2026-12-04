import type { FormEventHandler, ReactNode } from "react";
import { Dialog as DialogPrimitive } from "radix-ui";
import { AnimatePresence, MotionConfig, motion } from "motion/react";
import { X } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { ButtonSizeContext } from "./button";

export const EASE_OUT = [0.22, 1, 0.36, 1] as const;
export const EASE_IN = [0.55, 0, 0.9, 0.3] as const;

/** Dark backdrop shared by Modal and Drawer. Covers the whole app (sidebar and top bar included). */
export function OverlayBackdrop() {
  return (
    <DialogPrimitive.Overlay asChild forceMount>
      <motion.div
        className="fixed inset-0 z-50 bg-overlay"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1, transition: { duration: 0.24, ease: EASE_OUT } }}
        exit={{ opacity: 0, transition: { duration: 0.18, ease: EASE_IN } }}
      />
    </DialogPrimitive.Overlay>
  );
}

export type ModalSize = "sm" | "md" | "lg" | "xl";

const WIDTH: Record<ModalSize, string> = {
  sm: "max-w-[420px]",
  md: "max-w-[500px]",
  lg: "max-w-[640px]",
  xl: "max-w-[820px]",
};

export interface ModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** 24 px bold heading. Omit only with `aria-label`. */
  title?: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  /** Usually two Buttons; they share the width equally and render at 48 px. */
  footer?: ReactNode;
  /** sm 420 · md 500 (reference) · lg 640 · xl 820 */
  size?: ModalSize;
  /** The reference draws no close icon; enable for long or informational dialogs. */
  showClose?: boolean;
  /** false = backdrop click and Esc do nothing (use for blocking steps). */
  dismissible?: boolean;
  /** When set the modal is a `<form>`; a footer `<Button type="submit">` submits it. */
  onSubmit?: FormEventHandler<HTMLFormElement>;
  /** Centers title, description and content (success / confirmation layouts). */
  align?: "start" | "center";
  className?: string;
  "aria-label"?: string;
}

/** Centred dialog: backdrop fade, panel fade + scale from 0.96. */
export function Modal({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  size = "md",
  showClose = false,
  dismissible = true,
  onSubmit,
  align = "start",
  className,
  ...aria
}: ModalProps) {
  const t = useT();
  const body = (
    <>
      {title ? (
        <DialogPrimitive.Title className={cn("text-2xl font-bold text-ink", showClose && "pr-10")}>{title}</DialogPrimitive.Title>
      ) : (
        <DialogPrimitive.Title className="sr-only">{aria["aria-label"] ?? t("components.dialog.title")}</DialogPrimitive.Title>
      )}
      {description ? (
        <DialogPrimitive.Description className="mt-3 text-sm font-medium leading-6 text-ink-2">{description}</DialogPrimitive.Description>
      ) : null}
      {children ? <div className={cn(title || description ? "mt-6" : "")}>{children}</div> : null}
      {footer ? (
        <ButtonSizeContext.Provider value="md">
          <div className="mt-8 flex gap-5 [&>*]:min-w-0 [&>*]:flex-1">{footer}</div>
        </ButtonSizeContext.Provider>
      ) : null}
    </>
  );

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <MotionConfig reducedMotion="user">
        <AnimatePresence>
          {open ? (
            <DialogPrimitive.Portal forceMount>
              <OverlayBackdrop />
              <div className="pointer-events-none fixed inset-0 z-50 grid place-items-center overflow-y-auto p-6">
                <DialogPrimitive.Content
                  asChild
                  forceMount
                  {...(description ? {} : { "aria-describedby": undefined })}
                  onPointerDownOutside={(event) => !dismissible && event.preventDefault()}
                  onEscapeKeyDown={(event) => !dismissible && event.preventDefault()}
                  onInteractOutside={(event) => !dismissible && event.preventDefault()}
                >
                  <motion.div
                    className={cn(
                      "pointer-events-auto relative w-full rounded-modal bg-surface p-8 shadow-modal outline-none",
                      WIDTH[size],
                      align === "center" && "text-center",
                      className,
                    )}
                    initial={{ opacity: 0, scale: 0.96 }}
                    animate={{ opacity: 1, scale: 1, transition: { duration: 0.26, ease: EASE_OUT } }}
                    exit={{ opacity: 0, scale: 0.97, transition: { duration: 0.18, ease: EASE_IN } }}
                  >
                    {showClose ? (
                      <DialogPrimitive.Close
                        aria-label={t("common.action.close")}
                        className="absolute right-6 top-6 grid size-9 place-items-center rounded-sm text-ink-2 transition-colors duration-150 hover:bg-subtle hover:text-ink"
                      >
                        <X className="size-5" />
                      </DialogPrimitive.Close>
                    ) : null}
                    {onSubmit ? (
                      <form onSubmit={onSubmit} noValidate>
                        {body}
                      </form>
                    ) : (
                      body
                    )}
                  </motion.div>
                </DialogPrimitive.Content>
              </div>
            </DialogPrimitive.Portal>
          ) : null}
        </AnimatePresence>
      </MotionConfig>
    </DialogPrimitive.Root>
  );
}

/** Wrap a footer button to close the modal / drawer it lives in: `<DialogClose asChild><Button>Cancel</Button></DialogClose>`. */
export const DialogClose = DialogPrimitive.Close;
