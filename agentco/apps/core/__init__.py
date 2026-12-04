"""What every page and every table rests on (docs/decisions/015-django.md):

    migrations/0001_legacy_schema.py   the schema the runtime made before Django (agentco/runtime/migrations/*.sql)
    middleware.py                      who may reach the pages and how: the platform's security rules for every view
    http.py                            JSON answers in the shape the pages read; the request's language
    db.py                              small helpers for model constraints (CHECKs)
    backoffice.py                      the Django admin as a read-only back office
    checks.py                          `./manage.py check` warnings (agentco.W…)
"""
