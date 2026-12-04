"""The client apps' HTTP API (docs/fronts.md): the company for a website's backend, a mobile app's server, a CRM, a bot
written in aiogram — anything that can send HTTP — through an API front of company.yaml. Served by the runtime, one
server per API front (agentco/runtime/http_api.py), with the same addresses and answers as before Django.

    urls.py           its addresses (a request through an API front is routed here: middleware.FrontMiddleware)
    views.py          the endpoints (django-ninja), their key and their errors
    schemas.py        what the apps send and get back, as the OpenAPI document shows it (GET /v1/openapi.json)

Who may ask whom, for whom an app may act, approvals: CompanyAPI (agentco/runtime/api.py), the same rules as the
Telegram bots. None of the web pages' rules apply here (sessions, CSRF, the one-time key): an app shows the front's key.
"""
