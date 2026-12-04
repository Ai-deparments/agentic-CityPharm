# The reserve from job sites (recruitment/zaxira)

The owner's order of 04.12.2026: gather resumes from job sites into the reserve, keep separate «Zaxira uchun»
vacancies, and send HR the best five new people in the HR bot every day at 18:00, with «Soʻrov oʻtkazish».

The code is the source of truth. Where this page and the code disagree, believe the code:
`hrapp/apps/hr/recruitment/zaxira/`, `zaxira_models.py`, `tests/hr/test_zaxira.py`.

## What it does

1. **Two kinds of vacancies.** «Ochiq vakansiyalar» are the open jobs, as before. «Zaxira uchun» is new
   (`ReserveProfile`): position, city or district, experience, pay range, keywords and must-haves. HR adds, edits and
   switches them off at Ishga qabul qilish → Zaxira saytlardan. Every view is a full page, not a modal.
2. **Sources.** Each source is an adapter (`zaxira/sites/`) with its own switch, and every switch starts off.
   - Sources: hh.uz (official API), uzjobs.uz (public pages), olx.uz (public pages, see below), public Telegram
     channels from HR's list, and «Zaxiraga qoʻshish» (HR adds a resume by hand).
   - What is kept: name as shown, city or district, experience, positions, skills, wished pay, resume date and link.
     Phone and Telegram are kept only when the resume shows them openly.
   - Never kept: birth date, sex, family, address, photo, e-mail, passport, JShShIR or card numbers
     (`privacy.without_protected_facts` and `collect.no_ids`).
   - Retention: `RecruitingSettings.reserve_days` (default 180) sets `retain_until`, and `records.purge_expired`
     deletes cards past it.
3. **One person, one record.** `dedupe.find` matches, in this order:
   - the same resume seen again;
   - the card's external reference;
   - the phone (last 9 digits);
   - the Telegram username;
   - the name (≥ 2 words, any order) plus the same city plus the same kind of work.

   Each sighting stays in `ResumeSighting`.
4. **Score** (`score.fit`). Plain rules in code; a model is never asked.

   | Rule | Points |
   |---|---|
   | Role named in the headline | 40 |
   | Role named only elsewhere | 25 |
   | Same city | 15 |
   | Same district | +5 |
   | Experience in the asked range | up to 15 |
   | Pay within the range | 10 |
   | Keywords | up to 15 |

   - A missing must-have, another role, or another city means "does not fit".
   - The "why" is built from the same rules, in uz and ru.
   - The text of a pasted or Telegram resume is read by rules (`matn.parse`); nothing is invented.
5. **Digest** (`digest.tick`, an hr-desk minute schedule).
   - When: once a company day at `digest_at` (18:00), only while `digest_on` is on.
   - Who: `digest_size` people (5) scoring at least `digest_min_score` (40). It covers «Zaxira uchun» and the open
     vacancies, and only people never offered before (or offered with «Keyingisi» more than 14 days ago).
   - To whom: every HR person who may decide (`taklif.recipients`).
   - Each person's message: who they are, experience, source, why they fit, and the link.
   - «✅ Soʻrov oʻtkazish» puts the person in the recruiter's queue. This is the same path as «unga yoz va suhbat
     oʻtkaz»: `outreach.draft` + `send_now`.
     - Phone only: the Telegram lookup runs first (`topish.ask`), and the recruiter writes once the person is found.
     - Nothing goes to anyone until HR presses the button.
   - «➡️ Keyingisi» and «✖️ Kerak emas» show the next person in that message's place.
   - After the interview the result reaches HR through the usual `taklif` path; its format is unchanged.
6. **Collecting.**
   - Runs in its own thread (`runner.reserve_loop`) every 30 minutes, at most 60 new people a run.
   - Telegram channels are read in the recruiter account's thread (`telegram.tick`), because the account allows one
     connection.

## Sites: checked 04.12.2026

