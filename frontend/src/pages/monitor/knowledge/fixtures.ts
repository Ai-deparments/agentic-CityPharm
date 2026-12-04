/* The Knowledge page's server in tests: a fictional burger chain's documents as agentco/apps/pages/services/data.py Data.documents
   lists them (in the server's order: sorted paths), in English and Uzbek, what a search finds, and ways to hold or
   cut off one request. */
import { act, render, screen, waitFor } from "@testing-library/react";
import { createElement, StrictMode } from "react";
import { vi } from "vitest";
import type { Me } from "../../../lib/api";
import { navigate } from "../../../lib/navigate";
import { FakeEventSource } from "../../../test/eventsource";
import { META, monitorServer, OWNER } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import { MonitorPage } from "../MonitorPage";
import type { KnowledgeDoc, KnowledgeList, KnowledgeSearch } from "./types";

/** The server's clock in the tests, in seconds (the files' times are counted back from it). */
export const NOW = Date.parse(META.now) / 1000;
export const DOCS = "GET /api/data/documents";
export const TYPES = [".md", ".txt", ".csv", ".docx", ".xlsx", ".pdf"];

const LAW = { en: "Laws (codes saved from lex.uz)", uz: "Qonunlar (lex.uz dan saqlangan kodekslar)" };
export const BAD = {
  en: "This file could not be read (damaged, password-protected, or not what its name says).",
  uz: "Bu faylni o'qib bo'lmadi (buzilgan, parol bilan himoyalangan yoki nomidagidek emas).",
};

function file(path: string, more: Partial<KnowledgeDoc>): KnowledgeDoc {
  return { path, name: path.split("/").pop()!, size: 1000, modified: NOW - 60, department: "", department_name: "",
    state: "read", passages: 1, problem: null, ...more };
}

/** Seven files: one of each state, everyone's (one in a folder that is no department), three departments and Laws. */
export function documents(uz = false): KnowledgeDoc[] {
  const lang = uz ? "uz" : "en";
  return [
    file("bi/Plan.DOCX", { size: 1572864, modified: NOW - 3 * 86400, department: "bi", department_name: "Analytics",
      state: "problem", passages: 0, problem: BAD[lang] }),
    file("fin/budget.xlsx", { size: 40960, modified: Date.parse("2026-09-01T09:00:00Z") / 1000, department: "fin",
      department_name: "Treasury", state: "read", passages: 1 }),
    file("hr/empty.txt", { size: 0, modified: NOW - 2 * 3600, department: "hr", department_name: "HR", state: "empty",
      passages: 0 }),
    file("hr/rules.md", { size: 2048, modified: NOW - 300, department: "hr", department_name: "HR", state: "read",
      passages: 4 }),
    file("law/Mehnat kodeksi.pdf", { size: 512000, modified: NOW - 2 * 86400, department: "law",
      department_name: LAW[lang], state: "waiting", passages: 0 }),
    file("old/notes.doc", { size: 900, modified: NOW - 6 * 3600, state: "unreadable", passages: 0 }),
    file("price.csv", { size: 512, modified: NOW - 10, state: "read", passages: 3 }),
  ];
}

/** The departments by name, Laws last (as the server sorts them). */
export function departments(uz = false): KnowledgeList["departments"] {
  return [
    { id: "bi", name: "Analytics" },
    { id: "hr", name: "HR" },
    { id: "leadership", name: "Leadership" },
    { id: "fin", name: "Treasury" },
    { id: "law", name: uz ? LAW.uz : LAW.en },
  ];
}

export function list(uz = false, more: Partial<KnowledgeList> = {}): KnowledgeList {
  return { documents: documents(uz), passages: 9, types: TYPES, departments: departments(uz), ...more };
}

/** A company that has added no document yet. */
export function empty(uz = false): KnowledgeList {
  return list(uz, { documents: [], passages: 0 });
}

/** The list in the language the request asks for (?lang=). */
export function byLang(more: Partial<KnowledgeList> = {}) {
  return (call: Call) => ({ body: list(call.url.includes("lang=uz"), more) });
}

/** What an agent would find for "How many vacation days do we have?": the first passage goes into the answer. */
export function found(more: Partial<KnowledgeSearch> = {}): KnowledgeSearch {
  return {
    query: "how | many | vacation | days | have",
    top: 1,
    results: [
      { source: "hr/rules.md", title: "Vacation", score: 0.0608, used: true,
        text: "Vacation: every employee has 21 days a year.\nAsk HR two weeks before." },
      { source: "note:2026-09-30", title: "Holidays", score: 0.1, used: false,
        text: "How many days off at New Year: two." },
    ],
    ...more,
  };
}

const pathOf = (input: RequestInfo | URL) => String(input).split("?")[0];

/** Holds the answer to the `nth` request (from 0) to `path` until the test lets it go; the request itself is made,
 *  and recorded by the fake server, at once. */
export function hold(path: string, nth = 0): () => Promise<void> {
  const answer = globalThis.fetch;
  let open!: () => void;
  const gate = new Promise<void>((resolve) => { open = resolve; });
  let seen = 0;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const res = answer(input, init);
    if (pathOf(input) === path && seen++ === nth) await gate;
    return res;
  }));
  return async () => {
    await act(async () => {
      open();
      await gate;
    });
  };
}

/** Requests to `path` get no answer at all (the network is down), as the browser says it: a TypeError. */
export function cutOff(path: string): void {
  const answer = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (pathOf(input) === path) throw new TypeError("Failed to fetch");
    return answer(input, init);
  }));
}

/** Requests to `path` get `text` as the answer's body, as it is (an HTML page from a proxy, a JSON "null"). */
export function answerRaw(path: string, text: string, type = "text/html"): void {
  const answer = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const res = await answer(input, init);                // still recorded by the fake server
    return pathOf(input) === path ? new Response(text, { status: 200, headers: { "Content-Type": type } }) : res;
  }));
}

/** renderMonitor (test/monitor.tsx), with `first` done to the fake server before the page starts — to hold or cut
 *  off the requests the page makes as it opens (renderMonitor sets up its own server, which would undo them).
 *  `strict`: under React's StrictMode, as main.tsx renders the page (in a development build every effect is run,
 *  cleaned up and run again as the page appears). */
export async function renderWith<T>(hash: string, routes: Routes, first: () => T, me: Me = OWNER, strict = false) {
  window.history.replaceState(null, "", `/${hash}`);
  FakeEventSource.install();
  const to = vi.spyOn(navigate, "to").mockImplementation(() => {});
  const server = monitorServer(routes, me);
  const done = first();
  const view = render(strict ? createElement(StrictMode, null, createElement(MonitorPage)) : createElement(MonitorPage));
  await screen.findByText(META.company);
  await waitFor(() => {
    if (!FakeEventSource.opened.length) throw new Error("the page is not up yet");
  });
  return { ...server, to, view, done };
}

/** Lets the answers already given reach the page: an answer the page must ignore leaves nothing to wait for. */
export async function settle(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => { setTimeout(resolve, 20); });
  });
}
