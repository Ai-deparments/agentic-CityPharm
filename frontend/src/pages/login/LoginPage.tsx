/* Signing in (docs/web-access.md): a web account's user name or e-mail and password; a new password when the one
   given was one-time; and a plain answer when an account may not open a page. There is no sign-up here: the owner's
   account is seeded on the server (./bin/agentco users seed, the end of setup) and the owner adds the others. */
import { useEffect, useRef, useState, type CSSProperties, type FormEvent } from "react";
import { PasswordField, TextField } from "../../components/Field";
import { Icon } from "../../components/Icon";
import { ApiError, forgetKey, getJson, loadMe, postJson, readKey, setCsrf, type AuthState, type Me } from "../../lib/api";
import { fill, saveLang, savedLang, type Lang } from "../../lib/i18n";
import { navigate, nextPath } from "../../lib/navigate";
import { useTheme } from "../../lib/theme";
import { BRAND_NAME, LOGO, LOGO_ON_BRAND } from "../monitor/brand";
import { CompanyArt } from "./CompanyArt";
import { texts } from "./texts";

type Mode = "loading" | "signin" | "change" | "none" | "nodb" | "denied";

/** A part's place in the order things arrive (styles/motion.css). */
const nth = (d: number) => ({ "--d": d }) as CSSProperties;
type Notice = { tone: "bad" | "warn"; text?: string; known?: "lost" | "mismatch" };

/** What the server said, as the page shows it: a locked account or too many attempts is a warning, not an error. */
function noticeOf(err: unknown): Notice {
  if (err instanceof ApiError && err.code !== "network") {
    return { tone: err.code === "auth.locked" || err.code === "auth.throttled" ? "warn" : "bad", text: err.message };
  }
  return { tone: "bad", known: "lost" };
}

