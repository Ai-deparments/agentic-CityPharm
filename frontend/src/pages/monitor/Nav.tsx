/* An account limited to some departments (me.departments) reads instead a department's panel: the logo, the company
   and "<department> panel" on top, then its departments' own pages as the whole menu (NavDepartments flat) — no
   Conversations, Needs attention, AI staff or the whole company's views.
   The left menu (monitor.html .nav), as the business owner reads the company: the Overview (Live for the whole
   company, with the work in progress), "Needs attention", then every department with its questions in the range —
   each opens its page and unfolds its own pages, its panels (NavDepartments) — then "AI staff", the company's
   structure folded away, each department unfolding its AI staff, who have a page each (NavAgents) — and "Manage", one group that
   folds away every other view this person may open (People, Bot users, Groups, Roles, Staff, Insights, Costs, Structure, Accounts
   and the company's data), with a dot when something in it needs attention. Below: the test board and the setup
   page, who is signed in (their menu: change password, sign out), language and theme. On a narrow window it is a
   drawer (MonitorPage: .nav-open). What is unfolded is remembered by this browser, quietly (lib/storage). */
import { Fragment, useEffect, useRef, useState, type Dispatch, type ReactNode, type SetStateAction } from "react";
import { Icon, type IconName } from "../../components/Icon";
import { postJson } from "../../lib/api";
import { fill, type Lang } from "../../lib/i18n";
import { navigate } from "../../lib/navigate";
import { recall, remember } from "../../lib/storage";
import { useTheme } from "../../lib/theme";
import { PersonAvatar } from "./bits";
import { BRAND_NAME, LOGO, LOGO_ON_BRAND } from "./brand";
import { HR_SECTIONS } from "./hr/HrView";
import { useMonitor } from "./context";
import { DialogForm, InputRow } from "./Modal";
import { NavAgents, NavDepartments } from "./NavDepartments";
import { KAMERA_VIEWS, MANAGE_VIEWS, TAMINOT_VIEWS, VIEW_ICONS, viewName, type View } from "./route";
import type { MonitorTexts } from "./texts";

/** This browser's choice for the Manage group: "open" or "closed" (closed until it chooses). */
export const MANAGE_KEY = "agentco-nav-manage";
/** The department groups this browser keeps unfolded (Taʼminot, HR, Kamera): a JSON list of their ids. */
export const GROUPS_KEY = "agentco-nav-groups";

const openGroups = (): string[] => {
  try { const v = JSON.parse(recall(GROUPS_KEY) ?? "[]"); return Array.isArray(v) ? v.map(String) : []; } catch { return []; }
};

/** A department's group of pages in the menu: closed until opened (the browser remembers which are open), open by
 *  itself while one of its pages is shown; it unfolds smoothly, its arrow turning. */
function NavGroup({ id, icon, label, here, children }: { id: string; icon: IconName; label: string; here: boolean; children: ReactNode }) {
  const [open, setOpen] = useState(() => here || openGroups().includes(id));
  const [wasHere, setWasHere] = useState(here);
  if (here !== wasHere) {                                  // one of its pages shown (a link, Back, the address): open
    setWasHere(here);
    if (here && !open) setOpen(true);
  }
  const toggle = () => {
    const next = !open;
    setOpen(next);
    const rest = openGroups().filter((g) => g !== id);
    remember(GROUPS_KEY, JSON.stringify(next ? [...rest, id] : rest));
  };
  return (
    <div className={open ? "nav-grp open" : "nav-grp"} data-group={id}>
      <button type="button" className="nav-head nav-grp-head" id={`nav-${id}-btn`} aria-expanded={open} aria-controls={`nav-${id}`} onClick={toggle}>
        <Icon name={icon} />
        <span className="txt">{label}</span>
        <Icon name="down" className="i sm chev" />
      </button>
      <div className="nav-grp-body" inert={!open || undefined}>
        <div className="nav-group nav-sub" id={`nav-${id}`}>{children}</div>
      </div>
    </div>
  );
}

