"""The staff web pages and their API — the monitor, the test board, Data (connections, documents, spreadsheets,
departments), Bot users, the setup page (decisions/015). Everything a page is lives here:

    static/app/       the pages themselves: React, built from frontend/ in our office (never edited by hand)
    urls.py           every address of their API, in one list
    views/            what each address answers — who may ask, the request read, the answer written:
      pages.py          the pages and their files: who may open which page
      monitor.py        /api/monitor/…, /api/org, /api/status: the monitor (read-only)
      board.py          /api/ask, /api/events: the test board
      data.py           /api/data/…: connections, documents, spreadsheets, departments
      people.py         /api/people…: the Bot users page
      setup.py          /api/setup/…: the setup page, on the server only
    services/         what the pages do, behind their views (plain Python, no requests): monitor.py (its queries are
                      apps/monitor/managers.py, on a read-only store), data.py, sheets.py, org.py (Departments),
                      people.py (Bot users), setup.py (the wizard answered on a page: WebConsole)

The server that serves them is agentco/config/server.py (`agentco ui`, `agentco setup --web`).

Each view says above it what it needs: `@methods("GET")` (core.http: another method answers 404) and
`@requires("monitor.view")` (accounts.access: 401 / 403, who asks in `request.person`); a view whose permission depends
on the address calls `guard(request, permission)`. The company and what the pages keep while the server runs (the
setup wizard, the test board's questions, the live pages) is core.site.current().
"""
