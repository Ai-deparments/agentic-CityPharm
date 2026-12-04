// The HR pages shown inside the company's platform (in its frame; the server allows that only for the origins of
// HR_EMBED_FROM). The platform draws the menu and the logo, so the shell draws neither (app/layout/AppShell.tsx):
// <html class="hr-embedded"> is set before the first paint, for the styles too.

/** Whether this page is in a frame (reading `window.top` itself is allowed even across origins). */
function framed(): boolean {
  try {
    return window.self !== window.top;
  } catch {
    return true; // a browser that refuses even the comparison: only a frame does that
  }
}

export const EMBEDDED = typeof window !== "undefined" && framed();

/** Marks <html> with `hr-embedded` when the page is in a frame. */
export function markEmbedded(): void {
  if (EMBEDDED) document.documentElement.classList.add("hr-embedded");
}
