// Signing in to the HR app (its name, logo, colour and languages are the company's: src/lib/brand.ts). There is no sign-up here: accounts are made by the owner / HR administrator.
//   1. GET /api/auth/me — already signed in? then straight on to ?next= (or /hr); with ?denied= the page says why
//      the page asked for was refused; a one-time password still to be replaced opens the "new password" form.
//   2. POST /api/auth/login {login, password}, then GET /api/auth/me (the session's CSRF value and must_change_password).
//   3. must_change_password → POST /api/auth/password {current, new} (X-CSRF-Token), then on to ?next=.
// Errors arrive as {error, code}; the known codes (auth.*, pw.*) are worded in texts.ts in the page's language.
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { CircleAlert, Eye, EyeOff } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LogoMark } from "@/app/layout/icons";
import { cn } from "@/lib/cn";
import { currentBrand, PHOTO_URL, setPageTitle, useBrand, type Brand } from "@/lib/brand";
import { fill, texts, type LoginLang } from "./texts";

/** The HR pages' language key (src/i18n LOCALE_KEY): one choice for the sign-in page and the HR pages. */
const LOCALE_KEY = "hr.lang";
const HOME = "/hr";

interface Me {
  name?: string;
  username?: string;
  csrf?: string | null;
  must_change_password?: boolean;
}

type Mode = "loading" | "signin" | "change" | "denied";

class ApiError extends Error {
  constructor(public readonly status: number, public readonly code: string, message: string) {
    super(message);
  }
}

const LOGIN_LANGS: readonly LoginLang[] = ["uz", "ru"];

/** The languages this page has words for that the company offers (at least one). */
function offeredLangs(brand: Brand = currentBrand()): LoginLang[] {
  const offered = brand.languages.filter((lang): lang is LoginLang => LOGIN_LANGS.includes(lang as LoginLang));
  return offered.length ? offered : ["uz"];
}

/** The person's choice when the company offers it, else the company's language, else the first it offers. */
function savedLang(brand: Brand = currentBrand()): LoginLang {
  const offered = offeredLangs(brand);
  let stored: string | null = null;
  try {
    stored = localStorage.getItem(LOCALE_KEY);
  } catch {
    /* storage unavailable */
  }
  if (stored && offered.includes(stored as LoginLang)) return stored as LoginLang;
  return offered.includes(brand.language as LoginLang) ? (brand.language as LoginLang) : offered[0]!;
}

function saveLang(lang: LoginLang) {
  try {
    localStorage.setItem(LOCALE_KEY, lang);
  } catch {
    /* storage unavailable: this tab only */
  }
}

/** A path inside this site only (one leading slash, no backslash or space), else null — never an outside address. */
function safePath(path: string | null): string | null {
  return path && /^\/(?![/\\])[^\s\\]*$/.test(path) && !path.startsWith("/login") ? path : null;
}

const params = new URLSearchParams(window.location.search);
const denied = safePath(params.get("denied"));
/** /login?sso=0: the platform's sign-in link was refused (GET /api/auth/sso says no more than that). */
const ssoRefused = params.get("sso") === "0";
const nextPath = () => safePath(params.get("next")) ?? HOME;

/** The server answers refusals in Uzbek or English only: Russian pages get Uzbek (our own words cover the known codes). */
const withLang = (path: string, lang: LoginLang) => `${path}?lang=${lang === "ru" ? "uz" : lang}`;

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      credentials: "same-origin",
      ...init,
      headers: { accept: "application/json", ...(init.body ? { "content-type": "application/json" } : {}), ...init.headers },
    });
  } catch {
    throw new ApiError(0, "network", "");
  }
  const text = await response.text();
  let body: Record<string, unknown> = {};
  try {
    body = text ? (JSON.parse(text) as Record<string, unknown>) : {};
  } catch {
    /* not JSON (a proxy's error page) */
  }
  if (!response.ok) throw new ApiError(response.status, String(body.code ?? "error"), String(body.error ?? ""));
  return body as T;
}

const getMe = () => call<Me>("/api/auth/me");

