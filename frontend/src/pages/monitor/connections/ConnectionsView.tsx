/* Connections (#connections, settings.view; monitor.js loadConnections … systemAction): the company's outside
   systems, one card each — real data, demo data, off, keys needed or a spreadsheet to choose — read again on every
   visit and on a language switch (capability names, key labels and the rest come from the server in ?lang=). Those
   who manage settings connect a system, check it, switch it between real, demo and off, or choose another system for
   a kind of question; the spreadsheet system's Google key is saved the same way (pasted or its .json file). The nav's
   count is the systems that wait for keys or a spreadsheet. The Telegram bots card (BotsCard: the company's bots, each
   answering as one agent, added and removed here) comes with the same reading, first. A change on the
   Departments or Spreadsheets page marks the cards out of date (stale.ts): the next visit shows the skeleton again. */
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { Icon } from "../../../components/Icon";
import { ApiError } from "../../../lib/api";
import { errorText, LoadingPanel } from "../bits";
import { useMonitor, type ViewProps } from "../context";
import { BotsCard } from "./BotsCard";
import type { CheckState } from "./CheckReport";
import { ConnectDialog } from "./ConnectDialog";
import { StateChip, SystemCard, type SystemAct } from "./SystemCard";
import { onConnectionsStale } from "./stale";
import { SwitchDialog } from "./SwitchDialog";
import type { ChangeAnswer, CheckReportData, ConnectionsPage, System } from "./types";

/** The summary's chips: only the states some system is in, always in this order ("mixed" never comes). */
const SUMMARY = ["real", "demo", "keys", "sheet", "off"] as const;

/** A card's check: what it shows, and the last reading of the cards that keeps it (the one right after the check;
 *  the next one shows the remembered "Checked …" line again, as the old page did). */
type CardCheck = CheckState & { until?: number };

export function ConnectionsView({ active, visit }: ViewProps) {
  const { t, lang, can, server, toast, problem, openModal, setNavCount } = useMonitor();
  const [data, setData] = useState<ConnectionsPage | null>(null);
  const [checks, setChecks] = useState<Record<string, CardCheck>>({});
  const [busy, setBusy] = useState<Record<string, boolean>>({});
  const loads = useRef(0);                                // every reading gets the next number
  const shown = useRef(0);                                // the number of the reading on screen

  const load = useCallback(async (): Promise<void> => {
    const mine = ++loads.current;
    try {
      const found = await server.get<ConnectionsPage>("/api/data/connections", lang);
      if (mine < shown.current) return;                   // a newer answer is already on screen
      shown.current = mine;
      setData(found);
      setChecks((old) => {                                // a check still asking stays; a finished one, one reading
        const next: Record<string, CardCheck> = {};
        for (const [id, c] of Object.entries(old)) if (c.kind === "busy" || (c.until ?? 0) >= mine) next[id] = c;
        return next;
      });
      const sm: Partial<ConnectionsPage["summary"]> = found.summary || {};
      setNavCount("conn", (sm.keys || 0) + (sm.sheet || 0));
      problem("connections", null);
    } catch (err) {
      if (mine < shown.current) return;
      if (!(err instanceof ApiError && err.status === 401)) problem("connections", err);
    }
  }, [server, lang, problem, setNavCount]);

  const reload = useRef(load);
  reload.current = load;

  useEffect(() => {                                       // every visit, and a language switch while it is shown
    if (active) void reload.current();
  }, [active, visit, lang]);

  const shownNow = useRef(active);
  shownNow.current = active;
  useEffect(() => onConnectionsStale(() => {              // changed elsewhere: forget the cards (the old null)
    shown.current = ++loads.current;                      // and any answer read before the change
    setData(null);
    if (shownNow.current) void reload.current();          // shown right now (a change that answered late): read now
  }), []);

  /** Check: the system asked with its saved keys (nothing is saved); the report replaces the "Checked …" line. */
  const runCheck = useCallback(async (sys: System) => {
    setChecks((old) => ({ ...old, [sys.id]: { kind: "busy", name: sys.name } }));
    let done: CheckState;
    try {
      const report = await server.post<CheckReportData>("/api/data/connections/check",
        { connector: sys.id, values: {} }, lang);
      done = { kind: "done", report };
    } catch (err) {
      done = { kind: "error", message: errorText(err) };
    }
    const until = loads.current + 1;                       // the reading that follows, now
    setChecks((old) => ({ ...old, [sys.id]: { ...done, until } }));
    await reload.current();
  }, [server, lang]);

  /** Use demo data, Switch off, Switch on (real when it can be and no key is missing, else demo). */
  const setMode = useCallback(async (act: "demo" | "off" | "on", sys: System) => {
    const mode = act === "demo" ? "mock" : act === "off" ? "off"
      : sys.can_real && !(sys.missing || []).length ? "real" : "mock";
    setBusy((old) => ({ ...old, [sys.id]: true }));
    try {
      const res = await server.post<ChangeAnswer>("/api/data/connections/mode", { connector: sys.id, mode }, lang);
      toast(res.message + (res.restarted ? ` ${t.restarted}` : ""));
    } catch (err) {
      toast(errorText(err));
    }
    await reload.current();
    setBusy((old) => {
      const next = { ...old };
      delete next[sys.id];
      return next;
    });
  }, [server, lang, t, toast]);

  const onAct = useCallback((act: SystemAct, sys: System) => {
    const again = () => void reload.current();
    if (act === "connect" || act === "key") openModal(<ConnectDialog sys={sys} onSaved={again} />);
    else if (act === "switch") openModal(<SwitchDialog sys={sys} onDone={again} />);
    else if (act === "check") void runCheck(sys);
    else void setMode(act, sys);
  }, [openModal, runCheck, setMode]);

  if (!data) {
    return <div id="connections-page"><LoadingPanel /></div>;
  }
  const sm: Partial<ConnectionsPage["summary"]> = data.summary || {};
  const manage = can("settings.manage");
  return (
    <div id="connections-page">
      <p className="page-lead">{t.connLead}</p>
      {data.bots && <BotsCard info={data.bots} onChanged={() => void reload.current()} />}
      <div className="sumchips">
        {SUMMARY.filter((k) => sm[k]).map((k) => (
          <Fragment key={k}><StateChip state={k} /><b>{sm[k]}</b></Fragment>
        ))}
      </div>
      {data.systems.length ? (
        <div className="systems">
          {data.systems.map((sys) => (
            <SystemCard key={sys.id} sys={sys} manage={manage} check={checks[sys.id]} busy={Boolean(busy[sys.id])}
                        onAct={onAct} />
          ))}
        </div>
      ) : (
        <div className="empty">
          <div className="art"><Icon name="plug" /></div>
          <p>{t.nothingConnected}</p>
        </div>
      )}
    </div>
  );
}
