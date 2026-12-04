/* "What would an agent find?" (monitor.js searchKnowledge, highlight): a question asked the way an employee would,
   as leadership (who reads everything) or as one department's agent; the passages an agent gets come back, the ones
   that go into its answer marked, the searched words highlighted. Only the last question's answer is shown. */
import { Fragment, useRef, useState, type FormEvent } from "react";
import { Icon } from "../../../components/Icon";
import { errorText } from "../bits";
import { useMonitor } from "../context";
import { cutPassage, highlightParts, readSearch } from "./docs";
import type { KnowledgeList, KnowledgeSearch, SearchHit } from "./types";

type Results =
  | { kind: "none" }
  | { kind: "busy" }
  | { kind: "done"; found: KnowledgeSearch }
  | { kind: "error"; message: string | null };            // null: the answer was not what a search sends

export function SearchPanel({ data }: { data: KnowledgeList }) {
  const { t, lang, server } = useMonitor();
  const [q, setQ] = useState("");
  const [as, setAs] = useState("");
  const [results, setResults] = useState<Results>({ kind: "none" });
  const asked = useRef(0);                                // only the last question's answer is shown

  const asDept = as && data.departments.some((d) => d.id === as) ? as : "";   // one no longer offered: leadership

  async function search(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const mine = ++asked.current;
    const question = q.trim();
    if (!question) {
      setResults({ kind: "none" });
      return;
    }
    setResults({ kind: "busy" });
    try {
      const answer = await server.get<unknown>(
        `/api/data/documents/search?q=${encodeURIComponent(question)}&dept=${encodeURIComponent(asDept)}`, lang);
      const found = readSearch(answer);
      if (mine !== asked.current) return;
      setResults(found ? { kind: "done", found } : { kind: "error", message: null });
    } catch (err) {
      if (mine === asked.current) setResults({ kind: "error", message: errorText(err) });
    }
  }

  const hits = results.kind === "done" ? results.found.results : [];
  return (
    <section className="panel">
      <h3>{t.knTest}</h3>
      <p className="lead">{t.knTestLead}</p>
      <form id="kn-search" className="kn-search" onSubmit={(e) => void search(e)}>
        <input className="input" id="kn-q" placeholder={t.knTestPh} autoComplete="off" value={q}
               onChange={(e) => setQ(e.target.value)} />
        <select className="input" id="kn-as" aria-label={t.knAs} value={asDept} onChange={(e) => setAs(e.target.value)}>
          <option value="">{t.knAsAll}</option>
          {data.departments.map((d, i) => <option key={`${i}:${d.id}`} value={d.id}>{d.name}</option>)}
        </select>
        <button type="submit" className="btn primary"><Icon name="search" className="i sm" />{t.knAsk}</button>
      </form>
      <div id="kn-results">
        {results.kind === "busy" && <div className="sk l3" />}
        {results.kind === "error" && <p className="bad-text">{results.message ?? t.problemTitle}</p>}
        {results.kind === "done" && (hits.length
          ? hits.map((hit, i) => <Hit key={i} hit={hit} query={results.found.query} />)
          : <p className="note">{t.knNoHit}</p>)}
      </div>
    </section>
  );
}

function Hit({ hit, query }: { hit: SearchHit; query: string }) {
  const { t } = useMonitor();
  const passage = cutPassage(hit.text);
  return (
    <div className={hit.used ? "hit used" : "hit"}>
      <div className="hit-head">
        <b>{hit.source}</b>
        {hit.used && <span className="mini real">{t.knUsed}</span>}
        <span className="note">{String(hit.score)}</span>
      </div>
      <div className="hit-text">
        {highlightParts(passage.text, query).map((part, i) => (
          part.mark ? <mark key={i}>{part.text}</mark> : <Fragment key={i}>{part.text}</Fragment>
        ))}
        {passage.more ? " …" : ""}
      </div>
    </div>
  );
}