interface Props {
  working: number;
  waiting: number;                                        // people waiting at the bots (Bot users)
  groups: number;                                         // groups waiting for approval (Groups)
  conn: number;
  lang: Lang;
  onLang: () => void;
  menuOpen: boolean;
  setMenuOpen: Dispatch<SetStateAction<boolean>>;
}

export function Nav({ working, waiting, groups, conn, onLang, menuOpen, setMenuOpen }: Props) {
  const { t, f, meta, me, can, route, stats, lang } = useMonitor();
  const theme = useTheme();
  const { status, dept, agent } = route.filters;
  const onLive = route.view === "live";
  const scoped = Boolean(dept || agent);                  // a department's or an agent's page: theirs is highlighted
  const link = (view: View, count?: { n: number; cls?: string; text?: string }) => {
    const on = route.view === view && !status;
    return (
      <a href={`#${view}`} data-view={view} className={on ? "on" : undefined} aria-current={on ? "page" : undefined}>
        <Icon name={VIEW_ICONS[view]} />
        <span>{viewName(t, view)}</span>
        {count && <span className={["count", count.n ? count.cls : ""].filter(Boolean).join(" ")}>{count.n ? count.text ?? String(count.n) : ""}</span>}
      </a>
    );
  };
  const watch = (s: "flagged" | "refused" | "failed", icon: IconName, n: number | undefined, hot: boolean) => {
    const on = onLive && status === s && !scoped;
    return (
      <a href={`#live?status=${s}`} data-status={s} className={on ? "on" : undefined} aria-current={on ? "page" : undefined}>
        <Icon name={icon} />
        <span>{t[s]}</span>
        <span className={hot && n ? "count hot" : "count"}>{n ? f.num(n) : ""}</span>
      </a>
    );
  };
  const overview = onLive && !status && !scoped;
  const settings = can("settings.view");
  const conversations = can("monitor.view");          // the owner's business page alone: no conversations
  const limited = Boolean(me?.departments);           // a department's panel: none of the whole company's views
  const wide = conversations && !limited;
  const panelOf = (meta?.departments ?? []).filter((d) => me?.departments?.includes(d.id)).map((d) => d.name).join(" · ");
  const knowledge = can("company.edit");
  const people = can("people.manage");
  const local = !(me && me.local === false);
  const managing = wide || people || can("staff.view") || settings || can("users.manage") || knowledge;   // else no Manage

  /* ------------------------------------------------------------ Manage: closed until opened; opens on its own views */
  const [manageOpen, setManageOpen] = useState(() => recall(MANAGE_KEY) === "open");
  const [seenView, setSeenView] = useState<View | null>(null);
  if (seenView !== route.view) {                           // one of its views shown (a link, Back, the address): open
    setSeenView(route.view);
    if (MANAGE_VIEWS.includes(route.view) && !manageOpen) setManageOpen(true);
  }
  const toggleManage = () => {
    const next = !manageOpen;
    setManageOpen(next);
    remember(MANAGE_KEY, next ? "open" : "closed");
  };
  const attention = (settings && conn > 0) || (people && (waiting > 0 || groups > 0));

  /* ------------------------------------------------------------ the page shown stays in sight in a long menu */
  const body = useRef<HTMLDivElement>(null);
  useEffect(() => {                                        // only the menu's own box moves: never the page
    const box = body.current;
    const here = box?.querySelector<HTMLElement>('a[aria-current="page"]');
    if (!box || !here) return;
    const b = box.getBoundingClientRect();
    const r = here.getBoundingClientRect();
    if (r.top < b.top) box.scrollTop -= b.top - r.top + 8;
    else if (r.bottom > b.bottom) box.scrollTop += r.bottom - b.bottom + 8;
  }, [route.view, status, dept, agent, manageOpen]);

  return (
    <aside className="nav" id="nav" aria-label={t.navLabel}>
      <div className="brand">
        {LOGO_ON_BRAND ? (
          <div>
            <img className="brand-logo" src={LOGO_ON_BRAND} alt={meta?.company || BRAND_NAME} />
            <b id="company" className="sr">{meta?.company || BRAND_NAME}</b>
            <small>{limited && panelOf ? fill(t.deptPanel, { d: panelOf }) : t.subtitle}</small>
          </div>
        ) : (
          <>
            <span className={LOGO ? "mark logo" : "mark"}>{LOGO ? <img src={LOGO} alt="" /> : <Icon name="live" />}</span>
            <div>
              <b id="company">{meta?.company || BRAND_NAME}</b>
              <small>{limited && panelOf ? fill(t.deptPanel, { d: panelOf }) : t.subtitle}</small>
            </div>
          </>
        )}
      </div>
      <div className="nav-body" ref={body}>
        <div className="nav-group">
          {!limited && can("business.view") && (
            <a href="#bosh" data-view="bosh" className={route.view === "bosh" ? "on" : undefined}
               aria-current={route.view === "bosh" ? "page" : undefined}>
              <Icon name="grid" />
              <span>{t.bosh}</span>
            </a>
          )}
          {wide && (
            <a href="#live" data-view="live" className={overview ? "on" : undefined} aria-current={overview ? "page" : undefined}>
              <Icon name="live" />
              <span>{t.overview}</span>
              <span className={working ? "count live" : "count"}>{working ? String(working) : ""}</span>
            </a>
          )}
        </div>
        {!limited && can("business.view") && (
          <NavGroup id="taminot" icon="table" label={t.tmGroup} here={TAMINOT_VIEWS.includes(route.view)}>
            {TAMINOT_VIEWS.map((v) => <Fragment key={v}>{link(v)}</Fragment>)}
          </NavGroup>
        )}
        {!limited && can("staff.view") && (
          <NavGroup id="hr" icon="people" label={t.hrGroup} here={route.view === "hr"}>
              {HR_SECTIONS.map((s) => {
                const on = route.view === "hr" && (route.filters.page || "/") === s.to;
                return (
                  <a key={s.to} href={`#hr?page=${encodeURIComponent(s.to)}`} className={on ? "on" : undefined} aria-current={on ? "page" : undefined}>
                    <Icon name={s.icon} />
                    <span>{s.label[lang === "uz" ? "uz" : "en"]}</span>
                  </a>
                );
              })}
          </NavGroup>
        )}
        {!limited && can("business.view") && (
          <NavGroup id="kamera" icon="camera" label={t.kamGroup} here={KAMERA_VIEWS.includes(route.view)}>
            {KAMERA_VIEWS.map((v) => <Fragment key={v}>{link(v)}</Fragment>)}
          </NavGroup>
        )}
        {wide && (
          <>
            <div className="nav-label">{t.watch}</div>
            <div className="nav-group">
              {watch("flagged", "flag", stats?.flagged, true)}
              {watch("refused", "ban", stats?.refused, false)}
              {watch("failed", "alert", stats?.failed, false)}
            </div>
          </>
        )}
        <NavDepartments flat={limited} />
        {wide && <NavAgents />}
        {managing && <div className="nav-fold">
          <button type="button" className="nav-head" id="nav-manage-btn" aria-expanded={manageOpen} aria-controls="nav-manage"
                  onClick={toggleManage}>
            <Icon name="grid" />
            <span className="txt">{t.manage}</span>{" "}
            {attention && <span className="attn" title={t.manageAttention}><span className="sr">{t.manageAttention}</span></span>}
            <Icon name="down" className="i sm chev" />
          </button>
          <div className="nav-group nav-sub" id="nav-manage" hidden={!manageOpen}>
            {wide && can("business.view") && link("home")}
            {wide && link("people")}
            {people && link("botusers", { n: waiting, text: f.num(waiting) })}
            {people && link("groups", { n: groups, text: f.num(groups) })}
            {people && link("roles")}
            {can("staff.view") && link("staff")}
            {wide && link("insights")}
            {wide && link("costs")}
            {settings && link("departments")}
            {can("users.manage") && link("accounts")}
            {(settings || knowledge) && <div className="nav-label sub">{t.dataGroup}</div>}
            {settings && link("connections", { n: conn, cls: "hot" })}
            {settings && link("sheets")}
            {knowledge && link("knowledge")}
          </div>
        </div>}
      </div>
      <div className="nav-foot">
        {can("agents.ask") && <a href="/board" id="nav-board"><Icon name="board" /><span>{t.board}</span></a>}
        {settings && local && <a href="/setup" id="nav-setup"><Icon name="setup" /><span>{t.setup}</span></a>}
        <MeCard open={menuOpen} setOpen={setMenuOpen} />
        <div className="prefs">
          <button className="chip-btn" id="lang" type="button" onClick={onLang}>{t.lang}</button>
          <button className="chip-btn" id="theme" type="button" aria-label={t.themeLabel} title={t.themeLabel} onClick={theme.cycle}>
            <Icon name={theme.dark ? "sun" : "moon"} />
          </button>
        </div>
      </div>
    </aside>
  );
}

