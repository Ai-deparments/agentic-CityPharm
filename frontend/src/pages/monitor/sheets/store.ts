/* What the page last read of the server, kept outside React's tree: the view draws it, and the mapping dialog (which
   MonitorPage draws over the page, outside this view) reads the same — so a reload (another language, a file just
   uploaded) reaches an open dialog too. `gen` counts the reloads that start the cards afresh, as the old page did when
   it drew them again; a reading after an upload in the dialog keeps them (the old page did not draw them for it). */
import { useSyncExternalStore } from "react";
import type { SheetFile, SheetsOverview } from "./types";

export interface SheetsState {
  data: SheetsOverview | null;
  gen: number;
}

export interface SheetsStore {
  get(): SheetsState;
  /** The server's answer; `keepChecks`: the checks shown on the cards stay (and one still running is shown). */
  set(data: SheetsOverview, opts?: { keepChecks?: boolean }): void;
  /** A file just uploaded, listed at once in the server's order (by name) — the next dialog offers it even when the
   *  page cannot be read again. A file of the same name was replaced in place: what uses it still does. */
  addFile(file: SheetFile): void;
  subscribe(listener: () => void): () => void;
}

export function makeSheetsStore(): SheetsStore {
  let state: SheetsState = { data: null, gen: 0 };
  const listeners = new Set<() => void>();
  const changed = (next: SheetsState) => {
    state = next;
    listeners.forEach((listener) => listener());
  };
  return {
    get: () => state,
    set(data, opts = {}) {
      changed({ data, gen: opts.keepChecks ? state.gen : state.gen + 1 });
    },
    addFile(file) {
      const data = state.data;
      if (!data) return;
      const old = data.files.find((x) => x.name === file.name);
      const files = data.files.filter((x) => x.name !== file.name)
        .concat({ ...file, used_by: old ? old.used_by : file.used_by })
        .sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));   // code-point order, as sorted() in Python
      changed({ data: { ...data, files }, gen: state.gen });
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}

export function useSheets(store: SheetsStore): SheetsState {
  return useSyncExternalStore(store.subscribe, store.get, store.get);
}
