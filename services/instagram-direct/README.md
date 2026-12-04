# Instagram Direct answered by the agents

A company's Instagram **Direct** (the messages people send to its professional account) answered by its agents, through
Meta's official API only ([Instagram API with Instagram Login](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/messaging-api)):
no password, no unofficial client, nothing that automates the Instagram app. Meta sends each message to this service's
webhook; it asks one of the company's **HTTP API fronts** (docs/fronts.md → The HTTP API) and sends the answer back:

```
person ──writes──▶ Instagram ──webhook (HTTPS, signed)──▶ Caddy ──▶ this service ──POST /v1/ask──▶ API front ──▶ agents
       ◀─answer─── Instagram ◀──── Send API (graph.instagram.com) ────────────────◀── answer ────
```

Nothing in the platform changes: the front's `entry` and `reach` decide who answers, the company's budget, approvals,
masking and answer check apply as on any front, and every question and answer is kept in the company's database. Each
person is one conversation (`ig-<their Instagram-scoped id>`), so the agent remembers what they said before.

What it answers: text messages people send to the account. Never the account's own messages, the ids in `IG_IGNORE`,
messages without text (a shared post, a story mention, a video: left to a person; photos and voice messages too unless the
company's `OPENROUTER_API_KEY` is there, with which Gemini through OpenRouter describes the photo and writes down the
voice message, from Meta's own servers only, kept nowhere; several messages in a row are one question, `IG_GATHER_SEC`), deleted ones, or
reactions. When someone writes from the account themselves (the owner's phone, the Instagram app), the agents keep quiet
in that chat for `IG_PAUSE_AFTER_HUMAN_MIN` minutes. Instagram shows no Markdown: answers go as plain text, in pieces of
at most 1000 bytes (Instagram's limit), pictures and videos the agents made as attachments.

Its log has Instagram-scoped ids and outcomes only, never what was written, and never a token.

## What the company needs, once

1. **A professional Instagram account** (Business or Creator). In the Instagram app: *Settings → Messages and story
   replies → Message controls → Connected tools → Allow access to messages*: on. Switch off Instagram's own automatic
   replies (instant replies): their messages would look like a person answering and quiet the agents.
2. **A Meta app**, made by the company on <https://developers.facebook.com> (*My Apps → Create app*, the Instagram
   use case). In the App Dashboard: *Instagram → API setup with Instagram login*:
   - *Generate access tokens* → add the company's account → **Generate token**: that is `IG_ACCESS_TOKEN`. It lasts 60
     days; the service refreshes it every week and keeps the new one in its state folder.
   - The **Instagram app secret** on that page: `IG_APP_SECRET`.
   - *Configure webhooks* comes after step 4 below (the address must answer first).
3. **The app Live.** Meta delivers webhooks only to a published (Live) app: *App settings → Basic* needs a privacy
   policy address and the data deletion instructions, then switch the app to Live. Meta's documentation says Standard
   Access is enough for an account the app's owner owns or manages (the company's own), Advanced Access (App Review)
   only for other people's accounts; Meta may ask for business verification.
4. **A domain** for the webhook, e.g. `ig.client.uz`, whose DNS A record points to the server, with ports 80 and 443
   open (as for `./bin/agentco ui public`).

## Set up (on the company's server, where the runtime runs)

1. **An API front** for Instagram, in the platform's folder:
   ```bash
   ./bin/agentco front add instagram-direct --api --entry <department> --reach <department> --label "Instagram Direct" --company <company folder>
   ./bin/agentco restart --company <company folder>
   ```
   Its key is the line `INSTAGRAM_DIRECT_API_KEY` in the company's `.env`; its port is in `./bin/agentco front list`.
2. **The webhook's HTTPS address** (as root; Caddy is already there when the web pages or an API are public, else
   `./bin/agentco ui public` installs it):
   ```bash
   DOMAIN=ig.client.uz bash caddy-site.sh
   ```
   Caddy gets the certificate and passes only `https://ig.client.uz/webhook` (and `/media/*`, below) to the service on
   `127.0.0.1:8350`.