| Site | API | robots.txt | Terms | Resumes without login | Decision |
|---|---|---|---|---|---|
| hh.uz | Yes; resume search is paid employer access (anonymous `GET /resumes` → 403) | `Disallow: /resume?*`, `*?*` | 8.8: scripts and robots may not collect data | Yes, without name or contacts | **API only** (adapter `hh`). Without paid access nothing is taken. Pages are not read |
| uzjobs.uz | No | Only `/print-*` | Nothing on reading by program; don't overload the server | Open list (name, link) and resume pages | **Built** (`uzjobs`): open list plus pages of fitting resumes, slowly |
| olx.uz | Partner API for ads only | First search page allowed; `?page=`, `search[`, `/i2/`, contacts disallowed | 2.3: any aggregation of the site's data is forbidden | No resume section; seekers post ordinary ads in «Rabota» | **Built at the owner's word, off by default**, with a warning on the page. See the live check |
| ishbor.uz | No | Allows | No scraping clause | No public resumes | No source: post the vacancy there and get applications |
| ish.uz | No | `/seeker/` disallowed | — | Behind login | No: needs official employer access |
| my.mehnat.uz | Not found | `Disallow: /` | — | Behind OneID | No: formal request to the Ministry or UZINFOCOM |
| resume.uz | Open JSON hands out full contacts (looks like a leak) | — | No terms page | — | No: contact them, and tell them about the leak |
| layboard.com | No | `/rezume/*` allowed | No clause | Yes; contacts paid | Allowed but not built: people seeking work abroad, no city, pay in dollars. About an hour if wanted |
| vakansiya.uz, rabota.uz, worki.uz, jobs.uz, ishtop.uz and others | — | — | — | Don't respond | — |

The page lists the sites that are not read, with the reason and the lawful way (`registry.NOT_ALLOWED`).

## Rules for reading pages (`sites/base.py`)

- robots.txt is read by RFC 9309, with `*` and `$` wildcards. A disallowed path is never requested.
- A random pause of 5–15 s between requests, a cap per company day, and working hours only (9–19).
  - HR's limit per source cannot exceed the source's hard cap.
  - The OLX default is 100.
- An honest User-Agent: `hrapp-reserve/1.0; public resumes, slow`. No login, no stealth, no changes to the browser
  fingerprint.
- A captcha, 403 or 429 stops the source until tomorrow (`paused_until`). The page then shows «Sayt cheklov qoʻydi —
  ertaga yana urinib koʻraman / Сайт ограничил доступ — попробую завтра». Nothing tries to get around it.
- **Proxy:** `HR_RESERVE_PROXY_URL` in the company env file (http/https/socks5). It must be the company's own single
  fixed address, such as `ssh -D` or tinyproxy on its own server. A list or rotation of addresses is refused.
  - socks5 needs `httpx[socks]` installed on the server. Without it the source stops and says so.
  - The page shows whether a proxy is set; HR cannot change it.
- Playwright is not used: every site built reads as plain HTML or JSON.

## Live check (04.12.2026, about 14:20 Tashkent)

Each check ran through the adapter's own reader with its pauses. Nothing was stored; only counts were printed.

- **uzjobs.uz:** 4 requests in 29 s, stopped by the cap (robots.txt, list page 1, two resume pages). 2 resumes were
  read: position, city, positions, skills, date and an open phone each, experience for one.
- **olx.uz:** 3 requests in total. The search «ищу работу» in Tashkent returned 51 ads, all of them companies' ads, so
  0 seekers. In practice OLX gives almost nothing.
- **hh.uz:** not run live. Without paid employer access the API answers 403, and the adapter stops with «no paid access».
- **Telegram:** not run live. Reading uses the recruiter account's session; opening it from a second place would
  break the live recruiter (AUTH_KEY_DUPLICATED). It is tested on a fake account.

## «Zaxiraga qoʻshish»

A full page at `/recruitment/zaxira/add`.

1. HR pastes the link and the text.
2. Rules read it into a preview.
3. HR checks or corrects the preview and saves it.

The server never fetches the link itself. A bookmarklet («➕ Zaxiraga», dragged to the bookmarks bar) opens this page
with the current page's address and the selected text already filled in.
