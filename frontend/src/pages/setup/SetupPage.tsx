/* The setup page (/setup, `agentco setup --web`): the AI company installed and looked after by clicking. The dashboard
   says what is done and what is next; each step runs the same wizard as `agentco setup` in the terminal, its questions
   answered in a drawer (agentco/apps/pages/services/setup.py: WebConsole). On the server only — through the SSH tunnel, never at the
   public address (core.middleware) — for settings.view, each change by what it changes (apps/pages/views/setup.py). */
import { useCallback, useEffect, useRef, useState, type ChangeEvent } from "react";
import { Icon } from "../../components/Icon";
import { ApiError, forgetKey, getJson, loadMe, postFile, postJson, readKey, type Me } from "../../lib/api";
import { fill, saveLang, savedLang, type Lang } from "../../lib/i18n";
import { navigate, signInPath } from "../../lib/navigate";
import { useTheme } from "../../lib/theme";
import { Broken, Dashboard, Welcome } from "./Dashboard";
import type { Overview } from "./overview";
import { Panel, type Accounts, type PanelState } from "./Panels";
import { texts } from "./texts";
import { WizardDrawer } from "./WizardDrawer";

const LIMIT_MB = { zip: 64, license: 1, docs: 20 };          // as the server takes them (agentco/apps/pages/services/setup.py)
const DOCUMENTS = ".docx,.xlsx,.pdf,.csv,.md,.txt";            // what the knowledge package reads (agentco/files.py)
const EVERY_MS = 15000;

type Toast = { text: string; kind: "" | "ok" | "bad"; key: number };

