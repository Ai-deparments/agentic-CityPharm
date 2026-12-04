/* The cards are out of date (monitor.js: orgApply, the spreadsheet's save and "stop using" set
   state.connections = null): a change on the Departments or Spreadsheets page changes what Connections shows (a
   system's state, who asks it, a table chosen), so the next visit starts again from the skeleton instead of showing
   the old cards while it reads. Those views call markConnectionsStale() after such a change succeeds; the
   Connections view (mounted on its first visit, kept afterwards) listens. Nothing listens before that first visit,
   which shows the skeleton anyway. Until the frame has a way for one view to mark another out of date (context.ts),
   this is that way. */

const listeners = new Set<() => void>();

/** Called after a change elsewhere that the Connections cards show. */
export function markConnectionsStale(): void {
  listeners.forEach((listener) => listener());
}

/** The Connections view's ear (returns the way to stop listening). */
export function onConnectionsStale(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
