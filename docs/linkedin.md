# LinkedIn: the owner's own profile

The connector `linkedin` (capability `professional_network`) publishes on **one person's own LinkedIn profile** through
LinkedIn's official API. SMM (Zubayr) alone has its tools; every change is approved by a person first, exactly as it
will be made ([permissions.md](permissions.md) → Approvals).

## What it can do, and what LinkedIn does not give

An app on linkedin.com/developers gets two products at once, without LinkedIn's approval: **Share on LinkedIn**
(`w_member_social`) and **Sign In with LinkedIn using OpenID Connect** (`openid`, `profile`, `email`). Checked with a real
token of such an app on 2026-12-01:

| Asked | Tool | LinkedIn's path |
|---|---|---|
| Whose profile, what is allowed, until when | `profile` | `/v2/userinfo`, `/oauth/v2/introspectToken` |
| Text, a link card, 1–20 pictures, an MP4 video, a document | `publish_post` ✍ | `/rest/posts`, `/rest/images`, `/rest/videos`, `/rest/documents` |
| A poll (2–4 options; 1, 3, 7 or 14 days) | `publish_poll` ✍ | `/rest/posts` |
| A post shared again | `reshare_post` ✍ | `/rest/posts` (`reshareContext`) |
| The text of a post published here changed; the post deleted | `edit_post`, `delete_post` ✍ | `/rest/posts/{urn}` |
| A comment written, changed, deleted | `comment_post`, `edit_comment`, `delete_comment` ✍ | `/v2/socialActions` |
| A reaction put, taken off | `react_post`, `remove_reaction` ✍ | `/v2/reactions` |
| What was published here | `posts` | none: our own list |

Comments and reactions go through the older `/v2` paths: on `/rest` the same token gets 403 (it wants
`w_member_social_feed`, for apps LinkedIn approved).

Not given with these products (403): reading any post, its views, likes or comments, messages, followers, other people's
profiles; a **company page** (`w_organization_social`: LinkedIn approves an app for the Community Management API); a set
time (the API has none). The agent says so and never guesses a number. Statistics and planned posts of LinkedIn come
from Metricool where a company has it ([marketing.md](marketing.md)).

Since nothing can be read back, what is published here is written down in the company's folder,
`data/linkedin/posts.json` (the post's text, kind, time, who sees it, its link; the comments and reactions made here):
only that can be listed, changed or deleted.

## What it asks first

Like YouTube: before a post SMM asks, in one short message with ready answers, only what the person has not said — who
sees it (Public or Connections); the text (theirs, or its draft written out for them to agree to); a video's or a
document's title; for a picture, which it does not see, what it shows and what to say; whether a first comment goes under
it (`first_comment`: written right after the post, within the same approval; when it fails, the post stays and it is said).
The code holds it too: `publish_post` refuses a call without `text_from` (`theirs`, `agreed`, `left_to_me`) or without who
sees it. The approval shows everything that will be seen.

## From Telegram

In the bot's private chat (the owner, 2026-12-01), with words that ask for LinkedIn («LinkedIn'ga joyla», «manashuni
linkedingga joylagin», also in Russian and English) — with the file, after it, or just before it:

- a photo, an album (up to 20) or a video goes straight to SMM with its file name, from where the bot kept it (`video/inbox`
  or `videos`);
- a document (PDF, DOC, DOCX, PPT, PPTX; what Telegram gives a bot: 20 MB, more with a server of our own) is
  kept in `videos/` (gone after 7 days) and goes to SMM with its words and its name. Sent without words, nothing happens
  to it yet: the words may come within the hour, or later as a reply to it;
- words alone: SMM writes the post with the person.

Words that name LinkedIn without asking for a post («LinkedIn'dan olingan rezyume») change nothing. There is no button:
the person says it. Only where LinkedIn is connected for real and the person may ask SMM; otherwise nothing is kept.
(`CompanyAPI.network_poster`, `telegram._poster`, `_paper_question`, `_paper_before`, `_keep_paper`; tests/test_linkedin_telegram.py.)

## Files

A picture (JPG, PNG, GIF; WebP is made a JPEG; up to 25 MB), one MP4 (3 seconds to 30 minutes, 75 KB to 500 MB) or one
document (PDF, DOC, DOCX, PPT, PPTX; up to 100 MB and 300 pages; it needs a title), by its name from the company's
`video/inbox`, `videos`, `video/out`, `ads` or `media` folder (a photo or a video sent in a chat is there), a finished
studio video by its `job_id`, or a public https link to the file itself. Documents of `knowledge/` are never taken.

The text is plain: LinkedIn's signs (`( ) [ ] { } < > @ | # * _ ~ \`) are escaped for its *little text format*, so a post
comes out as it was written, and `#words` become hashtags.

## Connecting a profile (once, by its owner)

1. [linkedin.com/developers/apps](https://www.linkedin.com/developers/apps) → Create app (it asks for a company page: the
   person's company; only the app is tied to it) → **Products**: add *Share on LinkedIn* and *Sign In with LinkedIn using
   OpenID Connect*.
2. **Auth**: the Client ID and the Primary Client Secret.
3. [linkedin.com/developers/tools/oauth](https://www.linkedin.com/developers/tools/oauth) → **Create token**: the app, the
   scopes `openid`, `profile`, `email`, `w_member_social`, sign in as the profile's owner → the access token.
4. Connections → LinkedIn: the three keys (`LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET`, `LINKEDIN_ACCESS_TOKEN`), Check,
   Save, Real.. Check in the terminal:
   `./bin/agentco check linkedin --real`.

**The token works 60 days** and is not renewed by itself (refresh tokens are for partners LinkedIn approved): make a new
one with step 3 and put it on the card. From ten days before, the agent and every result say the day. Asking for other
scopes makes LinkedIn end the tokens given before.

## Limits (LinkedIn's pages, read 2026-12-01)

- 150 requests a day for one person, from midnight UTC (05:00 in Tashkent); a post with a picture takes four or so.
- The same text twice is refused as a duplicate; a new post is never tried again by itself.
- `Linkedin-Version: 202611` (`tools.py` VERSION): a version is kept at least a year, then answers 426.
- A poll's question and options cannot be changed; a deleted post cannot be brought back.

Tests: `tests/test_linkedin.py` (demo, the checks before approval, a fake of LinkedIn's API with what a real token got,
the secrets never shown, a post that waits for a person).
