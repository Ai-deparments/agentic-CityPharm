# YouTube: the company's own channel

The capability `video_channel` and its connector `youtube` (`marketplace/connectors/youtube/`) put videos on the
company's YouTube channel through Google's official YouTube Data API v3. SMM (Zubayr) is the only agent with its tools:
an Instagram post or ad from a sent video is the targetologist's (SMM posts one it is asked for itself), YouTube is SMM's.

| Tool | What it does | Approved by a person |
|---|---|---|
| `channel` | the connected channel, its numbers, whether it is ready (and what is missing) | — |
| `videos` | the latest uploads: title, when, public/unlisted/private, length, views, whether it is in Shorts, link, id | — |
| `playlists` | the channel's playlists | — |
| `check_shorts` | whether a video can be a Shorts: YouTube's conditions, what this video is, which one it fails, in words for the person | — |
| `upload_video` | one video or Shorts from a file sent in a chat (`file`), a finished studio video (`job_id`) or a link to a video file (`url`); public, unlisted or private; now or at a day and hour (`publish_at`); into a playlist there (`playlist`) or a new one (`new_playlist`) | yes, the exact upload |
| `create_playlist` | a new playlist | yes |
| `add_to_playlist` | a video already on the channel into a playlist | yes |
| `set_privacy` | a video made public, unlisted or private, or a private one set to go public at a time | yes |
| `set_playlist_privacy` | a playlist made public, unlisted or private; its videos keep their own visibility | yes |
| `remove_from_playlist` | a video taken out of a playlist (it stays on the channel) | yes |
| `delete_video` | a video deleted for good, only when the person asks; only the channel's own (another channel's id is refused) | yes, by its title and link |
| `delete_playlist` | a playlist deleted, only when the person asks; its videos stay | yes |

## How a video gets there

1. Someone sends a video to the bot. When the marketing head gets it (more than one colleague could take it: the
   targetologist for Instagram, SMM for YouTube), the head asks in one line «Buni Instagram'ga qo'yamizmi yoki
   YouTube'ga?» unless the person said it, then hands it to the one it belongs to with the file's name.
2. For a Shorts SMM first calls `check_shorts` (the owner, 2026-12-01): a video that does not suit is answered at once
   with YouTube's two conditions (vertical or square; up to 3 minutes), what this video is (✅/❌ each) and what would fix it;
   the person chooses a vertical version, an ordinary video or nothing. A refused `upload_video` says the same.
   Then SMM asks, in one message, only what the person has not said: a video or a Shorts; Public, Unlisted or Private; a
   playlist (those on the channel, a new one, or none); now or a time; the title and description (theirs, or proposed).
   It never chooses these itself and never carries them over from an earlier video.
3. `upload_video` checks everything first (a dry run): the texts against YouTube's limits (title 100 characters,
   description 5000 bytes, tags 500 characters, no `<` or `>`), the file (only from the company's `videos/` or
   `video/inbox/`), a Shorts' shape (vertical or square, at most 3 minutes, measured with ffprobe), the playlist (by id
   or exact title), the time (at least 10 minutes ahead). The person approving reads the exact upload, in their
   language. Approved, the file goes up by Google's resumable upload (resumed where it broke off), then into its
   playlist; the answer is the link.

A time (`publish_at`) uploads it private with YouTube's own `publishAt`: YouTube makes it public then by itself.
`containsSyntheticMedia` is set when the video shows realistic AI-made people or places (`ai_made`), and
`selfDeclaredMadeForKids` only when it is made for children. `hasPaidProductPlacement` is sent false (since 2026-11-16
YouTube no longer assumes it). The category is `YOUTUBE_CATEGORY` (default 22, People & Blogs; 27 is Education).

## Connecting a company's channel (once, by the channel's owner)

Done in the company's own Google account; the secrets are typed by the owner on the Connections page, never sent in
a chat.

