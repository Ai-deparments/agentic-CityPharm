/* Leaving the page — one object, so tests can watch where a page sends the person (jsdom does not navigate). */
export const navigate = {
  to(url: string): void {
    window.location.assign(url);
  },
  replace(url: string): void {
    window.location.replace(url);
  },
  reload(): void {
    window.location.reload();
  },
};

/** Where to go after signing in: a path on this site from ?next=, never the sign-in page and never another site
 *  (no "//host", and no backslash, which a browser reads as a slash). */
export function nextPath(search: string = window.location.search): string {
  const wanted = new URLSearchParams(search).get("next") || "/";
  return /^\/(?![/\\])[^\s\\]*$/.test(wanted) && !wanted.startsWith("/login") ? wanted : "/";
}

/** The sign-in page, then back here. */
export function signInPath(): string {
  return `/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`;
}
