# Architecture decisions

Short records of decisions that shape the platform: the context, what was decided, what else was considered and why
not, what it costs, and when to look at it again. A decision is changed by a new record that supersedes the old one,
never by editing history.

| # | Decision | Status |
|---|---|---|
| [001](001-one-database-per-company.md) | One PostgreSQL database per company, on the company's own server | accepted |
| [002](002-conversation-data-model.md) | The conversation data model: participants, identities, chats, conversations, messages, runs | accepted |
| [003](003-monthly-partitions-for-messages.md) | Messages partitioned by month; retention drops months | superseded by 008 |
| [004](004-pool-and-versioned-migrations.md) | A connection pool and versioned migrations | accepted |
| [005](005-delivery-guarantees.md) | Journal before answering; never redo work with side effects; idempotent API | accepted |
| [006](006-agent-memory-from-the-database.md) | Agents remember through the database: a cache-friendly window plus search | accepted |
| [007](007-one-runtime-scaling-and-availability.md) | One runtime per company; how it scales and fails over | accepted |
| [008](008-messages-in-one-table.md) | Messages in one plain table, not monthly partitions | accepted |
| [009](009-the-company-keeps-its-messages.md) | The company keeps its people's messages and reviews them through views | accepted (point 4 revisited by 010) |
| [010](010-a-monitoring-page.md) | A read-only monitoring page in `agentco ui`: who asks what, how it is answered, live | accepted |
| [011](011-web-accounts-and-access.md) | Web accounts, roles and sign-in: one mechanism for staff and (later) Telegram users, kept apart | accepted (the HTTPS step: 013) |
| [012](012-spreadsheets-as-a-data-source.md) | Spreadsheets as a data source: the company's files answer the contracts, read where they are | accepted |
| [013](013-the-web-pages-always-on-and-online.md) | The web pages always on, and at the company's own HTTPS address: only signed-in staff there, setup stays on the server | accepted |
| [014](014-agents-answer-from-their-sources.md) | Agents answer from their sources (`answers_from`: company, law, web), checked in code before an answer goes out | accepted |
| [015](015-django.md) | Django as the application framework: models own the tables, every security rule kept, in five phases | accepted (phases 1–3 done) |
| [016](016-two-server-installs.md) | Two servers: the company's data in its database on its own server, our code on ours, a copy in memory | accepted |
