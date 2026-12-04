/* "Add documents" (monitor.js renderKnowledge's first panel, uploadFiles and the drop handlers): files dropped on the
   zone or chosen with the picker (several at once) go up one after another, for everyone, one department or Laws,
   each with its own line (uploading, added, or why not); the list is read again after the last one. The lines stay
   until the next batch starts (the old page wiped them when the list came back, often before anyone could read a
   refusal). A file over the server's limit is refused here, before it is sent. */
import { useEffect, useRef, useState, type DragEvent, type KeyboardEvent } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { errorText } from "../bits";
import { useMonitor } from "../context";
import { DOC_LIMIT, DOC_MB } from "./docs";
import { moreTexts } from "./moreTexts";
import type { KnowledgeList } from "./types";

type Line = { id: number; name: string } & (
  | { state: "busy" }                                     // being sent
  | { state: "ok" }
  | { state: "big" }                                      // too large to send
  | { state: "bad"; message: string }                     // the server's refusal, or no answer
);

export function AddPanel({ data, onUploaded }: { data: KnowledgeList; onUploaded: () => Promise<void> }) {
  const { t, lang, server } = useMonitor();
  const more = moreTexts[lang];
  const [dept, setDept] = useState("");
  const [lines, setLines] = useState<Line[]>([]);
  const [over, setOver] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const langNow = useRef(lang);                           // each file is sent in the language of that moment
  langNow.current = lang;
  const lineIds = useRef(0);
  const running = useRef(0);                              // batches still sending

  const known = (id: string) => data.departments.some((d) => d.id === id);
  const forDept = dept && known(dept) ? dept : "";        // a department no longer offered: everyone, as shown

  async function upload(files: File[]) {
    if (!files.length) return;
    const target = forDept;                               // read once, when the batch starts
    if (!running.current) setLines([]);                   // the lines of the batches before this one go
    running.current += 1;
    let sent = 0;
    try {
      for (const file of files) {
        const id = ++lineIds.current;
        if (file.size > DOC_LIMIT) {                       // the server would refuse it, often as "Failed to fetch"
          setLines((old) => [...old, { id, name: file.name, state: "big" }]);
          continue;
        }
        setLines((old) => [...old, { id, name: file.name, state: "busy" }]);
        sent += 1;
        let done: Line;
        try {
          await server.upload(`/api/data/documents/upload?lang=${langNow.current}&name=${encodeURIComponent(file.name)}`
            + `&dept=${encodeURIComponent(target)}`, file);
          done = { id, name: file.name, state: "ok" };
        } catch (err) {
          done = { id, name: file.name, state: "bad", message: errorText(err) };
        }
        setLines((old) => old.map((line) => (line.id === id ? done : line)));
      }
    } finally {
      running.current -= 1;
    }
    if (sent) await onUploaded();
  }

  function onKey(e: KeyboardEvent<HTMLLabelElement>) {     // the zone opens the picker from the keyboard too
    if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return;
    e.preventDefault();
    picker.current?.click();
  }

  function onDragOver(e: DragEvent<HTMLLabelElement>) {
    e.preventDefault();
    setOver(true);
  }

  function onDragLeave(e: DragEvent<HTMLLabelElement>) {    // not when the pointer only moves onto the zone's text
    if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false);
  }

  function onDrop(e: DragEvent<HTMLLabelElement>) {
    e.preventDefault();
    setOver(false);
    const files = Array.from(e.dataTransfer?.files ?? []);
    if (files.length) void upload(files);
  }

  return (
    <section className="panel">
      <h3>{t.knAdd}</h3>
      <p className="lead">{t.knTypes}</p>
      <label className={over ? "drop over" : "drop"} id="drop" tabIndex={0} onKeyDown={onKey}
             onDragOver={onDragOver} onDragLeave={onDragLeave} onDrop={onDrop}>
        <Icon name="upload" className="i lg" />
        <span>{t.knDrop} <u>{t.knChoose}</u></span>
        <input type="file" id="kn-files" multiple hidden accept={data.types.join(",")} ref={picker}
               onChange={(e) => {
                 const files = Array.from(e.target.files ?? []);
                 e.target.value = "";                      // the same file can be chosen again
                 void upload(files);
               }} />
      </label>
      <label className="field-row" htmlFor="kn-dept">
        <span>{t.knFor}</span>
        <select className="input" id="kn-dept" value={forDept} onChange={(e) => setDept(e.target.value)}>
          <option value="">{t.knEveryone}</option>
          {data.departments.map((d, i) => <option key={`${i}:${d.id}`} value={d.id}>{d.name}</option>)}
        </select>
        <small className="hint">{t.knForHint}</small>
      </label>
      <ul className="uploads" id="uploads">
        {lines.map((line) => {
          if (line.state === "busy") {
            return (
              <li key={line.id}>
                <span className="typing"><i /><i /><i /></span> {fill(t.knUploading, { name: line.name })}
              </li>
            );
          }
          if (line.state === "ok") {
            return <li key={line.id} className="ok-text"><Icon name="check" className="i sm" /> {fill(t.knUploaded, { name: line.name })}</li>;
          }
          const why = line.state === "bad" ? line.message : fill(more.knTooBig, { mb: DOC_MB });
          return <li key={line.id} className="bad-text"><Icon name="alert" className="i sm" /> {line.name}: {why}</li>;
        })}
      </ul>
    </section>
  );
}

/** While the view is shown, a file dropped beside the zone is not opened by the browser (which left the page); the
 *  pointer says it cannot be dropped there. Other drags (text into a field) are left alone, and so is every drop
 *  zone, as the old page's handlers served "#drop, #sheet-drop": a Spreadsheets dialog left open across Back onto
 *  #knowledge still takes its file (both zones are a `.drop`; a zone that took the drag has prevented its default). */
export function useNoStrayDrop(active: boolean): void {
  useEffect(() => {
    if (!active) return;
    const stray = (e: globalThis.DragEvent) => !e.defaultPrevented
      && Array.from(e.dataTransfer?.types ?? []).includes("Files")
      && !(e.target as Element | null)?.closest?.("#drop, #sheet-drop, .drop");
    const over = (e: globalThis.DragEvent) => {
      if (!stray(e)) return;
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = "none";
    };
    const drop = (e: globalThis.DragEvent) => {
      if (stray(e)) e.preventDefault();
    };
    document.addEventListener("dragover", over);
    document.addEventListener("drop", drop);
    return () => {
      document.removeEventListener("dragover", over);
      document.removeEventListener("drop", drop);
    };
  }, [active]);
}
