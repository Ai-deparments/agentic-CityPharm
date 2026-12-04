/* This account's own page: what is on it now (untick to hide; the second row's order), and what can be added to the
   second row ("More"). Saved for this account only. */
import { useState } from "react";
import { DialogForm } from "../Modal";
import { useMonitor } from "../context";
import { homeTexts } from "./texts";
import type { BusinessPage, LayoutEntry } from "./types";

type Row = { id: string; name: string; on: boolean };

export function CustomizeDialog({ page, save }: { page: BusinessPage; save: (blocks: LayoutEntry[]) => Promise<void> }) {
  const { lang } = useMonitor();
  const s = homeTexts[lang];
  const visible = [...page.top, ...page.attention, ...page.second].map((c) => c.id);
  const second = new Set(page.second.map((c) => c.id));
  const names = new Map(page.available.map((a) => [a.id, a.name]));
  const [shown, setShown] = useState<Row[]>(
    [...visible, ...page.hidden].map((id) => ({ id, name: names.get(id) ?? id, on: !page.hidden.includes(id) })));
  const [addable, setAddable] = useState<Row[]>(
    page.available.filter((a) => !visible.includes(a.id) && !page.hidden.includes(a.id)).map((a) => ({ ...a, on: false })));
  const move = (i: number, by: number) => setShown((old) => {
    const next = [...old];
    const j = i + by;
    if (j < 0 || j >= next.length || !second.has(next[i].id) || !second.has(next[j].id)) return old;
    [next[i], next[j]] = [next[j], next[i]];
    return next;
  });
  const toggle = (set: typeof setShown, id: string, on: boolean) => set((old) => old.map((r) => (r.id === id ? { ...r, on } : r)));
  const body = (): LayoutEntry[] => [
    ...shown.map((r) => ({ id: r.id, hidden: !r.on, added: r.on && page.added.includes(r.id) })),
    ...addable.map((r) => ({ id: r.id, hidden: false, added: r.on })),
  ];
  return (
    <>
      <h2>{s.customizeTitle}</h2>
      <p className="lead">{s.customizeLead}</p>
      <DialogForm go={s.save} onSubmit={() => save(body())}>
        <h3>{s.onPage}</h3>
        <ul className="hm-layout" id="hm-shown">
          {shown.map((r, i) => (
            <li key={r.id}>
              <label className="bu-check">
                <input type="checkbox" checked={r.on} onChange={(e) => toggle(setShown, r.id, e.target.checked)} />
                <span>{r.name}</span>
              </label>
              {second.has(r.id) && (
                <>
                  <button type="button" className="btn sm" aria-label={`${s.up}: ${r.name}`} onClick={() => move(i, -1)}>↑</button>
                  <button type="button" className="btn sm" aria-label={`${s.down}: ${r.name}`} onClick={() => move(i, 1)}>↓</button>
                </>
              )}
            </li>
          ))}
        </ul>
        {addable.length > 0 && (
          <>
            <h3>{s.canAdd}</h3>
            <ul className="hm-layout" id="hm-addable">
              {addable.map((r) => (
                <li key={r.id}>
                  <label className="bu-check">
                    <input type="checkbox" checked={r.on} onChange={(e) => toggle(setAddable, r.id, e.target.checked)} />
                    <span>{r.name}</span>
                  </label>
                </li>
              ))}
            </ul>
          </>
        )}
      </DialogForm>
    </>
  );
}
