# 011 — Web accounts, roles and sign-in for the company's pages

Status: accepted (2026-10-05).

## Context

The web pages (`agentco ui`: the monitor, the test board, the setup page) were opened by a one-time key printed in
the terminal: whoever had it could do everything, and nobody was anybody. The owner asked for proper sign-in before the
pages reach more people: an account per person in a table of its own, hashed passwords, and roles and permissions
designed in from the start (monitoring, settings, agents, company data) without building the whole permission system
now. Authentication and authorization must stay separate so permissions can grow without touching sign-in.

There are two kinds of people. Staff use the internal pages. The people who talk to the agents may later use a web
chat, and they are already known: by their Telegram account, in company.yaml `people:` and the `participants` table,
with what they may ask in `can_ask`. The question was whether these should be two sign-in systems or one.

## Decision

1. **One sign-in mechanism, two kinds of people, kept apart** (`agentco/auth`).
   - Staff have **web accounts** of their own (`web_users`): user name or e-mail + password, and roles.
   - People who talk to the agents stay **participants**, identified by Telegram. A web chat will sign them in through
     Telegram into the same `web_sessions` table with realm `member` (the column and its check exist now).
   - Shared: sessions, cookies, CSRF, expiry, revocation, audit, the `Principal` a request runs as. Separate: where
     the identity lives and how it is authorized — staff by roles and permissions; members by `can_ask`, through
     CompanyAPI, as on every bot and app. A member session never carries staff permissions; a staff account is
     never a way to talk to the agents as someone else.
2. **Authentication and authorization are separate modules.** `passwords.py`, `accounts.py`, `sessions.py` answer "who
   is this?"; `permissions.py` answers "may they?". Code checks permissions, never roles.
3. **Role-based access with permissions in code and grants in the database.** A permission exists only where code
   checks it, so the list of permissions is code (`PERMISSIONS`, with what each allows). Roles and their grants are
   rows (`web_roles`, `web_role_permissions`, `web_user_roles`), so a new role or grant needs no code and no schema
   change. `*` is every permission (the owner), `area.*` every permission of an area. Built-in roles: owner, admin,
   viewer. Each page and API route names the permission it needs.
4. **Argon2id** for passwords (RFC 9106 second recommendation), PHC strings, upgraded at sign-in; scrypt where
   Argon2id is unavailable. Policy by length (NIST SP 800-63B), not composition rules.
5. **Server-side sessions**: a random token in an HttpOnly, SameSite=Strict cookie, only its SHA-256 in the database;
   idle and absolute expiry; revoked at sign-out, password change and disable. CSRF value in a header for every change,
   Origin checked, JSON only as `application/json`.
6. **No sign-up page: accounts are seeded.** `agentco users seed` (and the end of setup) makes the owner's account
   from company.yaml with a one-time password, printed once in the server's terminal; the owner adds the others. The
   one-time key opens the pages only while the company has no web account (a fresh server) and cannot make accounts.
   Recovery is the terminal (`agentco users`): access to the server is the root of trust.

## Alternatives considered

- **One table for everyone** (staff and Telegram users as rows of one users table with a type). Fewer tables, but two
  lifecycles in one place: staff are created by an owner with roles; agent users come from company.yaml and invites
  with `can_ask`. Merging would copy `people:` into a second store that can drift, and make a staff permission one
  `UPDATE` away from an agent user. Linking the two (a staff account that is also a member) can be added later as a
  link table without merging.
- **JWTs instead of server-side sessions.** No lookup per request, but they cannot be revoked before they expire
  (sign-out, a disabled account) without a deny list — which is a session table again. One server per company has no
  need to spread sessions.
- **An external identity provider** (Keycloak, Auth0, Google sign-in). Strong, but another service per client server,
  or every client's staff list in a third party. Possible later for big clients (OIDC as another credential).
- **Roles in code only.** Simpler, but every new role would be a release; custom roles per company would be impossible.
- **Telegram Login Widget for members.** Official and simple, but it loads Telegram's script (our pages allow only
  their own) and needs the site on a public domain set in BotFather. The bot sending a one-time sign-in link to the
  person's own chat works on any address; both remain options when the web chat is built.

## Consequences

- Five tables (migration 0007); one indexed session lookup and one small grants query per request.
- The pages still listen only on 127.0.0.1. With accounts in place they can be put on a domain over HTTPS (Caddy, as
  for API fronts) — the next step, and the moment the cookie becomes `Secure`/`__Host-` by itself.
- Existing installs: `agentco users seed` once after the update; until then the pages open with the key as before.

## Revisit when

A client needs single sign-on (OIDC) or two-factor sign-in; the agents get a web chat (the member realm's Telegram
sign-in).

Revisited 2026-11-02: a manager sees only their own departments. Done as a limit on the account, not a new kind of
permission: `web_users.departments` (accounts 0003), with which an account keeps of its roles only `monitor.view` and
its departments' own pages (`permissions.within`), and the monitor filters by it on the server
([web-access.md → Departments](../web-access.md#departments-an-account-that-sees-only-some)).
