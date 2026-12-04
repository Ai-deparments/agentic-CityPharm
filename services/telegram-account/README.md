# A Telegram account answered by the agents

Some companies talk to their customers from an ordinary Telegram **account** (a phone number), not from a bot. This
small service signs in to that account with [Telethon](https://docs.telethon.dev) (Telegram's own client API, MTProto)
and answers every private message through one of the company's **HTTP API fronts** (docs/fronts.md → The HTTP API):

```
person ──writes──▶ Telegram account ◀──Telethon── this container ──POST /v1/ask──▶ API front ──▶ CompanyAPI ──▶ agents
       ◀─answer──                                                ◀── answer ────
```

Nothing in the platform changes: the front's `entry` and `reach` decide who answers, the company's budget, approvals,
masking and answer check apply as on any front, and every question and answer is kept in the company's database. Each
person is one conversation (`tg-<their Telegram id>`), so the agent remembers what they said before.

What it answers: private chats only (never groups or channels), never bots, Telegram's service messages, the account
itself or the ids in `TG_IGNORE` (and, with `TG_SKIP_CONTACTS=1`, never the account's contacts). Text, and with the
company's `OPENROUTER_API_KEY` voice messages too (written down word for word) and pictures (described in words), both
by Google's Gemini through OpenRouter, the key and model the platform's voice messages use; the audio and the picture go
to OpenRouter for that one request and are kept nowhere. Without the key, and always for stickers, videos and files, a
message without text is left to a person. What someone sends one message after another (an album, a photo and its
question) is asked as one question (`TG_GATHER_SEC`, 5 s), and a blank line in the answer starts a new message. When someone writes from the account themselves (the
owner's phone), the agents keep quiet in that chat for `TG_PAUSE_AFTER_HUMAN_MIN` minutes. A message is marked as read
only once it is answered, so whatever the agents leave stays unread for a person.

Pictures and videos the agents make while answering (the creative capability: an approximate picture of a customer's
sign, docs/marketing.md) follow the answer's text as pictures, not files or links: a link is sent as it is, and a file
the company made (OpenAI's pictures come back as bytes) is fetched from the front with `GET /v1/media/<ref>` and its key,
only by the reference the answer gave and only when its first bytes are a picture or a video.

Its log has chat ids, message ids and outcomes only, never what was written.

## Set up (on the company's server, where the runtime runs)

1. **The app's id and hash.** The account's owner signs in at <https://my.telegram.org> → *API development tools* →
   creates an app → `api_id` and `api_hash`. Nobody else does this for them.
2. **An API front** for the account, in the platform's folder:
   ```bash
   ./bin/agentco front add telegram-account --api --entry <department> --reach <department> --label "Telegram account" --company <company folder>
   ./bin/agentco restart --company <company folder>
   ```
   Its key is the line `TELEGRAM_ACCOUNT_API_KEY` in the company's `.env`; its port is in `./bin/agentco front list`
   (8300 unless another API front has it).
3. **Settings:** `cp env.example .env && chmod 600 .env`, then fill in `TG_API_ID`, `TG_API_HASH`, `AGENTCO_API_KEY`
   and `AGENTCO_API_URL` (the front's port).
4. **Sign in once**, in your own terminal (the owner types the phone number, Telegram's code and the two-step password;
   they are never written anywhere):
   ```bash
   docker compose build
   docker compose run --rm telegram-account login
   ```
   The session it makes lives only in the Docker volume `telegram-account`. It opens the account like a phone does:
   never copy it, never commit it. It shows in the account's *Settings → Devices* as "Agent Company", where the owner
   can end it at any time.
5. **Start:** `docker compose up -d`, then `docker compose logs -f`. It starts again by itself after a reboot.

Stop: `docker compose down`. Sign out for good: `docker compose run --rm telegram-account logout`, then
`docker volume rm telegram-account_telegram-account`.

## Beside a company that runs in Docker (services/company)

On our own computers the company may run in Docker (services/company/README.md). `docker-compose.company.yml` puts the
bridge into the runtime container's network (`COMPANY_RUNTIME`, default `agentco-demo-runtime-1`), so the front
on the runtime's 127.0.0.1 is the bridge's too, and copies only its four keys from the company's volume
(`COMPANY_VOLUME`) into its own:

```bash
C="docker compose -f services/telegram-account/docker-compose.company.yml"
$C build
$C run --rm keys                       # TELEGRAM_APP_ID, TELEGRAM_APP_HASH, TELEGRAM_ACCOUNT_API_KEY, OPENROUTER_API_KEY
$C run --rm telegram-account login     # once, in your own terminal
TG_ONLY=<your username> $C up -d telegram-account     # while testing: only you are answered
$C logs -f telegram-account
```

Run `keys` again after a key changes, then `$C restart telegram-account`. The runtime container must be running first;
after it is recreated (`docker compose up -d` there), recreate the bridge too (`$C up -d --force-recreate telegram-account`).

## Without Docker (beside a native install, under systemd)

On a server where the platform runs natively and Docker is not installed, it runs the same way as the platform:
a folder of its own next to the company's, read by root only.

```bash
install -d -m 700 /root/agentco/telegram-account
cp bridge.py requirements.txt /root/agentco/telegram-account/
cd /root/agentco/telegram-account && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp agentco-telegram-account.service /etc/systemd/system/ && systemctl daemon-reload   # check its paths first
```

It needs no `.env` of its own: `COMPANY_ENV` (set in the unit) names the company's `.env`, and only three names are
read from it: `TELEGRAM_APP_ID`, `TELEGRAM_APP_HASH` (the app's id and hash, written there by hand) and
`TELEGRAM_ACCOUNT_API_KEY` (the API front's key). Sign in once, then start:

```bash
cd /root/agentco/telegram-account
COMPANY_ENV=/root/agentco/<company>/.env TG_SESSION=/root/agentco/telegram-account/account .venv/bin/python bridge.py login
systemctl enable --now agentco-telegram-account && journalctl -u agentco-telegram-account -f
```

## Things to know

- Telegram allows accounts to be used through its API, but limits and bans accounts that send spam. This service only
  answers people who wrote first, one answer per message. Use an account with some history: a brand-new number signed
  in through the API is the kind Telegram tends to freeze.
- `network_mode: host`: the API front listens only on the server's `127.0.0.1`, and the container uses the server's
  network to reach it. Nothing in the container listens on any port.
- When the company's API is down, the service waits; a question that was cut off is asked again with the same
  `Idempotency-Key`, so it is never answered or paid for twice.
