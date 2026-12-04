/* What this browser remembers for the pages (the language, the theme): localStorage, quietly — a private window or a
   blocked store just remembers nothing, and the page still works. */

export function recall(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function remember(key: string, value: string | null): void {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    /* nothing kept */
  }
}
