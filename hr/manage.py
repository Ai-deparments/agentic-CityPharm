#!/usr/bin/env python
"""Django's commands for the company on this computer: `COMPANY_DIR=~/hrapp/client-x ./manage.py migrate`, `check`,
`showmigrations`, `shell`, `makemigrations` (a developer changing a model). The platform's own commands stay
`./bin/hrapp …`; accounts are seeded with `./bin/hrapp users seed`, never `createsuperuser`."""

import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hrapp.config.settings")
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