export function SetupPage() {
  const [lang, setLang] = useState<Lang>(() => savedLang() ?? "en");
  const t = texts[lang];
  const theme = useTheme();
  const [me, setMe] = useState<Me | null>(null);
  const [data, setData] = useState<Overview | null>(null);
  const [fatal, setFatal] = useState("");
  const [session, setSession] = useState<{ id: string; action: string } | null>(null);
  const [panel, setPanel] = useState<PanelState | null>(null);
  const [toast, setToast] = useState<Toast | null>(null);
  const [working, setWorking] = useState<string | null>(null);
  const [dept, setDept] = useState("");
  const busy = useRef(0);
  const live = useRef({ lang, data, session, hold: false });     // what the timer and the refresh read now
  useEffect(() => {
    live.current = { lang, data, session, hold: panel?.kind === "owner" };   // no refresh under the owner's password
  });
  const pickers = { zip: useRef<HTMLInputElement>(null), license: useRef<HTMLInputElement>(null), docs: useRef<HTMLInputElement>(null) };

  const say = useCallback((text: string, kind: Toast["kind"] = "") => setToast({ text, kind, key: Date.now() }), []);
  useEffect(() => {                                            // a toast goes by itself; a problem stays longer
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), toast.kind === "bad" ? 14000 : 7000);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const refresh = useCallback(async () => {
    let found: Overview;
    try {
      found = await getJson<Overview>("/api/setup/overview", live.current.lang);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return navigate.to(signInPath());
      if (!live.current.data) setFatal(err instanceof ApiError && err.code === "network" ? texts[live.current.lang].lost
        : (err as Error).message);
      return;                                                  // a blip: keep showing what was there
    }
    setData(found);
    if (!savedLang() && (found.lang === "en" || found.lang === "uz") && found.lang !== live.current.lang) setLang(found.lang);
    const running = found.session;
    if (running && running.state === "running" && live.current.session?.id !== running.id) {
      setSession({ id: running.id, action: running.action });   // a step still running (a reloaded page): its drawer
    }
  }, []);

  useEffect(() => {
    readKey();
    void loadMe().then((who) => (who ? setMe(who) : navigate.to(signInPath())));
  }, []);

  useEffect(() => {                                            // the overview in the page's language
    if (me) void refresh();
  }, [me, lang, refresh]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      const now = live.current;
      if (document.visibilityState === "visible" && !busy.current && !now.session && !now.hold) void refresh();
    }, EVERY_MS);
    return () => window.clearInterval(timer);
  }, [refresh]);

  useEffect(() => {
    const c = data?.company;
    document.documentElement.lang = lang;
    document.title = c?.name ? `${c.name} — ${t.subtitle}` : t.subtitle;
  }, [lang, data, t.subtitle]);

  /** Something the server does for a while: its button waits; the page is not refreshed under it. */
  const doing = async (action: string, work: () => Promise<void>) => {
    busy.current += 1;
    setWorking(action);
    try {
      await work();
    } finally {
      busy.current -= 1;
      setWorking(null);
    }
    void refresh();
  };

  async function startStep(action: string) {
    try {
      const started = await postJson<{ session: string }>("/api/setup/step", { action }, lang);
      setSession({ id: started.session, action });
    } catch (err) {
      say((err as Error).message, "bad");
    }
  }

  const service = (action: string) => {
    if (action === "stop" && !window.confirm(t.confirmStop)) return;
    void doing(`svc:${action}`, async () => {
      try {
        say((await postJson<{ message: string }>("/api/setup/service", { action }, lang)).message, "ok");
      } catch (err) {
        const e = err as ApiError;
        say(e.message + (e.detail ? `\n\n${e.detail}` : ""), "bad");
      }
    });
  };

  const backup = (action: string) => void doing(`bk:${action}`, async () => {
    try {
      const done = await postJson<{ message: string; ok?: boolean }>("/api/setup/backups", { action }, lang);
      say(done.message, done.ok === false ? "bad" : "ok");
    } catch (err) {
      say((err as Error).message, "bad");
    }
  });

  async function upload(e: ChangeEvent<HTMLInputElement>, path: string, mb: number, params?: (file: File) => Record<string, string>) {
    const files = Array.from(e.target.files ?? []);
    e.target.value = "";                                       // the same file can be picked again
    for (const file of files) {
      if (file.size > mb * 1048576) {
        say(fill(t.tooBig, { name: file.name, mb }), "bad");
        continue;
      }
      say(fill(t.uploading, { name: file.name }));
      busy.current += 1;
      try {
        const query = new URLSearchParams({ lang, ...(params ? params(file) : {}) });
        say((await postFile<{ message: string }>(`${path}?${query}`, file)).message, "ok");
      } catch (err) {
        say((err as Error).message, "bad");
      } finally {
        busy.current -= 1;
      }
    }
    void refresh();
  }

  async function deleteDocument(path: string) {
    if (!window.confirm(fill(t.docsDelete, { name: path }))) return;
    try {
      say((await postJson<{ message: string }>("/api/setup/documents/delete", { path }, lang)).message, "ok");
    } catch (err) {
      say((err as Error).message, "bad");
    }
    void refresh();
  }

  async function doctor() {
    setPanel({ kind: "doctor" });
    try {
      setPanel({ kind: "doctor", items: (await getJson<{ items: { ok: boolean; text: string; fix: string }[] }>("/api/setup/doctor", lang)).items });
    } catch (err) {
      setPanel({ kind: "doctor", error: (err as Error).message });
    }
  }

  async function logs() {
    try {
      setPanel({ kind: "logs", text: (await getJson<{ text: string }>("/api/setup/logs?lines=300", lang)).text });
    } catch (err) {
      say((err as Error).message, "bad");
    }
  }

  async function makeAccounts(accounts: Accounts | null) {
    if (accounts && !accounts.username.trim()) return setPanel({ kind: "accounts", error: t.waNeedUser });
    if (accounts && accounts.password !== accounts.repeat) return setPanel({ kind: "accounts", error: t.waMismatch });
    setPanel({ kind: "accounts", working: true });
    const body = accounts ? { username: accounts.username.trim(), name: accounts.name.trim(), password: accounts.password } : {};
    try {
      const made = await postJson<{ owner: { username: string; password: string }; you: string | null }>("/api/setup/accounts", body, lang);
      setPanel({ kind: "owner", username: made.owner.username, password: made.owner.password, you: made.you });
    } catch (err) {
      setPanel({ kind: "accounts", error: (err as Error).message });
    }
  }

  const act = (action: string, arg?: string) => {
    if (action.startsWith("step:")) return void startStep(action.slice(5));
    if (action === "zip") return pickers.zip.current?.click();
    if (action === "license") return pickers.license.current?.click();
    if (action === "docs:add") return pickers.docs.current?.click();
    if (action === "docs:del" && arg) return void deleteDocument(arg);
    if (action.startsWith("svc:")) return service(action.slice(4));
    if (action.startsWith("bk:")) return backup(action.slice(3));
    if (action === "doctor") return void doctor();
    if (action === "logs") return void logs();
    if (action === "web:accounts") return setPanel({ kind: "accounts" });
  };

  const switchLang = () => {
    const next: Lang = lang === "uz" ? "en" : "uz";
    saveLang(next);
    setLang(next);
  };

  const closeStep = useCallback(() => {
    setSession(null);
    void refresh();
  }, [refresh]);
  const stepEnded = useCallback(() => void refresh(), [refresh]);

  const c = data?.company ?? null;
  const named = Boolean(c?.name);
  return (
    <>
      <header className="top">
        <div className="brand">
          <span className="logo" aria-hidden="true">◆</span>
          <div>
            <b>{named ? c!.name : "City Pharm"}</b>
            <small>{t.subtitle}</small>
          </div>
        </div>
        <div className="meta">
          {named && <span className={c!.running ? "pill ok" : "pill off"}>{c!.running ? t.running : t.stopped}</span>}
          {named && <a className="ghost" href="/">{t.live}</a>}
          <button className="ghost" type="button" onClick={switchLang}>{t.lang}</button>
          <button className="ghost" type="button" aria-label={t.theme} title={t.theme} onClick={theme.cycle}>
            <Icon name={theme.dark ? "sun" : "moon"} />
          </button>
        </div>
      </header>
      <main className="setup">
        <div className="wrap">
          <div aria-live="polite">
            {fatal ? <p className="notice fatal" role="alert">{fatal}</p>
              : !data ? <p className="muted waiting">{t.loading}</p>
                : !c ? <Welcome t={t} act={act} home={data.home} />
                  : c.error ? <Broken t={t} act={act} company={c} />
                    : <Dashboard t={t} act={act} working={working} lang={lang} company={c} platform={data.server.platform}
                                 operator={me?.realm === "operator"} dept={dept} onDept={setDept} />}
          </div>
          {panel && (
            <Panel t={t} panel={panel} onClose={() => setPanel(null)} onLogs={() => void logs()} onAccounts={makeAccounts}
                   onDone={() => { forgetKey(); navigate.reload(); }} />
          )}
        </div>
      </main>
      {session && (
        <WizardDrawer key={session.id} t={t} id={session.id} action={session.action} onClose={closeStep} onEnded={stepEnded} toast={say} />
      )}
      {toast && (
        <div className={`toast ${toast.kind}`} role="status" onClick={() => setToast(null)}>{toast.text}</div>
      )}
      <input ref={pickers.zip} type="file" accept=".zip,application/zip" hidden
             onChange={(e) => void upload(e, "/api/setup/company", LIMIT_MB.zip)} />
      <input ref={pickers.license} type="file" accept=".json,application/json" hidden
             onChange={(e) => void upload(e, "/api/setup/license", LIMIT_MB.license)} />
      <input ref={pickers.docs} type="file" accept={DOCUMENTS} multiple hidden
             onChange={(e) => void upload(e, "/api/setup/documents", LIMIT_MB.docs, (file) => ({ name: file.name, dept }))} />
    </>
  );
}
