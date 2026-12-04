# Preparing a company: the other ways

The standard way to install for a client — prepare the company in our office, then install it on their
server — is [install-for-a-client.md](install-for-a-client.md) ([o'zbekcha](uz/install-for-a-client.md)). This page
covers the other ways to make a company's `company.yaml`, and what `plan` and `build` produce.

## Describe the company and let Claude choose

```bash
# two or three sentences: what it sells, how many branches, what hurts
./bin/agentco new ~/clients/client-shifo --describe "12 pharmacies in Tashkent (Chilonzor, Yunusobod, Sergeli). Stock runs out, purchasing is on Excel, HR is manual."
./bin/agentco new ~/clients/client-shifo --describe-file notes-from-the-meeting.txt
```

It needs `ANTHROPIC_API_KEY` (`--model`, default `claude-sonnet-5-5`). Claude only chooses from the marketplace; the result
is checked by the same resolver as `agentco plan`, unknown ids are dropped, and it never writes an invalid file. Without
a key, `./bin/agentco new ~/clients/client-shifo` asks 7 questions instead (name, template, language, description, branches, categories, the owner's name).

Either way the folder gets:

- `company.yaml`: departments and agents on or off for this business, `locations` and `categories` (one cashier, store
  manager and inspector per branch; one buyer per category), and connectors (`mock` where demo data exists, otherwise
  `off` until their system is connected);
- `questions-for-client.md`: what to ask the client next (which sales system, which accounting system, who approves
  spending);
- `knowledge/` for their documents, `packages/` for logic only they have, and a README.

`--git` also makes it a git repository: a real company's folder may live in its own private `client-<id>` repository,
never in this one ([clients-and-privacy.md](clients-and-privacy.md)).

## Click it together in the web app

`make web` (or double-click `web/index.html`) → **Install**: the company's name, industry template and language, its
branches and categories; departments and single agents on or off, copies per branch; a connector for every outside
system (`mock` = demo data, `real` = their system, `off` = connect later). The summary must show no errors. Download
`company.yaml` into the company's folder.

Or copy `clients/_template/company.yaml` and edit it by hand: a company wanting only HR and the warehouse says so.

```yaml
company: {id: demo-burger, name: Demo Burger, industry_pack: fast-food, language: uz}
departments:
  data:
    enabled: true
    agents:
      auditor: off          # a single agent switched off
  hr: on
  moliya: off
connectors:
  pos: {use: billz, mode: mock}               # mock = demo data, real = their system, off = connect later
  attendance: {use: attendance, mode: off}
```

Leadership (CEO + COO) is always installed. Every agent reports to the nearest installed manager, so switching a
manager off never breaks the tree.

## Check it: `plan`

```bash
./bin/agentco plan ~/clients/client-shifo
```

Every department and agent (on or off), who reports to whom, the connectors and what they copy, the estimated monthly
model cost, the license (once licenses are switched back on), and anything that must be fixed. It exits with an error code while there are errors.

## Look inside: `build`

```bash
./bin/agentco build ~/clients/client-shifo/company.yaml ~/clients/client-shifo/build
```

`build/<id>/` holds `org.json` (the resolved company the runtime runs), one prompt file per agent (worth reading
before a client sees them), `plan.md`, and files for a container install (`docker-compose.yml`, `.env.example`, and
`openexecutive/` with Open Executive). A running company rebuilds this by itself whenever something changes.

The container install (`docker compose up` with the runtime image from `services/org-runtime/`) exists but has not
been run end to end yet: the supported way is the native install of [install-for-a-client.md](install-for-a-client.md).
