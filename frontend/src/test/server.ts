/* A pretend pages' server for tests: it answers by method and path (without ?lang=) and keeps what each request
   sent — its headers (names in small letters) and its JSON body (an uploaded file: its name and size). */
import { vi } from "vitest";

export interface Call {
  method: string;
  path: string;
  url: string;
  headers: Record<string, string>;
  body: unknown;
}

type Answer = { status?: number; body?: unknown };
export type Routes = Record<string, Answer | ((call: Call) => Answer)>;

export function fakeServer(routes: Routes): { calls: Call[] } {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input);
    const body = init.body instanceof Blob ? { file: (init.body as File).name, size: init.body.size }   // an upload
      : init.body ? JSON.parse(String(init.body)) : undefined;
    const call: Call = {
      method: (init.method || "GET").toUpperCase(),
      path: url.split("?")[0],
      url,
      headers: Object.fromEntries(new Headers(init.headers).entries()),
      body,
    };
    calls.push(call);
    const route = routes[`${call.method} ${call.path}`];
    const answer = typeof route === "function" ? route(call) : route ?? { status: 404, body: { error: "not found" } };
    return new Response(JSON.stringify(answer.body ?? {}), {
      status: answer.status ?? 200,
      headers: { "Content-Type": "application/json" },
    });
  }));
  return { calls };
}

/** A server that does not answer at all (stopped, or the network is down). */
export function deadServer(): void {
  vi.stubGlobal("fetch", vi.fn(async () => {
    throw new TypeError("Failed to fetch");
  }));
}
