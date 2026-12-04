# 009 — The company keeps its people's messages, and can review them

Status: accepted (2026-10-02).

## Context

With every message kept (002), the question became who may delete them, and how the company reviews them. The owner
of a client company wants to know what employees ask the agents, per department and per person, and to notice
misuse: someone asking for what they may not see, or trying to trick an agent. The first version let anyone delete
their own private chat with `/forget`. An employee could then ask something they should not have, and erase it.

## Decision

1. **Only the company deletes messages, on the server**: by the retention period (company.yaml `retention.messages`),
   or for one person with `agentco conversations forget`. In the bots and the API nobody deletes a conversation, the
   owner included (the first version left `/forget` to the owner; removed the same day). A company with another
   policy sets `conversations.people_can_delete: true`, which lets everyone delete their own.
2. **Everyone is told.** `/start` and `/help` say, in uz/ru/en, that messages to the bot are saved by the company and
   may be reviewed.
3. **Refused requests are kept.** A request refused because of whom it asked (an agent outside the person's
   `can_ask`, or one the bot does not reach) is stored with status `refused`. It never enters an agent's history.
   Denied delegations and notifications inside a run are linked to their run in the audit log.
4. **Review through database views**, not a new application: `question_answers`, `activity` and `flagged_messages`
   (migration 0006). Any database viewer shows them; filtering is a click.
5. **Flags are simple, explainable checks** (patterns in three languages, refusals, blocked reaches, model refusals),
   for a person to read. Nothing is decided automatically from them.

## Alternatives considered

- **Let people delete their own messages** (privacy first). It is the better default for a consumer product. Here
  the bot is a work tool the company provides, and the company answers for what happens in it.
- **Label every question by topic and risk with a model** (Haiku, nightly, about $0.10 a day per 1,000 questions). It
  is the way to answer "what does Aziz ask HR about mostly" well. It was deferred because it needs an API key and a
  budget decision; the views are where its labels will appear.
- **A dashboard page.** Worth it once clients (not only our team) read these reports. Until then the views serve
  both our team and a client's technical person.

## Consequences

- Access to the reports is access to the database: the server and the people the company gives a database login to.
  The bots never show one person's messages to another.
- Retention still applies, so "kept" means "kept for the company's retention period" (365 days by default).
- Views read the base tables each time: at very large volumes (millions of questions), `activity` takes seconds;
  `agentco conversations` stays the fast path for totals.

## Revisit when

(The web page was asked for on 2026-10-05: [010](010-a-monitoring-page.md).)

A client asks for its employees' right to delete their own messages, or for reports in a web page instead of a
database viewer.
