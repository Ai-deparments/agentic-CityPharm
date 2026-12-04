/* The test board (/board): ask any agent a question and watch the company answer it — who asked whom, the tools,
   the time and the cost — then replay it three times faster. One question at a time; for agents.ask (the server
   checks it, apps/pages/views/board.py): it spends the company's budget. */
import { useCallback, useEffect, useRef, useState } from "react";
import { Icon } from "../../components/Icon";
import { ApiError, getJson, heldKey, loadMe, postJson, readKey } from "../../lib/api";
import { fill, saveLang, savedLang, type Lang } from "../../lib/i18n";
import { navigate, signInPath } from "../../lib/navigate";
import { useTheme } from "../../lib/theme";
import type { Org } from "./names";
import { OrgBoard, type Bubble } from "./OrgBoard";
import { newRun, step, type Run, type RunEvent } from "./run";
import { Answer, AskForm, RunPanel } from "./SidePanel";
import { texts } from "./texts";

interface Spend {
  provider: string;
  spent: number;
  budget: number;
}

const BUBBLE_MS = 3500;

export function BoardPage() {
  const [lang, setLang] = useState<Lang>(() => savedLang() ?? "en");
  const t = texts[lang];
  const theme = useTheme();
  const [org, setOrg] = useState<Org | null>(null);
  const [fatal, setFatal] = useState("");
  const [spend, setSpend] = useState<Spend | null>(null);
  const [target, setTarget] = useState("");
  const [question, setQuestion] = useState("");
  const [run, setRun] = useState<Run | null>(null);
  const [speed, setSpeed] = useState(1);                     // 3 while replaying
  const [events, setEvents] = useState<RunEvent[]>([]);      // the last question's events, for the replay
  const [notice, setNotice] = useState("");
  const [elapsed, setElapsed] = useState(0);
  const [bubbles, setBubbles] = useState<Bubble[]>([]);
  const box = useRef<HTMLTextAreaElement>(null);
  const source = useRef<EventSource | null>(null);
  const timers = useRef<number[]>([]);
  const started = useRef(0);
  const bubbleKey = useRef(0);

  const refreshSpend = useCallback(async () => {
    try {
      setSpend(await getJson<Spend>("/api/status"));
    } catch {
      /* the board still works */
    }
  }, []);

  useEffect(() => {
    let live = true;
    const start = async () => {
      readKey();
      if (!(await loadMe())) {
        if (live) navigate.to(signInPath());
        return;
      }
      try {
        const found = await getJson<Org>("/api/org");
        if (!live) return;
        if (!savedLang() && (found.lang === "uz" || found.lang === "en")) setLang(found.lang);
        setOrg(found);
        setTarget(found.entry);
        void refreshSpend();
      } catch (err) {
        if (!live) return;
        if (err instanceof ApiError && err.status === 401) navigate.to(signInPath());
        else setFatal(err instanceof Error ? err.message : String(err));
      }
    };
    void start();
    return () => {
      live = false;
    };
  }, [refreshSpend]);

  useEffect(() => {
    document.documentElement.lang = lang;
    if (org) document.title = `${org.company} — live`;
  }, [lang, org]);

  const working = Boolean(run && !run.finished);
  useEffect(() => {                                           // the clock of the question running
    if (!working) return;
    const ticker = window.setInterval(() => setElapsed(((Date.now() - started.current) / 1000) * speed), 200);
    return () => window.clearInterval(ticker);
  }, [working, speed]);

  const finished = Boolean(run?.finished);
  useEffect(() => {
    if (finished) void refreshSpend();
  }, [finished, refreshSpend]);

  useEffect(() => () => {                                     // leaving the page: no stream, no timers
    source.current?.close();
    timers.current.forEach((id) => window.clearTimeout(id));
  }, []);

  /** One event of the run: the board's state, and a tool's name over the agent using it for a moment. */
  const apply = useCallback((ev: RunEvent) => {
    setRun((now) => (now ? step(now, ev) : now));
    if (ev.kind === "tool_call" && ev.name && ev.name !== "delegate" && ev.name !== "report" && ev.agent) {
      const bubble = { key: ++bubbleKey.current, agent: ev.agent, text: ev.name.replace("__", ": ") };
      setBubbles((all) => [...all, bubble]);
      window.setTimeout(() => setBubbles((all) => all.filter((b) => b.key !== bubble.key)), BUBBLE_MS);
    }
  }, []);

  /** A new run on the board: a clean board, the clock at zero. */
  const begin = (pace: number, first: string) => {
    timers.current.forEach((id) => window.clearTimeout(id));
    timers.current = [];
    source.current?.close();
    setBubbles([]);
    setNotice("");
    setSpeed(pace);
    setElapsed(0);
    started.current = Date.now();
    setRun(newRun(first));
  };

  async function ask() {
    const text = question.trim();
    if (!text || working || !org) return;
    begin(1, target);
    setEvents([]);
    let runId: string;
    try {
      runId = (await postJson<{ run: string }>("/api/ask", { question: text, agent: target })).run;
    } catch (err) {
      setRun(null);
      if (err instanceof ApiError && err.status === 401) return navigate.to(signInPath());
      setNotice(err instanceof ApiError && err.status === 409 ? t.busy : fill(t.problem, { m: (err as Error).message }));
      return;
    }
    const key = heldKey();
    const stream = new EventSource(`/api/events?run=${encodeURIComponent(runId)}${key ? `&t=${encodeURIComponent(key)}` : ""}`);
    source.current = stream;
    stream.onmessage = (message) => {
      const ev = JSON.parse(message.data) as RunEvent;
      setEvents((all) => [...all, ev]);
      apply(ev);
      if (ev.kind === "done" || ev.kind === "error") stream.close();
    };
    stream.onerror = () => {
      stream.close();
      setRun((now) => (now && !now.finished ? step(now, { kind: "error", t: 0, message: texts[lang].lost }) : now));
    };
  }

  function replay() {
    if (!events.length || working) return;
    begin(3, events.find((e) => e.agent)?.agent ?? target);
    for (const ev of events) timers.current.push(window.setTimeout(() => apply(ev), (ev.t * 1000) / 3));
  }

  const pick = (id: string) => {
    setTarget(id);
    box.current?.focus();
  };

  const switchLang = () => {
    const next: Lang = lang === "uz" ? "en" : "uz";
    saveLang(next);
    setLang(next);
  };

  if (fatal) return <p className="notice fatal" role="alert">{fatal}</p>;

  const sub = org?.provider === "claude-code";
  return (
    <>
      <header className="top">
        <div className="brand">
          <span className="logo" aria-hidden="true">◆</span>
          <div>
            <b>{org?.company || "City Pharm"}</b>
            <small>{t.subtitle}</small>
          </div>
        </div>
        <div className="meta">
          {org && <span className={sub ? "pill sub" : "pill"}>{sub ? t.sub : t.apiKey}</span>}
          {spend && spend.provider !== "claude-code" && (
            <span className="pill muted">{fill(t.spend, { s: spend.spent.toFixed(2), b: spend.budget.toFixed(2) })}</span>
          )}
          <a className="ghost" href="/">{t.monitorLink}</a>
          <a className="ghost" href="/setup">{t.setupLink}</a>
          <button className="ghost" type="button" onClick={switchLang}>{t.lang}</button>
          <button className="ghost" type="button" aria-label={t.theme} title={t.theme} onClick={theme.cycle}>
            <Icon name={theme.dark ? "sun" : "moon"} />
          </button>
        </div>
      </header>
      {org && (
        <main>
          <OrgBoard org={org} target={target} marks={run?.marks ?? {}} wires={run?.wires ?? []} live={Boolean(run)}
                    bubbles={bubbles} hint={t.clickHint} label={t.organisation} onPick={pick} />
          <aside id="side">
            <AskForm t={t} org={org} target={target} question={question} box={box} notice={notice}
                     working={working ? (speed > 1 ? t.replaying : t.working) : ""}
                     canReplay={!working && Boolean(run) && events.length > 0}
                     onTarget={setTarget} onQuestion={setQuestion} onAsk={ask} onReplay={replay} />
            {run && <RunPanel t={t} org={org} run={run} elapsed={elapsed} />}
            {run?.answer != null && <Answer t={t} text={run.answer} />}
          </aside>
        </main>
      )}
    </>
  );
}
