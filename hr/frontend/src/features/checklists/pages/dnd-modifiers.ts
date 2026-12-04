import type { Modifier } from "@dnd-kit/core";

/** Keeps a dragged row on its vertical axis (same as @dnd-kit/modifiers, which is not installed). */
export const restrictToVerticalAxis: Modifier = ({ transform }) => ({ ...transform, x: 0 });