3. **Settings:** `cp env.example .env && chmod 600 .env`, then fill in `IG_ACCESS_TOKEN`, `IG_APP_SECRET`,
   `IG_VERIFY_TOKEN` (a long random text you make up: `openssl rand -hex 16`), `AGENTCO_API_KEY` and
   `AGENTCO_API_URL` (the front's port). While testing, `IG_ONLY=<your own Instagram username>`.
4. **Check, then start:**
   ```bash
   docker compose build
   docker compose run --rm instagram-direct check      # the account, its subscription to `messages`, the front
   docker compose up -d && docker compose logs -f
   ```
   It starts again by itself after a reboot.
5. **Configure webhooks** in the App Dashboard (*Instagram → API setup with Instagram login*): callback URL
   `https://ig.client.uz/webhook`, verify token = `IG_VERIFY_TOKEN` → *Verify and save* (the log says "verified"), then
   subscribe to the field **messages**. The service also subscribes the account itself each time it starts.
6. **Try it:** write to the company's account from the account in `IG_ONLY`; the log shows `answered by …`. Then empty
   `IG_ONLY` and `docker compose up -d` again.

Stop: `docker compose down`. The token stays in the Docker volume `instagram-direct`; remove it with
`docker volume rm instagram-direct_instagram-direct`, and take the app's access away in Instagram (*Settings → Apps and
websites*) or in the App Dashboard.

## Without Docker (beside a native install, under systemd)

```bash
install -d -m 700 /root/agentco/instagram-direct /root/agentco/instagram-direct/state
cp bridge.py requirements.txt env.example /root/agentco/instagram-direct/
cd /root/agentco/instagram-direct && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp env.example .env && chmod 600 .env          # IG_ACCESS_TOKEN, IG_APP_SECRET, IG_VERIFY_TOKEN only
cp agentco-instagram-direct.service /etc/systemd/system/ && systemctl daemon-reload   # check its paths first
```

The front's key is not copied: `COMPANY_ENV` (set in the unit) names the company's `.env`, and only
`INSTAGRAM_DIRECT_API_KEY` (and, if you put them there instead, `INSTAGRAM_DIRECT_TOKEN`,
`INSTAGRAM_DIRECT_APP_SECRET`, `INSTAGRAM_DIRECT_VERIFY_TOKEN`) is read from it. Check once, then start:

```bash
cd /root/agentco/instagram-direct
set -a; . ./.env; set +a; COMPANY_ENV=/root/agentco/<company>/.env IG_STATE=$PWD/state .venv/bin/python bridge.py check
systemctl enable --now agentco-instagram-direct && journalctl -u agentco-instagram-direct -f
```

## Things to know

- **24 hours.** Instagram lets a business answer a person within 24 hours of their last message; the agents answer
  at once, so this only matters for messages Meta delivered late (older than `IG_MAX_AGE_MIN` are left to a person).
- **When it is down,** Caddy answers Meta with an error and Meta retries for up to 36 hours. A message being answered
  at the moment the service stops is lost (Meta already has its "received"): it stays in the account's Direct for a
  person.
- **Meta may deliver a message twice;** it is answered once. A question that was cut off is asked again with the same
  `Idempotency-Key`, so it is never paid for twice.
- **Signatures.** Every delivery must be signed with the app's secret (`X-Hub-Signature-256`); anything else gets 403.
  Meta's pages name "the app secret": if the log says deliveries are refused for their signature, put both secrets in
  `IG_APP_SECRET` (the Instagram app secret and the one in *App settings → Basic*, comma separated).
- **Someone answering from the account** is seen through Meta's echo of that message. The service tells its own
  messages apart by their ids, their text and the seconds right after it sent.
- **Pictures the company makes** (an image service's bytes: the answer carries `{kind, ref}`, not a link) reach
  Instagram only by a public link, so with `IG_PUBLIC_URL=https://ig.client.uz` the service fetches the file from the
  front (`GET /v1/media/<ref>`, its key), checks by its first bytes that it is a picture or a video, and keeps it in
  memory for 15 minutes at `https://ig.client.uz/media/<32 random characters>.<jpg|png|webp|mp4>` while Instagram
  fetches it. Nothing else is served there, nothing is written to disk, and the link is never sent as text. Without
  `IG_PUBLIC_URL` such pictures are left out (the log says so once); pictures given by a link are sent as before.
- The service listens only on `127.0.0.1`; the internet reaches only the webhook's path and `/media/*`, through
  Caddy's HTTPS.
- Tests: `pip install -r requirements.txt pytest && python -m pytest -q test_bridge.py` (no Meta, no company: fakes).
