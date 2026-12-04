# The design system

How every web page of the platform looks and moves: the monitor and its views, the sign-in page, the setup page, the
test board, and any department's page added later. One system for every company, so a new page looks finished the day
it is written. The code is `frontend/src/styles/tokens.css` (the values), `styles/motion.css` (the motion),
`styles/base.css` (buttons, fields, banners), `components/CountUp.tsx`, and the shared classes in
`pages/monitor/monitor.css`.

## Principles

- **Calm surfaces, one accent, colour only where it means something**: a status, a department, a person, a series.
- **Numbers are the heroes.** A page about a business leads with its few numbers, big and in the display face, and
  they count up when they arrive.
- **Things arrive, they do not appear.** Blocks rise in one after another, bars grow from their base, lines draw
  themselves. The motion is quick (under a second), eased out, and never in the way.
- **Nothing on a page is decoration only.** A chart answers a question; when one number answers it, show the number.
- **Light and dark are both designed.** Every colour has its dark value, chosen and checked, not inverted.

## Tokens (`styles/tokens.css`)

A page never writes a hex for one of these roles. It uses the token, so light and dark, and any later change, follow.

| Role | Tokens | Use |
|---|---|---|
| Surfaces | `--bg` page · `--nav` menu · `--panel` card · `--raised` over a card · `--sunk` inset | backgrounds |
| Text | `--ink` primary · `--ink-2` secondary · `--muted` labels, axes · `--faint` placeholders only | never a series colour for text |
| Lines | `--line` card edge · `--line-2` quiet divider · `--line-strong` a control's edge | 1px |
| Accent | `--accent` fill · `--on-accent` text on that fill · `--accent-ink` the accent as text · `--accent-soft` wash · `--accent-ring` focus | one blue (#2563eb light, #6f94ff dark) |
| Status | `--ok` · `--warn` · `--bad` · `--info`, each with `-soft` | always with a word or an icon, never colour alone; never a series |
| Series | `--series-1` … `--series-8` | categories in a chart, in this order, never cycled |
| Chart chrome | `--grid` hairlines · `--axis` baseline | recessive |
| Depth | `--shadow-1` resting · `--shadow-2` hover, raised · `--shadow-3` dialogs | |
| Shape | `--r-lg` 16 cards · `--r` 12 · `--r-sm` 8 controls | |
| Motion | `--ease` | `cubic-bezier(.16, 1, .3, 1)` |

Contrast, measured (WCAG): body text ≥ 7:1, `--muted` ≥ 4.9:1 on `--panel` in both modes, `--on-accent` on `--accent`
5.2:1 light and 6.6:1 dark, `--accent` as text 5.2:1 light and 6.1:1 dark. In dark mode the accent is light and the
text on it is dark: one colour cannot be both a fill under white text and readable text on a dark card.

The series order is the colour-blind-safety mechanism, not taste: it was checked on our own surfaces (`#ffffff` light,
`#131a25` dark) with the six-check validator (lightness band, chroma floor, colour-blind separation of neighbours,
normal-vision floor, contrast). In light mode slots 3, 4 and 5 are below 3:1 against the card, so a chart using them
shows its values on hover and in a table or labels. A ninth category is never a new colour: it folds into "Other".
Scatter-like charts (every pair on screen at once) take three series at most.

## Type

| Face | Token | For |
|---|---|---|
| Geist | `--font-sans` | the interface: text, labels, tables, buttons (14px base) |
| Newsreader | `--font-display` | a page's title in the bar (22px), the big numbers of tiles and cards (31–38px), the sign-in headings |
| Geist Mono | `--font-mono` | codes, ids, keys, commands |

All three are SIL OFL 1.1, installed from npm (`@fontsource-variable/*`, exact versions) and built into the pages:
no CDN, the CSP stays `'self'`. Only the subsets a page needs are downloaded (Latin, Latin Extended for Uzbek,
Cyrillic for names written in it). Numbers that line up (tables, tiles, axes) are tabular.

## Motion (`styles/motion.css`, the motion rules at the end of `monitor.css`)

| What | How | Where |
|---|---|---|
| A view is shown | its blocks rise in, 70 ms apart | every view but Conversations, whose list moves on its own |
| Number tiles | scale in one after another; lift 1px on hover | `.kpis > .kpi` |
| A big number | counts up from 0 (or its last value) in 0.9 s, its format kept | `<CountUp text={…} />` |
| Table rows | slide in from the left, 26 ms apart, the first 16 | `.table tbody > tr` |
| Bars | grow from the baseline, one after another | `.chart .bar`, or `.mo-bar` with `vars({ d })` |
| Horizontal bars | grow from the left | `.hbar .track i`, `.mo-hbar` |
| Lines | draw themselves (`pathLength="1"`) | `.mo-draw`, sparklines |
| A hovered chart | every bar but the one under the pointer dims; the page's tooltip (`data-tip`) says the value | `.chart` |
| A wrong password | the form shakes | `.mo-shake-a` / `.mo-shake-b`, alternated |
| Sign-in | the company at work: lines draw to the departments, they light up, questions and answers travel | `pages/login/CompanyArt.tsx` |

`--d` is an element's place in its group (set by `vars({ d })` or the `nth-child` rules), registered as not inherited.
Everything stops for people whose system asks for less motion (`prefers-reduced-motion`), and in tests (no
`matchMedia`): there the final state is shown at once. Motion never delays reading: nothing waits more than about
half a second to start.

## Building a page

- A department's own page (its team's dashboard, its tools) lives under the department in the menu: add the view to
  `pages/monitor/panels.ts` by the department's id. The menu's Departments show each department and unfold its pages;
  the AI staff are one folded group below (the company's structure). For an account limited to that department
  (docs/web-access.md → Departments) those pages are the whole menu, under the department's own page, and their
  permission goes in `agentco/apps/accounts/permissions.py` `DEPARTMENT_PAGES` (else such an account loses it).
- The company's logo at the top of the menu is a client project's: its file imported and exported as `LOGO` in
  `pages/monitor/brand.ts` (the platform has none; the mark shows).
- Lead with a `page-lead` sentence (what the page shows), then the controls in one `toolbar` row, then the numbers
  (`.kpis` of `.kpi`: `.label`, `.value` with `CountUp`, `.sub`), then the panels (`.panel` with `.panel-head h3`).
- A chart: own SVG, no library; one series uses `--accent`, several use `--series-1…` in order; hairline `--grid`,
  `--axis` baseline; a `data-tip` on each mark (bigger than the mark) for the tooltip; bars get `.bar`.
- A table: `.table`, numbers right-aligned (`.r`), at most a few hundred rows (the server narrows).
- Colour that means a department or a person comes from the company (`--c`), lightened in dark mode by `--lift`.
- Every text in English and Uzbek; no inline style attributes (CSP): colours, widths and places go in as custom
  properties (`vars({ c, w, d })`).
- Check it in both themes and with "reduce motion" on before calling it done.
