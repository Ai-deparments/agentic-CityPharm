"""Django settings for the tests: the platform's own settings (agentco/config/settings.py) on a throwaway database that
pytest-django makes for the run (from the core.0001 migration, so the runtime's SQL schema is what it tests) and drops
afterwards, with a fixed secret key and no connection pool."""

import os
import uuid

from agentco.config.settings import *  # noqa: F401,F403
from agentco.config.settings import database

SERVER = os.environ.get("AGENTCO_TEST_DATABASE_URL", "postgresql://127.0.0.1:5432/postgres")
RUN = uuid.uuid4().hex[:10]
# `default` names a database that is never made, so a test reaching it by mistake fails at once; pytest-django makes
# the TEST one for the tests marked django_db. The runtime's own Stores have aliases of their own (scratch schemas).
DATABASES = {"default": {**database(SERVER, pool=False), "NAME": f"agentco_django_unused_{RUN}",
                         "TEST": {"NAME": f"agentco_django_test_{RUN}"}}}
SECRET_KEY = "tests-only-" + "x" * 40
SECRET_KEY_MISSING = False
