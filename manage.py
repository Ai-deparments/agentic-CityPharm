#!/usr/bin/env python
"""Django's commands for the company on this computer: `COMPANY_DIR=~/agentco/client-x ./manage.py migrate`, `check`,
`showmigrations`, `shell`, `makemigrations` (a developer changing a model). The platform's own commands stay
`./bin/agentco …`; accounts are seeded with `./bin/agentco users seed`, never `createsuperuser`."""

import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "agentco.config.settings")
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
