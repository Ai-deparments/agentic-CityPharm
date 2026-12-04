# Licenses and quotes

> **Switched off since 2026-10-20.** `agentco/license_keys.txt` trusts no key, so no license is checked: a company
> installs and runs without one, and nothing expires by itself. Protection comes from where the platform runs (trials
> on our servers, stopped with `agentco stop` when they end). The code below stays, dormant: removing the `# ` before
> the key line in `license_keys.txt` switches checks back on.

A company runs what it paid for. The deal is its `company.yaml` (which departments, agents, branches and add-ons are
switched on), priced by `agentco quote` and sealed by a license we sign with `agentco license issue`.

```
company.yaml ──quote──► Q-acme-20261001.md ──they pay──► license issue ──► license.json ──► their server
 (what is on)            (from our price list)                (signed by us)                (license install)
```

## The flow

1. **Shape the team:** `./bin/agentco new …`, then `./bin/agentco add hr`, `remove savdo.visual-merch`, and so on. What
   `company.yaml` switches on is what is being sold.
2. **Quote:** `./bin/agentco quote --company ../clients/client-acme` writes `quotes/Q-acme-20261001.md` in the client's
   language (`--lang en|uz`). Use `--discount 10` (percent off the monthly price) and `--months 3` (months paid upfront).
3. **They pay, we issue:** `./bin/agentco license issue --company ../clients/client-acme --months 1` (or
   `--until 2026-12-31`). This writes `license.json` for exactly what is switched on.
4. **On their server:** `./bin/agentco license install license.json`, or the file comes with their client repository.
5. **Renewal:** issue again with a later date, then install it. The running company picks it up within a minute, with
   no restart.
6. **They buy more:** `add marketing`, then quote, payment, issue, install and `./bin/agentco restart`. Until the new
   license is installed, marketing stays off. The plan, `add` and `license show` all say so.

## What a license does

| Situation | What happens |
|---|---|
| Valid | Everything it covers runs. In its last 7 days, the owner gets a reminder each day. |
| After `valid_until`: the grace days (7 unless `--grace N`) | Everything still runs, and the owner is reminded daily of the date it stops. |
| After the grace days | The company stops: every message gets one line saying the license ended and whom to contact. No agent, schedule or approved action runs. |
| Missing, or changed by hand, or made for another company | `agentco start` refuses and says why. The runtime refuses too. |
| Something switched on that it does not cover | The plan switches it off with a warning. The engine refuses that agent even if the build is edited by hand. |
| More branches than it covers (copies of an agent) | The extra copies are off. |

Leadership (CEO and COO) is always covered. `./bin/agentco status`, `doctor` and `plan` show the license.
`license show` lists what it covers and what is switched on but left out.

The contact in a license is what people read when it ends. It comes from `vendor.yaml`, or from `--contact`.

## Our signing key

- **Make it once,** on one of our machines: `./bin/agentco license keygen`. The private key goes to
  `~/.agentco-vendor/signing-key.pem`, readable only by you. Its public half is added to `agentco/license_keys.txt`.
  Commit that file: from then on, every install of the platform checks licenses, including our own test companies, so
  issue them a license too.
- **Back the key file up** in a password manager. Never put it in a repository or on a client's server: whoever has it
  can make licenses. `.gitignore` and the template check (`make template`) both refuse private keys.
- **Lost:** licenses already issued keep working until they end. Make a new key and ship its public line; renewals use
  the new key.
- **Leaked:** remove its line from `agentco/license_keys.txt` and update every install. Every license it signed stops
  working, so reissue them with a new key.

While `license_keys.txt` has no key (development, tests), nothing is checked and everything runs.

## What it is not

It is a deterrent, not DRM. The code runs on the client's server, and someone with access can change it there. A
license makes the deal explicit, so running what was not paid for becomes a deliberate act. For more than that, keep
the servers' shell access on our side.

## Our price list

`~/.agentco-vendor/vendor.yaml` holds our name, contact and prices. It lives only on our machines, never in the
platform or a client's repository. The first `agentco quote` copies `agentco/vendor.example.yaml` there. Until you
delete its line `example: true`, every quote says EXAMPLE PRICES, and `license issue` refuses the example contact.

How a quote adds up:

- **Each agent** costs its tier's monthly price (`per_agent: T1, T2, T3`; code jobs `job`), or its own price under
  `agents:`.
- **Each further copy** of an agent (per branch, per category) costs `extra_copy` times that price.
- **A department** never costs more than its price under `departments:` (for example, leadership included for 0).
- **Add-on packages** are monthly, under `packages:`.
- **One-time charges** are `setup_fee`, plus `integration` for each system connected to real data. Systems still in
  demo are listed with the fee for connecting them later. Systems whose real connection is not built yet are "priced
  separately".
- **Model usage:** `api_costs: client` means the client pays Anthropic with their own key, and the quote shows the
  estimate. `resell` adds it to the monthly price, times `api_markup`, converted with `usd_rate`.
- **Tax:** `included: true` means a note only. Otherwise it is added to the monthly and one-time totals.

The quote is Markdown: send it as is, or print it to PDF.