export function LoginPage() {
  const brand = useBrand();
  const [lang, setLang] = useState<LoginLang>(() => savedLang());
  const t = texts[lang];
  const langs = offeredLangs(brand);

  // The company's brand arrived (or changed): its default language, unless the person picked one it offers.
  useEffect(() => {
    setLang(savedLang(brand));
  }, [brand]);
  const [mode, setMode] = useState<Mode>("loading");
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [photoBroken, setPhotoBroken] = useState(false);
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [current, setCurrent] = useState("");
  const [repeat, setRepeat] = useState("");
  const signedInWith = useRef(""); // the one-time password just used: the new-password form does not ask it again

  const go = () => window.location.replace(nextPath());

  const describe = (err: unknown): string => {
    if (err instanceof ApiError) {
      if (err.code === "network") return t.lost;
      return t.codes[err.code] ?? (err.message || t.lost);
    }
    return t.lost;
  };

  useEffect(() => {
    document.documentElement.lang = lang;
    setPageTitle(mode === "change" ? t.changeTitle : mode === "denied" ? t.deniedTitle : t.signIn);
  }, [lang, mode, t, brand]);

  useEffect(() => {
    let live = true;
    getMe().then(
      (who) => {
        if (!live) return;
        setMe(who);
        if (denied) setMode("denied");
        else if (who.must_change_password) setMode("change");
        else go();
      },
      (err: unknown) => {
        if (!live) return;
        if (!(err instanceof ApiError) || err.status !== 401) setError(describe(err));
        setMode("signin");
      },
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, on arrival
  }, []);

  const chooseLang = (next: LoginLang) => {
    saveLang(next);
    setLang(next);
    setError(null);
  };

  async function signIn(e: FormEvent) {
    e.preventDefault();
    if (!login.trim() || !password) {
      setError(t.required);
      return;
    }
    setError(null);
    setBusy(true);
    try {
      await call<Me>(withLang("/api/auth/login", lang), { method: "POST", body: JSON.stringify({ login: login.trim(), password }) });
      const who = await getMe();
      setMe(who);
      if (who.must_change_password) {
        signedInWith.current = password;
        setPassword("");
        setRepeat("");
        setMode("change");
        setBusy(false);
        return;
      }
      go();
    } catch (err) {
      setError(describe(err));
      setPassword("");
      setBusy(false);
      document.getElementById("password")?.focus();
    }
  }

  async function choose(e: FormEvent) {
    e.preventDefault();
    if (password.length < 10) {
      setError(t.short);
      return;
    }
    if (password !== repeat) {
      setError(t.mismatch);
      return;
    }
    setError(null);
    setBusy(true);
    try {
      const csrf = me?.csrf ?? (await getMe()).csrf ?? "";
      await call(withLang("/api/auth/password", lang), {
        method: "POST",
        headers: { "X-CSRF-Token": csrf },
        body: JSON.stringify({ current: signedInWith.current || current, new: password }),
      });
      signedInWith.current = "";
      go();
    } catch (err) {
      setError(describe(err));
      setBusy(false);
    }
  }

  async function signOut() {
    setBusy(true);
    try {
      const csrf = me?.csrf ?? "";
      await call("/api/auth/logout", { method: "POST", headers: { "X-CSRF-Token": csrf }, body: "{}" });
    } catch {
      /* signed out already */
    }
    window.location.replace(`/login?next=${encodeURIComponent(denied ?? HOME)}`);
  }

  const banner = error ? (
    <div role="alert" className="flex items-start gap-3 rounded-control bg-danger-soft px-4 py-3 text-sm font-medium text-danger">
      <CircleAlert aria-hidden className="mt-0.5 size-[18px] shrink-0" />
      <p className="min-w-0 flex-1">{error}</p>
    </div>
  ) : null;

  const body = (): ReactNode => {
    switch (mode) {
      case "loading":
        return <div className="h-64 animate-pulse rounded-control bg-subtle" aria-busy="true" />;
      case "change":
        return (
          <>
            <Heading title={t.changeTitle} lead={t.changeLead} />
            {banner}
            <form key="change" onSubmit={choose} noValidate className="flex flex-col gap-5">
              {!signedInWith.current && (
                <TextField id="current" label={t.current} value={current} onValue={setCurrent} secret autoComplete="current-password" autoFocus />
              )}
              <TextField id="password" label={t.newPw} value={password} onValue={setPassword} secret autoComplete="new-password"
                         autoFocus={Boolean(signedInWith.current)} />
              <TextField id="repeat" label={t.repeat} value={repeat} onValue={setRepeat} secret autoComplete="new-password" hint={t.pwHint} />
              <Button type="submit" size="lg" fullWidth loading={busy} {...submitLook}>{busy ? t.working : t.save}</Button>
            </form>
          </>
        );
      case "denied":
        return (
          <>
            <Heading title={t.deniedTitle} lead={t.deniedLead} />
            {banner}
            {me?.name || me?.username ? <p className="text-sm font-medium text-ink-2">{fill(t.signedAs, { name: me.name || me.username || "" })}</p> : null}
            <div className="flex flex-col gap-3">
              {denied !== HOME && !denied?.startsWith(`${HOME}/`) && (
                <Button asChild size="lg" fullWidth>
                  <a href={HOME}>{t.toHr}</a>
                </Button>
              )}
              <Button type="button" variant="outline" size="lg" fullWidth onClick={signOut} disabled={busy}>{t.other}</Button>
            </div>
          </>
        );
      default:
        return (
          <>
            <Heading title={t.signIn} lead={t.signInLead} />
            {banner}
            {ssoRefused && !error ? <p role="status" className="text-sm font-medium text-ink-2">{t.ssoFailed}</p> : null}
            <form key="signin" onSubmit={signIn} noValidate className="flex flex-col gap-5">
              <TextField id="login" label={t.login} value={login} onValue={setLogin} autoComplete="username"
                         placeholder={t.loginPlaceholder} autoFocus />
              <TextField id="password" label={t.password} value={password} onValue={setPassword} secret autoComplete="current-password" />
              <Button type="submit" size="lg" fullWidth loading={busy} {...submitLook}>{busy ? t.working : t.submit}</Button>
            </form>
          </>
        );
    }
  };

  // With a brand photo the main button wears the company's colour (dark theme: the usual light button, it reads better).
  const submitLook = brand.photo
    ? { variant: "brand" as const, className: "text-[color:var(--brand-on)] dark:bg-primary dark:text-primary-fg dark:hover:bg-primary-hover" }
    : {};

  const header = (
    <div className="flex items-center gap-3">
      <LogoMark className="size-10 text-brand-nav" />
      <div className="min-w-0">
        <p className="truncate text-lg font-bold leading-6 tracking-[-0.02em]">{brand.name}</p>
        <p className="text-sm font-medium text-ink-2">{t.subtitle}</p>
      </div>
    </div>
  );

  const langSwitch = langs.length > 1 ? (
    <div role="radiogroup" aria-label={t.lang} className="flex h-[38px] rounded-full bg-subtle p-1">
      {langs.map((value) => (
        <button key={value} type="button" role="radio" aria-checked={lang === value} lang={value} onClick={() => chooseLang(value)}
                className={cn("h-[30px] rounded-full px-4 text-xs font-bold transition-colors duration-150",
                  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
                  lang === value ? "bg-surface text-ink shadow-[0_1px_2px_rgba(18,24,40,0.08)]" : "text-ink-3 hover:text-ink-2")}>
          {value === "uz" ? "Oʻzbekcha" : "Русский"}
        </button>
      ))}
    </div>
  ) : null;

  // The company has a photo (company.yaml brand.photo): the photo on the left (a strip on top on a phone), the form on
  // the right. A flat dark veil keeps the words on the photo readable; no gradients or glows.
  if (brand.photo && !photoBroken) {
    const company = brand.company || brand.name;
    return (
      <div className="flex min-h-dvh flex-col bg-app text-ink lg:flex-row" data-brand-photo="">
        <aside className="relative h-[200px] shrink-0 overflow-hidden bg-[#1c1c1c] sm:h-[260px] lg:h-auto lg:min-h-dvh lg:w-[54%]">
          <img src={PHOTO_URL} alt="" aria-hidden="true" onError={() => setPhotoBroken(true)}
               className="absolute inset-0 size-full object-cover" />
          <div aria-hidden="true" className="absolute inset-0 bg-[rgba(12,13,14,0.42)]" />
          <div className="absolute inset-x-0 bottom-0 hidden flex-col gap-5 p-12 text-white lg:flex">
            <LogoMark className="size-14 text-brand-nav" />
            <div className="flex flex-col gap-2">
              <p className="text-[34px] font-semibold uppercase leading-[1.15] tracking-[0.22em]">{company}</p>
              <p className="text-base font-medium text-white/80">{t.cabinet}</p>
            </div>
          </div>
        </aside>
        <div className="relative -mt-8 flex flex-1 flex-col rounded-t-[20px] bg-app px-4 lg:mt-0 lg:rounded-none lg:px-12">
          <main className="flex flex-1 items-start justify-center pb-8 pt-6 lg:items-center lg:py-10">
            <section aria-labelledby="auth-title" aria-busy={mode === "loading"}
                     className="flex w-full max-w-[420px] flex-col gap-6 rounded-[16px] border border-line bg-surface p-6 shadow-card sm:p-8">
              {header}
              {body()}
            </section>
          </main>
          <footer className="flex min-h-[38px] justify-center pb-8">{langSwitch}</footer>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-dvh flex-col bg-app px-4 text-ink">
      <main className="flex flex-1 items-center justify-center py-10">
        <section aria-labelledby="auth-title" aria-busy={mode === "loading"}
                 className="flex w-full max-w-[440px] flex-col gap-6 rounded-[16px] border border-line bg-surface p-6 shadow-card sm:p-8">
          {header}
          {body()}
        </section>
      </main>
      <footer className="flex min-h-[38px] justify-center pb-8">{langSwitch}</footer>
    </div>
  );
}

function Heading({ title, lead }: { title: string; lead: string }) {
  return (
    <div className="flex flex-col gap-1.5">
      <h1 id="auth-title" className="text-2xl font-bold tracking-[-0.02em]">{title}</h1>
      <p className="text-sm font-medium leading-6 text-ink-2">{lead}</p>
    </div>
  );
}

function TextField({ id, label, value, onValue, secret = false, hint, autoComplete, autoFocus, placeholder }: {
  id: string; label: string; value: string; onValue: (value: string) => void; secret?: boolean; hint?: string;
  autoComplete?: string; autoFocus?: boolean; placeholder?: string;
}) {
  const [shown, setShown] = useState(false);
  const lang = savedLang();
  const toggle = shown ? (lang === "ru" ? "Скрыть пароль" : "Parolni yashirish") : lang === "ru" ? "Показать пароль" : "Parolni koʻrsatish";
  return (
    <div className="flex flex-col gap-2.5">
      <label htmlFor={id} className="text-sm font-medium leading-5 text-ink">{label}</label>
      <div className={cn("flex h-[52px] w-full items-center gap-3 rounded-control border border-line bg-surface px-[18px] text-sm font-medium text-ink",
                         "transition-[border-color,box-shadow] duration-150 hover:border-line-strong focus-within:border-focus focus-within:shadow-focus")}>
        <input id={id} name={id} value={value} onChange={(e) => onValue(e.target.value)} type={secret && !shown ? "password" : "text"}
               autoComplete={autoComplete} autoFocus={autoFocus} placeholder={placeholder} autoCapitalize="none" spellCheck={false}
               maxLength={secret ? 256 : 254} aria-describedby={hint ? `${id}-hint` : undefined}
               className="h-full min-w-0 flex-1 bg-transparent font-medium outline-none placeholder:text-ink-3" />
        {secret ? (
          <button type="button" onClick={() => setShown((v) => !v)} aria-label={toggle} aria-pressed={shown}
                  className="-mr-1 grid size-8 place-items-center rounded-sm text-ink transition-colors duration-150 hover:bg-subtle">
            {shown ? <Eye className="size-5" /> : <EyeOff className="size-5" />}
          </button>
        ) : null}
      </div>
      {hint ? <p id={`${id}-hint`} className="text-xs font-medium text-ink-3">{hint}</p> : null}
    </div>
  );
}
