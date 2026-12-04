# Two servers: the code stays with us, the company's data stays with them

What we promise when we sell: *"Your data is kept only on your server. We use it only to answer a question and keep
it nowhere. You never get the program's code."* Root on a machine reads everything on it, so the only way to keep both
halves is two machines ([decisions/016](decisions/016-two-server-installs.md)):

| | The company's server (their VPS account) | Our server |
|---|---|---|
| Holds | PostgreSQL: every table, plus the company's files (company.yaml, company.private.yaml, the license, `knowledge/`, `sheets/`, `quotes/`) and its keys; its nightly backups | the platform, the client's packages and prompts, a `.env` with only `DATABASE_URL` and `AGENTCO_DATA` |
| Runs | PostgreSQL, WireGuard, a nightly `pg_dump`: nothing of our code | the runtime and the web pages, on a copy of the company's data **in memory** |
| We log in | never: one database login, reached only through the tunnel | yes |

On our server the company folder is a copy in RAM (`/dev/shm/agentco/<folder>-<hash>`), made from the company's
database when a program first needs it (after every restart) and saved back to it when something changes:
company.yaml and keys at once, uploads within 2 seconds, and at the end of every command (`agentco/companydata.py`).
Every command takes the home folder as before (`--company ~/agentco/client-shifo`) and finds the copy itself.
One server stays as it was: the same code, `DATABASE_URL` on 127.0.0.1, the files in the folder.

## Before you start

- **Two Ubuntu 24.04 (or 22.04) servers in the same city, best with the same provider.** Every answer makes 34–44
  database round trips one after another ([load-testing.md](load-testing.md#the-database-on-another-server-2026-10-30)):
  under 5 ms between them is not felt, 20 ms adds about a second, more is too slow.
- **Ours:** KVM, 2 vCPU, 4 GB, 40 GB, a public IP, and **UDP 51820** let in by the provider's firewall. No
  PostgreSQL on it: `./install.sh` asks, answer no. Swap off (`sudo swapoff -a` and remove the swap line in
  `/etc/fstab`), so memory holding their data is never written to a disk.
- **Theirs:** any small VPS with root for whoever sets it up (them, or our installer once in front of them), with
  enough disk for their documents and 14 nightly backups.

## Setting it up

1. **Our server:** install the platform, then open our end of the tunnel:
   ```bash
   ./install.sh --no-setup                  # PostgreSQL? no
   sudo scripts/app-tunnel.sh init          # prints the line for their server
   ```
2. **Their server:** copy `scripts/data-server.sh` there (that one file: `scp scripts/data-server.sh root@<their IP>:`)
   and run the line step 1 printed, with the company's id as in its company.yaml:
   ```bash
   sudo bash data-server.sh --company shifo --peer-key <our key> --endpoint <our IP>:51820
   ```
   It installs PostgreSQL (on localhost and the tunnel only, the company's login allowed only from our end) and
   WireGuard (their server connects to ours: nothing there listens on the internet), makes the database, sets up the
   nightly backup, and prints **their key** and, once, the company's **DATABASE_URL**. Keep the URL nowhere else.
3. **Our server:** give it their key; it waits for the tunnel and shows the round-trip time:
   ```bash
   sudo scripts/app-tunnel.sh peer <their key>
   ```
4. **Our server:** the setup, as for one server (`./bin/agentco setup`, or `--web`). At the database step it asks
   *Where is the company's database?*: choose **On the company's own server** and paste the DATABASE_URL (it is not
   shown). Everything the setup wrote so far moves into their database, is checked there and in the copy in memory,
   and only then is removed from our disk; the setup goes on in the copy.
5. `./bin/agentco doctor`: *company data … everything saved*, *round trip … ms*, and from the next morning
   *the company's server backed its database up … ago*.

A company already running on one server: `./bin/agentco stop`, then `./bin/agentco data connect --company <folder>`
(it asks for the DATABASE_URL), then `./bin/agentco start`.

## Every day

| | |
|---|---|
| `./bin/agentco data` | where the data is, the copy in memory, whether everything is saved |
| `./bin/agentco data save` | save now (doctor says what is not saved and why) |
| `./bin/agentco data history` | the saved versions of company.yaml and company.private.yaml, newest first (200 of each kept; `--file` for one) |
| `./bin/agentco data restore <number>` | a version back in force; saved as a new version, so it can be undone too |
| `./bin/agentco data reload` | a new copy from their database, after they restored a backup there (refused while changes are not saved; `--force` loses them) |
| `./bin/agentco backup` | refused: the backups are theirs, made on their server every night at 03:30, kept 14 days in `/var/backups/agentco` |

**Our server lost or replaced:** install a new one (steps 1 and 3; on their server run `data-server.sh` again with
the new key and address: the database stays, the password is made new), then `./bin/agentco data connect --company
<an empty folder with the client's packages>`: a database that already holds the company is used as it is.

**A new version of the platform on our server:** the new code into the platform's folder (its `.venv` kept), then
`./install.sh --no-setup` (the packages, and the web pages built from `frontend/` with Node 22+: the build is never in
git), then restart the company (`./bin/agentco restart`, or its two units). Their server is not touched: it holds
data, never our code.

**Our own keys** (a Claude key we resell, say): put them in the home folder's `.env` after connecting. Keys there are
ours and never go to their database; every other key is theirs and lives only there.

## What it protects, and what it does not

- Their data is never at rest on our server: only in memory while the runtime uses it. The logs hold no one's words
  (as on one server) and stay on our disk, like the system journal.
- Nothing from their database becomes code on ours: only the company's data names are written from it, never
  `packages/`, `prompts/` or anything else that is loaded or run, and no key whose name could change how a program
  starts or where the model's prompts go (PATH, PYTHON\*, LD\_\*, proxies, AGENTCO\_\*, DATABASE\_\*,
  CLAUDE\*, ANTHROPIC\_BASE\_URL). Through the tunnel our server answers nothing
  they send.
- Their server's root can read and change everything in their database: it is theirs. A change made there directly
  reaches us after `data reload` or a restart.
- A change made in the last 2 seconds before our server crashes can be lost (a settings page saves at once).
- The code on our server is safe because they never log in to it; keep it that way (no accounts for them, SSH keys
  of ours only).