/** Who is signed in; their menu opens above it. The one-time key's holder has no account: a reminder instead. */
function MeCard({ open, setOpen }: { open: boolean; setOpen: Dispatch<SetStateAction<boolean>> }) {
  const { t, me, openModal } = useMonitor();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {                                        // a click anywhere else closes it (and still does its job)
    if (!open) return;
    const away = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("click", away, true);
    return () => document.removeEventListener("click", away, true);
  }, [open, setOpen]);
  if (!me) return <div className="me" id="me" />;
  if (me.realm === "operator") {
    return (
      <div className="me" id="me">
        <div className="me-btn">
          <Icon name="shield" />
          <span className="who"><b>{t.noAccount}</b><small>{t.makeOwner}</small></span>
        </div>
      </div>
    );
  }
  const name = me.name || me.username || "";
  const roleNames = t.roleNames as Record<string, string>;
  const roles = me.roles.map((r) => roleNames[r] || r).join(", ");
  return (
    <div className="me" id="me" ref={box}>
      <button type="button" className="me-btn" id="me-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        <PersonAvatar person={{ name }} size="sm" />
        <span className="who"><b>{name}</b><small>{roles || me.username}</small></span>
        <Icon name="up" className="i sm" />
      </button>
      {open && (
        <div className="menu" role="menu">
          <button type="button" role="menuitem" onClick={() => { setOpen(false); openModal(<PasswordDialog t={t} />); }}>
            <Icon name="shield" className="i sm" />{t.changePassword}
          </button>
          <div className="sep" />
          <button type="button" role="menuitem" className="danger" onClick={() => { setOpen(false); void signOut(); }}>
            <Icon name="close" className="i sm" />{t.signOut}
          </button>
        </div>
      )}
    </div>
  );
}

async function signOut(): Promise<void> {
  try {
    await postJson("/api/auth/logout", {});
  } catch {
    /* signed out already */
  }
  navigate.to("/login");
}

function PasswordDialog({ t }: { t: MonitorTexts }) {
  const { lang, server, closeModal, toast } = useMonitor();
  return (
    <>
      <h3>{t.pwTitle}</h3>
      <p className="lead">{t.pwLead}</p>
      <DialogForm go={t.save2} onSubmit={async (form) => {
        const v = (id: string) => (form.querySelector(`#${id}`) as HTMLInputElement).value;
        if (v("pw-new") !== v("pw-repeat")) throw new Error(t.pwMismatch);
        await server.post("/api/auth/password", { current: v("pw-current"), new: v("pw-new") }, lang);
        closeModal();
        toast(t.pwSaved);
      }}>
        <InputRow id="pw-current" label={t.pwCurrent} type="password" autoComplete="current-password" required />
        <InputRow id="pw-new" label={t.pwNew} type="password" autoComplete="new-password" required minLength={10} />
        <InputRow id="pw-repeat" label={t.pwRepeat} type="password" autoComplete="new-password" required minLength={10} />
        <small className="hint">{t.pwHint}</small>
      </DialogForm>
    </>
  );
}
