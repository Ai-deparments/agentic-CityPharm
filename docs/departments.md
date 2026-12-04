# Departments and AI staff: switching them on and off

A company does not have to start with every department. It can try a few AI staff first, switch more on later, and
switch off what it does not use, which also saves its Claude usage.

The catalog has 19 departments with 100 AI staff roles (`marketplace/departments`). Leadership (the CEO and the COO)
is always on. Every other department can be switched on or off, and so can each agent inside it.

## On the page

On the monitor (`./bin/agentco ui`), open **Manage → Structure**. Only we, the installer, change it: it needs the
permission `agents.manage`, which only the web role **installer** gives (our own accounts are owner + installer;
docs/web-access.md → Departments and agents are ours). The client's owner and admins see the page, with every switch
off-limits and a line saying that the installer switches them; their changes are refused (403). Which departments a
company runs is what it bought from us. In the terminal, `agentco add` / `agentco remove` and `agentco setup` →
Change departments stay as they are: whoever has the server is us.

Each department is a card with its switch. The card shows its head, how many of its AI staff are on, and about what
they cost a month in Claude usage (the plan's estimate). **AI staff** opens the department's agents. Each agent shows:
- its own switch and its role;
- how many copies of it run (one per branch, or one per product category);
- what it needs: a system such as sales or stock, with that system's state from the Connections page;
- its cost.

Switching an agent on in a department that is off switches the department on.

Changes stay on the page until **Apply and restart**. Then:
1. company.yaml is changed, the way `agentco add` and `agentco remove` change it;
2. a running company restarts with the changes, which takes a few seconds;
3. the change is recorded in the `audit` table (`org.changed`), with who made it.

**Discard** forgets the changes.

A change that would break the company is refused, and the page says why. For example, switching off HR is refused
while the HR bot answers through HR's head: point that bot elsewhere or remove it first (`./bin/agentco front list`, or
Setup → Telegram).

A department that is switched off keeps its settings in company.yaml. Switching it on again brings back the same AI
staff, and the agents you had switched off stay off.

## In the terminal

```bash
./bin/agentco packages                 # every department, and which are on (●)
./bin/agentco add hr                   # a department, with its AI staff
./bin/agentco remove hr.analyst        # one agent off; HR stays on
./bin/agentco add bi.forecast          # one agent on, and its department with it
./bin/agentco remove marketing         # a department off
./bin/agentco restart                  # apply the changes
```

The setup menu also switches whole departments: `./bin/agentco setup` → **Change departments**, or the setup page.

## What each agent answers from

Every agent answers from one of three kinds of sources ([decisions/014](decisions/014-agents-answer-from-their-sources.md)):

| `answers_from` | Sources | Checked in code |
|---|---|---|
| `company` | the company's own systems (its tools, and the tools of colleagues it asks), its documents, the conversation; a colleague's words alone are not a source | yes |
| `law` | the same, plus the country's official law (the legal tools: lex.uz) | yes, and every article it cites |
| `web` | the same, plus the internet; every fact from it ends with its source | sources only |

Without a setting, an agent's tools decide: the lawyer has the law tools, so it is `law`; the marketing and recruiting
agents that search the web are `web`; everyone else is `company`. A company changes it in company.yaml, for a
department or one agent:

```yaml
departments:
  hr: {enabled: true, answers_from: company}       # HR stops searching the web
  marketing:
    agents:
      head: {answers_from: web}                     # the head of marketing gets web search
```

The plan takes away the tools a setting does not allow (a warning names them), and gives `web` or `law` the tools it
adds. `./bin/agentco plan` shows it; `./bin/agentco restart` applies it.

**The check.** Before an answer of a `company` or `law` agent goes out, the engine checks it:
- every number in it must come from what its tools returned while answering (its own or a colleague's), the company's
  documents it was given, the question and conversation, or its instructions. It may appear as returned, rounded the
  way it is shown ("12.5 mln" for 12 480 000), as a total, average or count of a returned list, or calculated
  (a sum, difference, share or change) from a figure the answer itself states;
- every law article it cites must be one a law tool returned for this answer, or one the company's documents quote,
  in the same code.

Dates, times, list numbers, counts up to 10 and the years around this one are not checked. When something has no
source, the agent gets one round to fix it: get the figure with a tool, show the calculation, or take it out. If it
still fails, the answer goes out with a line naming what could not be confirmed, and the monitor lists it under
**Needs a look**. A person always gets an answer; a doubtful one says so. `AGENTCO_ANSWER_CHECK=off` in the
company's `.env` switches the check off in an emergency.

## The license

Licenses are switched off since 2026-10-20 ([licenses.md](licenses.md)): nothing is checked, so what follows applies
only once they are switched back on.

Switching off is always possible. Switching on something the license does not cover is saved, but it stays off until
a new license is installed. The page says so, and names whom to ask: the contact written in the license.

To sell more, in our office:
1. `agentco add …` in the client's folder;
2. `agentco quote`;
3. after payment, `agentco license issue`, then install the license on the client's server (docs/licenses.md).
