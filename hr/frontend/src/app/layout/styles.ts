// Class fragments shared by the shell's own internals (the shell does not import src/components).

export const focusRing =
  "outline-none focus-visible:ring-2 focus-visible:ring-brand/60 focus-visible:ring-offset-2 focus-visible:ring-offset-surface";

/** Soft diffuse elevation for popovers and menus (reference: no border, no backdrop). */
export const popShadow = "shadow-[0_18px_48px_-12px_rgba(18,24,40,0.18),0_2px_10px_rgba(18,24,40,0.05)]";

export const menuSurface = `z-50 rounded-2xl bg-surface p-2 ${popShadow}`;

export const menuItem =
  "flex min-h-11 cursor-pointer select-none items-center gap-2.5 rounded-[10px] px-3 text-base font-semibold text-ink outline-none transition-colors duration-100 data-[highlighted]:bg-subtle";

/** Approved motion defaults (CONTRACTS.md §6). */
export const EASE_OUT = [0.22, 1, 0.36, 1] as const;
export const EASE_IN = [0.4, 0, 1, 1] as const;

export const popMotion = {
  initial: { opacity: 0, y: -6 },
  animate: { opacity: 1, y: 0, transition: { duration: 0.18, ease: EASE_OUT } },
  exit: { opacity: 0, y: -6, transition: { duration: 0.12, ease: EASE_IN } },
} as const;
