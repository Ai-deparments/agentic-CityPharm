/* What the People and Insights tests share (not a test itself): a view's requests held until the test lets them
   through, requests that never reach the server, and following a link (the address's hash changes). */
import { act } from "@testing-library/react";
import { vi } from "vitest";

/** Holds the requests to `path` until a test lets each one through (the fake server answers them then). */
export function hold(path: string) {
  const real = globalThis.fetch;
  const held: { url: string; release: () => Promise<void> }[] = [];
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (!url.startsWith(path)) return real(input, init);
    return new Promise<Response>((resolve) => {
      held.push({ url, release: () => act(async () => resolve(real(input, init))) });
    });
  });
  return held;
}

/** The requests to `path` fail as when the server cannot be reached (the browser's TypeError); the rest are
 *  answered as before. */
export function unreachable(path: string) {
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) =>
    String(input).startsWith(path) ? Promise.reject(new TypeError("Failed to fetch")) : real(input, init));
}

/** The address changes, as a link or Back changes it. An async act, awaited: RTL keeps React's act environment on for
 *  the whole of it (awaiting a synchronous act's result reopens React's act queue with that flag off, and every update
 *  landing then warns that the environment does not support act). */
export function go(hash: string) {
  return act(async () => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}
