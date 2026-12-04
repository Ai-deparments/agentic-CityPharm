# Instagram planner: ready videos on each brand's account at a set time, without the kernel

Date: 2026-11-06 · Status: approved by the user (package only, no kernel, no public link) · Branch:
`marketing-seller-video` (the user's own branch; PR #3 is open on it)

## Why

Tiniq runs six Instagram accounts (META_BRANDS: bahor, zarin, nafiss, sadaf, ufq, soflab). The team films
ready videos and wants: send the video, say "sadaf, tomorrow 19:00, story", and it appears then on that account,
from one place, with the targetologist writing the caption when asked. Today nothing publishes later
(`social:publish_post` publishes at once, only from a public https link) and Instagram's API has no scheduling.

## What was found (2026-11-05/06, real keys, read-only unless said)

- The targetologist's numbers match Meta exactly (ads_report, account_stats, account_days, post_stats).
- Each brand's own token (`IG_TOKEN_*`) is an Instagram-login token (`IGAA…`): publish ✅ (quota 100/day), but a
  file upload is refused: `upload_type=resumable` → "The parameter video_url is required" (tested on Bahor for
  STORIES and REELS; nothing created).
- `META_SYSTEM_USER_TOKEN` is a Facebook token (`EAA…`, user "Khasan Draden", ~60 days, expires ≈ 2027-01-05), sees
  five brands' pages (not Ufq), lacks `instagram_content_publish` and `pages_manage_posts`; Meta says both need App
  Review for the app "Bahor Marketing AI".
- Meta documents direct upload (rupload.facebook.com, `upload_type=resumable`) for REELS and STORIES videos with
  Facebook Login tokens only; images always need a public `image_url`.

## Decisions (the user's)

- **No kernel change** (`agentco/` untouched) and **no public link of ours**.
- **Videos only** this round (reels and stories, and a feed video as a reel). Photos later.
- Files come through a **content bot**, the package's own Telegram bot; the agents are asked on the main bot with the
  file's code. The user accepted the two bots.
- Publishing uses the Facebook token with `instagram_content_publish` once Meta's App Review grants it (Bobur aka
  handles App Review, the token and Claude). Until then everything works up to the publish, which says why it cannot.
- 20 MB per file now (Telegram Bot API); a Local Bot API Server (2 GB) later.
- One approval, when the post is scheduled (the engine never runs a write tool without one).

## The flow

```
1. Content bot:  [video] → "✅ saved: V-0412 (14.2 MB, 0:38)"
2. Main bot:     "V-0412 → sadaf, tomorrow 19:00, story" → the targetologist (or SMM) → planner:schedule_post
                 (caption from the video with video:watch_video when it is a reel and none was given)
                 → one approval: "sadaf · story · 7 Nov 19:00 · V-0412"
3. At 19:00:     the file is uploaded to Meta directly (resumable, Facebook token) → published → link to the owner
                 → the file is deleted (kept 1 day after publishing, at most 14 days unused)
```

## Goals

1. **Content bot** (package): a person allowed to use the main bot and holding the package's feature `content`
   (or the owner) sends a video in a private chat; it is checked (≤ 20 MB from Telegram's `file_size`, before
   downloading; video/mp4 or video/quicktime), saved in the media inbox under a code, answered with the code. Anyone
   else gets one short refusal; groups are ignored. Never `str(exc)` of a download (the file URL holds the bot token).
2. **Media inbox**: `<home>/media/inbox/V-0412.mp4` (mode 700/600), where `<home>` is
   `companydata.home(company_dir)` so it survives restarts on two-server installs (the company folder there is a
   memory copy); `media/` is not in `companydata.DATA` and must never be. Codes are sequential per company.
3. **Queue + scheduler**: the package's table; the `planner` contract implemented for Instagram by the package's
   connector `ig-planner` (`channels`, `best_times`, `scheduled_posts`, `schedule_post`, `cancel_post`), each brand
   chosen by `brand`; media given as a code (`V-0412`) or a public https link.
4. **Publishing at the time**: a minute job claims due rows atomically and hands them to the package's own worker
   thread (not the scheduler's thread: a video waits minutes at Meta). Published within 15 minutes of its time, else
   `missed`; frozen → not published; quota checked first (`content_publishing_limit`).
5. **When it does not go out**: the owner is told why (`app.post("owner", …)`), with two buttons: "Publish now" and
   "Move" (a new time is then asked from the agent). Never published at a surprise hour.
6. **Agents**: `marketing.ads` gets `planner:*` (SMM already has them); both instructions say: find the brand, use the
   code, write the caption from the video for reels when none is given, confirm the exact time in words, propose
   `best_times`.

## Non-goals

Photos and carousels from files; files in groups; files over 20 MB; publishing without any approval; Facebook,
TikTok, YouTube; any change in `agentco/`.

## Anti-goals

- Anything published on a real brand account during development or tests (demo mode and `dry_run`; the first real
  publish only with the user's explicit OK).
- A post to the wrong brand, twice, at a surprise hour, or while frozen.
- A file reaching the company's database, a log, or another folder.

## How it is made

- `marketplace/packages/instagram-planner/`: `package.yaml` (features `content`; settings: the content bot's token
  variable `CONTENT_BOT_TOKEN`, `max_mb` 20, `late_minutes` 15, `keep_days` 14), `provider.py` (the table through
  `app.migrate`, the minute job, the worker thread, the content bot's long polling in its own thread, the owner's
  buttons through `app.chat_command`), `connectors/ig-planner/` (`connector.yaml` + `tools.py` with `bind(store,
  company_dir)` like `attendance-checkin`'s `checkin`).
- Who may send files: the same check `app.tell` uses (`api.person(telegram_id)`, `api.may_use("main", person)`,
  `api.has_feature(person, "content")`), read through the package hub; no new kernel API.
- The upload lives in the package's own connector `ig-planner` (not a contract tool, so it is not reachable through
  `engine.connector_tools`; the worker calls it directly): `publish_file(brand, kind, path, caption)`, which reads the
  brand from META_BRANDS like the `instagram` connector does and creates the container
  with `upload_type=resumable` on graph.facebook.com with the Facebook token, sends the bytes to
  `rupload.facebook.com/ig-api-upload/<version>/<container>` (`Authorization: OAuth …`, `offset: 0`,
  `file_size`), waits for `FINISHED` (≤ 10 min), then `media_publish`. Limits checked before: reels ≤ 15 min /
  300 MB, stories ≤ 60 s / 100 MB. A token without `instagram_content_publish` → a clear "needs Meta App Review" error.
- Contracts: `planner.yaml` gets an optional `brand` on every tool and `media_urls` items may be a media code;
  `kind` stays `post | reel | story`. Optional fields only: Metricool keeps working.

## Left to the builder

Column names and indexes (decisions/002), message texts (uz/ru/en), test fixtures, how the content bot's thread stops
with the runtime, retention of published/failed rows (90 days suggested).
