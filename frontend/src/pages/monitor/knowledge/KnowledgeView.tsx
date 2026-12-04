/* Knowledge (#knowledge, company.edit; monitor.js loadKnowledge … searchKnowledge): the documents the agents read —
   the company's knowledge/ folder, knowledge/<dept>/ for one department, knowledge/law/ for the laws saved from lex.uz.
   Documents are added (dropped or chosen, for everyone, a department or Laws), read now instead of within the hour,
   searched the way an agent would search them, and deleted. The list is read on every visit, after every change and
   on a language switch (the Laws' name and the reasons a file could not be read come from the server in ?lang=);
   while it is read again, the list before stays on screen. Only the answer to the newest read counts: an older one
   that comes later (in the language before, say) is dropped, whether the newest succeeded or failed. */
import { useCallback, useEffect, useRef, useState } from "react";
import { Icon } from "../../../components/Icon";
import { ApiError } from "../../../lib/api";
import { fill } from "../../../lib/i18n";
import { errorText, LoadingPanel } from "../bits";
import { useMonitor, type ViewProps } from "../context";
import { AddPanel, useNoStrayDrop } from "./AddPanel";
import { DocList } from "./DocList";
import { readList } from "./docs";
import { moreTexts } from "./moreTexts";
import { SearchPanel } from "./SearchPanel";
import type { KnowledgeList, ReadAnswer } from "./types";

export function KnowledgeView({ active, visit }: ViewProps) {
  const { t, lang, server, toast, problem } = useMonitor();
  const [data, setData] = useState<KnowledgeList | null>(null);
  const [reading, setReading] = useState(false);
  const readingNow = useRef(false);                       // a second click before the button shows it is busy
  const loads = useRef(0);                                // every load gets the next number

  const load = useCallback(async (): Promise<void> => {
    const mine = ++loads.current;
    try {
      const answer = await server.get<unknown>("/api/data/documents", lang);
      if (mine !== loads.current) return;                 // a newer read was started: only its answer counts
      const found = readList(answer);
      if (!found) throw new Error("");                    // not the list: the banner's title says it
      setData(found);
      problem("knowledge", null);
    } catch (err) {
      if (mine !== loads.current) return;
      if (!(err instanceof ApiError && err.status === 401)) problem("knowledge", err);   // a 401 signs in instead
    }
  }, [server, lang, problem]);

  const reload = useRef(load);
  reload.current = load;
  const again = useCallback(() => reload.current(), []);

  useEffect(() => {                                       // every visit, and a language switch while it is shown
    if (active) void reload.current();
  }, [active, visit, lang]);

  useNoStrayDrop(active);

  const readNow = useCallback(async () => {
    if (readingNow.current) return;
    readingNow.current = true;
    setReading(true);
    try {
      const done = await server.post<ReadAnswer | null>("/api/data/documents/read", {}, lang);
      toast(done?.message ?? "");
    } catch (err) {
      toast(errorText(err));
    }
    await reload.current();
    readingNow.current = false;
    setReading(false);
  }, [server, lang, toast]);

  if (!data) {
    return <div id="knowledge-page"><LoadingPanel /></div>;
  }
  const waiting = data.documents.some((doc) => doc.state === "waiting");
  return (
    <div id="knowledge-page">
      <p className="page-lead">{t.knLead}</p>
      <div className="grid2">
        <AddPanel data={data} onUploaded={again} />
        <SearchPanel data={data} />
      </div>
      <section className="panel">
        <div className="panel-head">
          <h3>{t.knDocs} · {data.documents.length}</h3>
          <span className="note">{data.passages === 1 ? moreTexts[lang].knPassages1 : fill(t.knPassages, { n: data.passages })}</span>
          <button type="button" className={waiting ? "btn small primary" : "btn small"} id="kn-read" disabled={reading}
                  onClick={() => void readNow()}>
            {reading
              ? <><span className="typing"><i /><i /><i /></span> {t.knReading}</>
              : <><Icon name="refresh" className="i sm" />{t.knRead}</>}
          </button>
        </div>
        <DocList docs={data.documents} onDeleted={() => void again()} />
      </section>
    </div>
  );
}