1. [console.cloud.google.com](https://console.cloud.google.com): a project (e.g. "<Company> YouTube") → APIs & Services
   → Library → **YouTube Data API v3** → Enable.
2. Google Auth Platform → **Branding**: the app's name, a support e-mail, the developer's e-mail, the home page and the
   privacy policy link (the company's site; or its platform address and `/privacy`), the authorized domain. No logo
   (a logo asks for Google's review).
3. **Audience**: External, then **Publish app** (In production). A project left in Testing gives refresh tokens that
   stop after 7 days.
4. **Data access**: add the scope `https://www.googleapis.com/auth/youtube`. Uploading alone works with
   `youtube.upload`, but playlists and visibility changes need this one (Google's reference for playlists.insert,
   playlists.update, playlistItems.insert and videos.update).
5. **Clients** → Create client → Web application, redirect URI `https://developers.google.com/oauthplayground` →
   keep the client ID and secret (the secret is shown once; the JSON download holds both).
6. [OAuth 2.0 Playground](https://developers.google.com/oauthplayground): ⚙️ → *Use your own OAuth credentials* with
   that client → scope `https://www.googleapis.com/auth/youtube` → Authorize APIs → sign in as the channel's owner (a
   brand channel: choose the channel itself) → "Google hasn't verified this app": Advanced → continue → Allow →
   *Exchange authorization code for tokens* → the **refresh token** (`1//…`). Take no screenshot of that page: it shows
   the secret.
7. On the web pages: **Connections → YouTube** (every company with the Marketing department's SMM agent has this card, also
   one whose company.yaml never named it): the client ID, the client secret and the refresh token → **Check** → **Save**.
   Check asks Google with the keys typed, before anything is saved, and says a row each: the channel they belong to, uploads
   and Shorts, playlists/visibility/deleting (a token made for uploads alone is said here, not at the first playlist), and
   whether this server measures Shorts (ffprobe, which comes with ffmpeg). Saving writes the keys to the company's `.env`,
   names `video_channel: {use: youtube, mode: real}` in company.yaml and restarts the company: SMM publishes from then on.
   In the terminal: `./bin/agentco check youtube --real`.

## Limits (Google's pages, read 2026-11-17)

- Uploads: 1 unit each in their own bucket, 100 a day per project. `videos.update`, `playlists.insert`,
  `playlists.update` and `playlistItems.insert`: 50 units each of the 10,000 a day. Over the limit the agent says when to try again.
- Since 2026-11-02 uploads from an unverified project are no longer kept private.
- `videos.update` deletes a property of the part it is sent that the request leaves out: `set_privacy` reads the
  video's status first and sends it back whole with the new visibility. `playlists.update` (read 2026-11-30) does the
  same and needs the title: `set_playlist_privacy` reads the playlist first and keeps its title, description, language
  and podcast status.
- Shorts have no flag in the API: YouTube treats a vertical or square video up to 3 minutes as a Shorts, however it was
  sent, and nothing else; `#Shorts` is added to the description. So (the owner, 2026-11-30: «shortsga qo'yaman desam
  videoga qo'yvordi»): a Shorts' link is `youtube.com/shorts/<id>` (`youtu.be/<id>` opens the same Shorts in the ordinary
  player: that day's video was in Shorts all along); a video asked for as a Shorts that cannot be one is refused, and
  for 24 hours it does not go up as an ordinary video unless the person agreed to it (`ordinary_video`); an agent that
  goes straight to a video is stopped by `asked`, what the person said; every ordinary video's approval says it is not a
  Shorts; a vertical short one sent as a video is said to become a Shorts; `videos` and `set_privacy` know which are
  Shorts by the shape YouTube gives (`part=player` with `maxWidth`/`maxHeight`: embedWidth, embedHeight; read 2026-11-30).

Tests: `tests/test_youtube.py` (demo, the checks, a fake of Google's API with the resumable upload and its resume, the
scope, the secrets never shown, an upload that waits for a person).
