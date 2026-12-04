# The web pages (React)

The staff pages of a company's server — sign-in, the monitor, the test board, the setup page — written in React with
TypeScript and built with Vite (decisions/015, phase 4: one page at a time, each replacing its old page once it does
everything the old one did). Django serves them: `agentco/apps/pages` checks who may open a page, then sends its HTML
file; the page talks to the same JSON API as before (`/api/…`).

Only these sources are in git. The pages are built where the platform runs: `./install.sh` builds them (Node 22+ on that
server; the platform's code runs on our servers, the company's data stays on theirs: docs/two-servers.md), every deploy
runs `make pages`, and `agentco/apps/pages/static/app/` is git-ignored, like any React project's `dist/`. Its file names
carry a hash of their content, so browsers keep them until a new build.

## Working on a page

```bash
cd frontend
npm ci                 # once, and after package-lock.json changes
npm run dev            # http://127.0.0.1:5173/static/app/login.html — /api goes to ./bin/agentco ui on :8200
npm test               # the pages' own tests (Vitest, jsdom, Testing Library)
npm run build          # type-check, then build into ../agentco/apps/pages/static/app (git-ignored)
```

From the repository root: `make pages` (install exactly the locked packages, then build), `make pages-test`,
`make pages-dev`. `make test` and `make pr-check` build first; `tests/test_frontend.py` fails when a source changed
without a build (`build.json` holds a fingerprint of the sources), when a page loads anything from elsewhere or has an
inline script or style, and checks how Django serves them.

## Where things are

| Path | What |
|---|---|
| `<page>.html` | a page's HTML: one `#root` and its entry script (`login.html` → `src/pages/login/main.tsx`). The pages: `login` (/login), `monitor` (/), `board` (/board), `setup` (/setup) |
| `src/pages/<page>/` | the page: `main.tsx` (mounts it), the component, `texts.ts` (every word in English and Uzbek), its CSS, its tests |
| `src/pages/monitor/` | the monitor: `MonitorPage.tsx` (the frame: nav, bar, route, stream, KPIs, dialogs, keyboard), `context.ts` (what every view reads: `useMonitor()`), `Nav.tsx` + `NavDepartments.tsx` (the sidebar: Overview, Needs attention, the departments and their AI staff, Manage), `org.ts` (departments, their AI staff and their numbers for the range), `route.ts`, `feed.ts` (the Live list as a pure reducer), `format.ts` (dates on the company's clock, numbers, names and colours), `Rich.tsx`, `bits.tsx`, `Modal.tsx`; one folder per view (`live/`, `detail/`, `people/`, `insights/`, `costs/`, `botusers/`, `groups/`, `staff/`, `departments/`, `accounts/`, `connections/`, `sheets/`, `knowledge/`), a view's words beyond `texts.ts` in its `moreTexts.ts`; a department's own pages (`panels.ts`): `marketing/` (Marketing → Analytics and Connections: the brands and their readiness) and `seller/` (Marketing → Messages: the seller desk); `ListTable.tsx` + `lists.css` (a long list: found, sorted, taken away as Excel); `monitor.css` is the old page's stylesheet |
| `src/lib/api.ts` | talking to the server as the person signed in: the session cookie, the CSRF value on every change, the one-time key (`#t=…`, kept for this tab, sent as a header), `?lang=` for refusals in the page's language |
| `src/lib/i18n.ts`, `theme.ts`, `navigate.ts`, `storage.ts` | the language (`agentco-lang`), light/dark (`agentco-theme`), leaving the page (`nextPath`: never another site), what the browser remembers |
| `src/components/` | what pages share: `Icon`, `TextField`, `PasswordField`, `Linkify` (a server's text with its links, never HTML) |
| `src/styles/base.css`, `chrome.css` | the tokens (colours, light and dark), buttons, fields, banners — the same look as the old pages; the working pages' header, pills and cards |
| `src/styles/motion.css`, `src/components/CountUp.tsx` | motion every page shares (docs/design.md): parts arrive one after another (`--d`), bars grow, lines draw, numbers count up, a wrong password shakes the form; CSS and SVG only, none of it with "reduce motion" |
| `src/test/` | the tests' setup, `fakeServer` (answers by path, keeps what each request sent), `FakeEventSource` (a test sends a page's stream its events, or breaks it) and `monitor.tsx` (`renderMonitor`: the real monitor against a pretend server) |
| `tools/stamp.ts` | writes `build.json` (the sources' fingerprint) next to the built pages |

## Rules the pages keep

- **The CSP is `'self'`.** No inline script, style or event handler in the HTML, no CDN, no `eval`. React's `style={…}`
  is set through the DOM and allowed, but prefer a class or a custom property in the CSS.
- **Every word in English and Uzbek** (`texts.ts` per page; the Uzbek object has the type of the English one, so a
  missing translation does not compile). The server's refusals arrive already translated (`?lang=`).
- **Every page works on a phone** (360px and up; the dashboard also opens inside our phone app). Nothing widens the
  page sideways: a long row wraps, a strip of tabs or a segmented choice swipes inside itself, a table either scrolls
  inside its card (`.scroll-x`) or becomes one card per row (`table.phone-cards`, each cell with a `data-label`).
  Fields are 16px on a phone (smaller ones make iPhones zoom), and the frame keeps clear of the notch and the home bar
  (`env(safe-area-inset-*)`). Check a new page at 360px before it ships.
- **The server decides.** A page shows what the API returns and sends changes with the CSRF value; who may see or do
  anything is checked in Django (`@requires(…)`), never only in a page.
- **A new page**: add `<page>.html` and `src/pages/<page>/`, list it in `vite.config.ts` (`rolldownOptions.input`),
  point its Django view at `app/<page>.html` (`agentco/apps/pages/views/pages.py`), build, commit.
