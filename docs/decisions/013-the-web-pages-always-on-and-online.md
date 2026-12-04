# 013 — The web pages always on, and at the company's own HTTPS address

Status: accepted (2026-10-06).

## Context

Until now the web pages (`agentco ui`: the monitor, the Data and Departments pages, the setup page) ran only while
someone kept `agentco ui` open in a terminal. They listened on 127.0.0.1, and on a server they were reached through
an SSH tunnel. That suits an installer. It does not suit an owner who wants to look at the company from a phone, or
staff who check the monitor every day. Client apps already reach the company over the internet: `agentco front public`
puts an API front behind Caddy with a Let's Encrypt certificate. The pages also had real sign-in by then (decisions/011),
so the one-time key was no longer the only lock.

Two problems came with it:
- **The first account.** The owner's account was seeded only at the end of the terminal setup. On the setup page,
  making the first account closes the one-time key the page itself runs on, so the installer would be locked out in
  the middle of setup.
- **What may be on the internet.** The setup page can change keys, install a company and restart it. The key opens
  everything while there are no accounts. Neither belongs on a public address.

## Decision

1. **Always on, as a second service.** The auto-start installs a second unit next to the runtime: systemd
   `agentco-<id>-web`, or launchd `uz.agentco.<id>.web`. It runs `agentco ui --serve`:
   - exactly the company's port (company.yaml `web.port`, 8200 by default);
   - it exits while another program holds that port, and systemd or launchd starts it again 10 seconds later.

   A manual `agentco ui` or `agentco setup --web` prints the running pages' address instead of starting a second
   copy.
2. **On the internet only through Caddy, over HTTPS.**
   - `agentco ui public --domain admin.client.uz` (or the setup menu, or the setup page's step) adds a site to the same
     managed Caddyfile as the API fronts. That file always holds every site, so changing one never drops another.
   - The address is company.yaml `web.public_url`. The pages themselves still listen only on 127.0.0.1.
   - The plan refuses an address that is not `https://`, and a web port an API front already uses.
3. **At the public address, only signed-in staff.**
   - The one-time key never works there, and no page opens while the company has no account.
   - The setup page and its API answer only on the server: through the tunnel, where opening them already means
     controlling the server. At the public address `/setup` goes to the monitor and `/api/setup/*` is not found.
   - The public host name is accepted only when Caddy says the request came over HTTPS (`X-Forwarded-Proto: https`,
     from 127.0.0.1). Responses carry HSTS, and the session cookie becomes `__Host-agentco_session`, `Secure`.
   - A sign-in records the address Caddy saw, the last `X-Forwarded-For` entry, not one the client wrote.
4. **Setup makes the first accounts, and the installer stays signed in.**
   - The terminal setup seeds the owner's account right after the company starts, and prints its one-time password
     in the terminal.
   - The setup page has a last step, **Web pages**. One request (`/api/setup/accounts`, operator key only) makes the
     owner's account and, if the installer wants, an admin account of their own. Everything is checked before
     anything is made. The installer is then signed in with a session, so the key closing does not lock them out.
     The owner's one-time password is shown once on that page.
5. **The full check covers the pages.** `agentco doctor` says whether the company has web accounts, whether the pages
   are always on and answering, and whether the public address answers over HTTPS.

## Alternatives considered

- **Listen on all addresses with TLS of our own.** It needs certificates, their renewal, and a second TLS setup to
  keep safe. Caddy already does this well for the API fronts, on the same server.
- **Run the pages inside the runtime process.** One process fewer. But every restart of the runtime (each **Apply and
  restart** on the Departments page, each setup change) would take the pages down with it, and the pages must be able
  to show and start a stopped company.
- **Only an SSH tunnel or a VPN.** Safest, and still possible: leave `web.public_url` empty. But owners on a phone
  cannot use a tunnel, and the pages are meant for them.
- **A password at Caddy (basic auth) in front of the pages.** A second password with no roles and no audit, while the
  pages already have accounts, roles and sessions.
- **A path under the API's domain** (`api.client.uz/admin`). It mixes the API's and the pages' origins and cookies.
  Their own host keeps the `__Host-` cookie and the CSP `'self'` simple.
- **Seed the owner's account when the setup page starts.** The key would close before the installer finishes, or the
  installer would need the owner's one-time password. Making both accounts in one request, at the end, avoids both.

## Consequences

- Each company has one more unit, and on macOS one more log (`logs/web.log`). Existing installs get it by running
  `agentco service install` again; `agentco doctor` reports it until then (`dr.web_not_always`).
- At a public address the pages face password guessing. Defences: Argon2id, an account waits 15 minutes after 5
  wrong passwords in a row, more than 10 sign-ins a minute from one address are refused, and the audit records the
  real address.
- A domain needs a DNS A record pointing at the server, and ports 80 and 443 open (Let's Encrypt). Linux only, like
  `agentco front public`.
- While `agentco setup --web` holds port 8200 on a fresh server, the new web unit waits. It takes the port about 10
  seconds after the setup page closes. Sessions live in the database, so the installer's sign-in carries over.

## Revisit when

- A client wants two-factor sign-in, or single sign-on.
- A client wants the pages only on its office network (an IP allow-list in Caddy).
- One server holds more than one company's pages (one company per server today).