export function LoginPage() {
  const [lang, setLang] = useState<Lang>(() => savedLang() ?? "en");
  const t = texts[lang];
  const theme = useTheme();
  const [state, setState] = useState<Partial<AuthState>>({});
  const [me, setMe] = useState<Me | null>(null);
  const [mode, setMode] = useState<Mode>("loading");
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busy, setBusy] = useState(false);
  const [shake, setShake] = useState(0);                  // a wrong password shakes the form (each time anew)
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [current, setCurrent] = useState("");
  const [repeat, setRepeat] = useState("");
  const signedInWith = useRef("");          // a one-time password just used: choosing a new one does not ask it again
  const denied = new URLSearchParams(window.location.search).get("denied") ?? "";

  useEffect(() => {
    let live = true;
    const start = async () => {
      readKey();
      let found: Partial<AuthState> = {};
      try {
        found = await getJson<AuthState>("/api/auth/state");
      } catch {
        if (live) setNotice({ tone: "bad", known: "lost" });
      }
      if (!live) return;
      if (!savedLang() && found.lang === "uz") setLang("uz");
      setState(found);
      if (found.signed_in) {
        const who = await loadMe();
        if (!live) return;
        setMe(who);
        if (denied) setMode("denied");
        else if (found.must_change_password) setMode("change");
        else navigate.replace(nextPath());
        return;
      }
      setMode(found.database === false ? "nodb" : found.accounts === false ? "none" : "signin");
    };
    void start();
    return () => {
      live = false;
    };
  }, [denied]);

  useEffect(() => {
    document.documentElement.lang = lang;
    document.title = `${state.company || BRAND_NAME} — ${t.signIn}`;
  }, [lang, state.company, t.signIn]);

  const switchLang = () => {
    const next: Lang = lang === "uz" ? "en" : "uz";
    saveLang(next);
    setLang(next);
  };

  async function signIn(e: FormEvent) {
    e.preventDefault();
    setNotice(null);
    setBusy(true);
    try {
      const who = await postJson<Me>("/api/auth/login", { login, password }, lang);
      forgetKey();                                    // signed in: the one-time key has done its work
      if (who.must_change_password) {
        signedInWith.current = password;
        setCsrf(who.csrf);
        setMe(who);
        setPassword("");
        setMode("change");
        setBusy(false);
        return;
      }
      navigate.replace(nextPath());
    } catch (err) {
      setNotice(noticeOf(err));
      setPassword("");
      setBusy(false);
      setShake((n) => n + 1);
      document.getElementById("password")?.focus();
    }
  }

  async function choose(e: FormEvent) {
    e.preventDefault();
    if (password !== repeat) {
      setNotice({ tone: "bad", known: "mismatch" });
      return;
    }
    setNotice(null);
    setBusy(true);
    try {
      await postJson("/api/auth/password", { current: signedInWith.current || current, new: password }, lang);
      signedInWith.current = "";
      navigate.replace(nextPath());
    } catch (err) {
      setNotice(noticeOf(err));
      setBusy(false);
    }
  }

  async function signOut() {
    try {
      await postJson("/api/auth/logout", {});
    } catch {
      /* signed out already */
    }
    navigate.to("/login");
  }

  const banner = notice && (
    <div className={`banner ${notice.tone}`} role="alert">
      <Icon name="alert" />
      <div>{notice.known ? t[notice.known] : notice.text}</div>
    </div>
  );

  const secret = { show: t.show, hide: t.hide, capsLock: t.caps };
  const button = (label: string) => (
    <button className="btn primary wide" type="submit" disabled={busy}>{busy ? t.working : label}</button>
  );

  const body = () => {
    switch (mode) {
      case "loading":
        return <div className="auth-loading" aria-busy="true" />;
      case "change":
        return (
          <>
            <h1 id="auth-title">{t.changeTitle}</h1>
            <p className="auth-lead">{t.changeLead}</p>
            {banner}
            <form key="change" onSubmit={choose} noValidate autoComplete="on">
              {!signedInWith.current && (
                <PasswordField id="current" label={t.current} value={current} onValue={setCurrent} {...secret}
                               autoComplete="current-password" required autoFocus />
              )}
              <PasswordField id="password" label={t.newPw} value={password} onValue={setPassword} {...secret}
                             autoComplete="new-password" minLength={10} required autoFocus={Boolean(signedInWith.current)} />
              <PasswordField id="repeat" label={t.repeat} value={repeat} onValue={setRepeat} {...secret}
                             autoComplete="new-password" minLength={10} required />
              <small className="hint">{t.pwHint}</small>
              {button(t.save)}
            </form>
          </>
        );
      case "none":
        return (
          <>
            <h1 id="auth-title">{t.noneTitle}</h1>
            <p className="auth-lead">{t.noneLead}</p>
            {banner}
            <div className="auth-extra">
              <code className="cmd">{t.noneStep}</code>
              <p className="hint">{t.noneAfter}</p>
            </div>
          </>
        );
      case "nodb":
        return (
          <>
            <h1 id="auth-title">{t.noDbTitle}</h1>
            <p className="auth-lead">{t.noDbLead}</p>
            {banner}
            <div className="auth-extra">
              <a className="btn primary wide" href={nextPath()}>{t.continue}</a>
            </div>
          </>
        );
      case "denied":
        return (
          <>
            <h1 id="auth-title">{t.deniedTitle}</h1>
            <p className="auth-lead">{fill(t.deniedLead, { page: t.pages[denied] ?? denied })}</p>
            {banner}
            <div className="auth-extra">
              {me && <p className="hint">{fill(t.signedAs, { name: me.name })}</p>}
              {me?.permissions.includes("monitor.view") && <a className="btn primary wide" href="/">{t.toMonitor}</a>}
              <button className="btn wide" type="button" onClick={signOut}>{t.other}</button>
            </div>
          </>
        );
      default:
        return (
          <>
            <h1 id="auth-title" className="mo-rise" style={nth(1)}>{t.signIn}</h1>
            <p className="auth-lead mo-rise" style={nth(2)}>{t.signInLead}</p>
            {banner}
            <form key="signin" onSubmit={signIn} noValidate autoComplete="on" style={nth(3)}
                  className={shake ? (shake % 2 ? "mo-shake-a" : "mo-shake-b") : "mo-rise"}>
              <TextField id="login" label={t.login} value={login} onValue={setLogin} autoComplete="username"
                         maxLength={254} required autoCapitalize="none" autoFocus />
              <PasswordField id="password" label={t.password} value={password} onValue={setPassword} {...secret}
                             autoComplete="current-password" required />
              {button(t.submit)}
            </form>
          </>
        );
    }
  };

  return (
    <div className="auth-split">
    <aside className="auth-art" aria-hidden="true">
      <div className="auth-ambient"><i /></div>
      {LOGO_ON_BRAND && <img className="auth-art-logo" src={LOGO_ON_BRAND} alt="" />}
      <div className="auth-art-pic"><CompanyArt departments={t.artDepartments} /></div>
      <div className="auth-art-copy" key={lang}>
        <h2 className="mo-rise" style={nth(1)}>{t.artHeadline}</h2>
        <ul>{t.artPoints.map((p, i) => <li key={p} className="mo-rise" style={nth(i + 2)}>{p}</li>)}</ul>
      </div>
    </aside>
    <main className="auth-shell">
      <section className="auth-card" aria-labelledby="auth-title" aria-busy={mode === "loading"}>
        <div className="auth-brand">
          <span className={LOGO ? "mark logo" : "mark"}>{LOGO ? <img src={LOGO} alt="" /> : <Icon name="live" />}</span>
          <div>
            <b>{state.company || BRAND_NAME}</b>
            <small>{t.subtitle}</small>
          </div>
        </div>
        {body()}
      </section>
      <footer className="auth-foot">
        <button className="chip-btn" type="button" onClick={switchLang}>{t.lang}</button>
        <button className="chip-btn" type="button" aria-label={t.theme} title={t.theme} onClick={theme.cycle}>
          <Icon name={theme.dark ? "sun" : "moon"} />
        </button>
      </footer>
    </main>
    </div>
  );
}
