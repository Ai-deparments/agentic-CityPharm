"""Django settings for one company's server (one company per server: docs/decisions/015-django.md).

Nothing here belongs to a company. Its database, its secret key and its public address come from the company itself:
first the environment (the runtime's units set COMPANY_DIR and load the company's .env), then the company's own .env
file (COMPANY_DIR/.env, mode 600, written by hrapp/envfile.py), then company.yaml (the public address, read again
when it changes: hrapp/apps/core/middleware.py).

    COMPANY_DIR         the company's folder (company.yaml, knowledge/, sheets/, .env)
    DATABASE_URL        its PostgreSQL database (hrapp/database.py made it)
    DJANGO_SECRET_KEY   signs what Django signs (sessions' password checks, the CSRF secret's mask); never in a
                        repository or a log. Without it a random one is used and everyone signs in again after a
                        restart (`./manage.py check` warns: hrapp.W001)

Security is the platform's own, kept from the standard-library server it replaces (docs/web-access.md):
hrapp/apps/core/middleware.py (this computer only, the public address only over Caddy's HTTPS, the client's address,
the security headers, JSON-only changes, the setup page on the server only) and hrapp/apps/accounts/ (Argon2id
hashes, hashed session tokens with idle and absolute expiry, the lock after wrong passwords, permission keys).
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, unquote, urlsplit

from hrapp.envfile import read_env

PACKAGE = Path(__file__).resolve().parent.parent                 # hrapp/
COMPANY_DIR = Path(os.environ["COMPANY_DIR"]).resolve() if os.environ.get("COMPANY_DIR") else None
_COMPANY_ENV = read_env(COMPANY_DIR / ".env") if COMPANY_DIR is not None else {}


def company_setting(name: str, default: str = "") -> str:
    """A value from the environment, else from the company's .env."""
    return os.environ.get(name) or _COMPANY_ENV.get(name) or default


def database(url: str, pool: bool = True, pool_max: Optional[int] = None) -> Dict[str, Any]:
    """DATABASE_URL (postgresql://user:password@host:port/name?options=…) as an entry of DATABASES."""
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    options: Dict[str, Any] = {"connect_timeout": 10}
    for key in ("options", "sslmode", "application_name"):
        if query.get(key):
            options[key] = query[key][0]
    if pool:                                                     # psycopg_pool, as runtime/store.py uses
        size = int(pool_max or company_setting("DATABASE_POOL_MAX", "10"))
        options["pool"] = {"min_size": min(int(company_setting("DATABASE_POOL_MIN", "1")), size), "max_size": size,
                           "timeout": 30, "max_idle": 300}
    if company_setting("DATABASE_PREPARE").lower() in ("0", "off", "no", "false"):
        options["prepare_threshold"] = None             # behind PgBouncer < 1.21 in transaction mode (docs/database.md)
    return {"ENGINE": "django.db.backends.postgresql", "NAME": unquote(parts.path.lstrip("/")),
            "USER": unquote(parts.username or ""), "PASSWORD": unquote(parts.password or ""),
            "HOST": parts.hostname or "", "PORT": str(parts.port or ""), "OPTIONS": options,
            "CONN_MAX_AGE": 0, "CONN_HEALTH_CHECKS": True, "ATOMIC_REQUESTS": False}


# ---------------------------------------------------------------------------------------------------- the basics
SECRET_KEY = company_setting("DJANGO_SECRET_KEY")
SECRET_KEY_MISSING = not SECRET_KEY
if SECRET_KEY_MISSING:
    SECRET_KEY = secrets.token_urlsafe(50)                       # sessions end at a restart until the key is set
DEBUG = os.environ.get("HRAPP_DJANGO_DEBUG") == "1"            # a developer's own machine only, never a company
ALLOWED_HOSTS = ["*"]          # the Host rules are the platform's own, in core.middleware.EdgeMiddleware (first)

DATABASES = {"default": database(company_setting("DATABASE_URL"))} if company_setting("DATABASE_URL") else {
    "default": {"ENGINE": "django.db.backends.postgresql", "NAME": ""}}     # no company here: nothing to connect to
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

INSTALLED_APPS = [
    "hrapp.apps.core.backoffice.BackOfficeConfig",           # Django's admin as a read-only back office (/admin/)
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "hrapp.apps.core",            # the schema the runtime made, and what every page rests on
    "hrapp.apps.people",          # participants, their accounts on each channel, who wrote to the bots
    "hrapp.apps.conversations",   # chats, conversations, messages, runs, the inbox
    "hrapp.apps.operations",      # audit, usage, approvals, memory, follow-ups, schedules, invites
    "hrapp.apps.accounts",        # staff web accounts, roles, sessions, signing in
    "hrapp.apps.staff",           # the company's own staff list: branches' people, one Telegram account each
    "hrapp.apps.pages",           # the staff web pages and their API (the monitor, Data, Bot users, setup, …)
    "hrapp.apps.hr",              # the HR module: employees, attendance, time off, payroll, recruitment, …
]
DATABASE_ROUTERS = ["hrapp.config.databases.SiteRouter"]   # Django's own queries: the company the pages show

MIDDLEWARE = [
    "hrapp.apps.core.compress.CompressMiddleware",            # big page data and scripts gzipped (core/compress.py)
    "hrapp.apps.core.middleware.EdgeMiddleware",               # who may reach the pages, and how
    "django.middleware.security.SecurityMiddleware",
    "hrapp.apps.accounts.middleware.SessionMiddleware",        # the platform's session cookie
    "django.middleware.common.CommonMiddleware",
    "hrapp.apps.core.middleware.JsonOnlyMiddleware",           # changes to /api/… only as JSON, within a size
    "hrapp.apps.accounts.access.KeyMiddleware",               # the one-time key: no CSRF to ask of it
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "hrapp.config.urls"
WSGI_APPLICATION = "hrapp.config.wsgi.application"     # served by cheroot in our own processes (config/wsgi.py)
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": ["django.template.context_processors.request",
                                       "django.contrib.auth.context_processors.auth",
                                       "django.contrib.messages.context_processors.messages"]},
}]

# ---------------------------------------------------------------------------------------------------- signing in
AUTH_USER_MODEL = "accounts.WebUser"
AUTHENTICATION_BACKENDS = ["hrapp.apps.accounts.backends.AccountBackend"]
PASSWORD_HASHERS = ["hrapp.apps.accounts.hashers.Argon2idHasher",
                    "hrapp.apps.accounts.hashers.PHCScryptHasher"]
AUTH_PASSWORD_VALIDATORS = [{"NAME": "hrapp.apps.accounts.validators.PlatformPasswordValidator"}]
LOGIN_URL = "/login"

SESSION_ENGINE = "hrapp.apps.accounts.sessions"    # web_sessions: only a SHA-256 of each key, idle and absolute expiry
SESSION_COOKIE_NAME = "hrapp_session"              # over HTTPS `__Host-hrapp_session` (accounts.middleware)
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Strict"
SESSION_COOKIE_AGE = 7 * 24 * 3600                   # accounts.sessions.LIFETIME: from the sign-in, never extended
SESSION_SAVE_EVERY_REQUEST = False
MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"   # no cookie of its own

CSRF_USE_SESSIONS = True                             # the CSRF secret lives in the signed-in session: no cookie
CSRF_HEADER_NAME = "HTTP_X_CSRF_TOKEN"               # pages send it as X-CSRF-Token (from /api/auth/me)
CSRF_FAILURE_VIEW = "hrapp.apps.accounts.views.csrf_failure"

# ---------------------------------------------------------------------------------------------------- headers
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")   # trusted only from this computer: EdgeMiddleware
SECURE_HSTS_SECONDS = 31536000                                   # only on answers over HTTPS (through Caddy)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"           # unless HR_EMBED_FROM is set: then CSP frame-ancestors names who may frame the pages
                                   # and X-Frame-Options is not sent (core.middleware.EdgeMiddleware)

# ---------------------------------------------------------------------------------------------------- inside a platform
# The HR pages shown in a frame of the company's platform (another service of the same site), one account for both:
#   HR_SSO_KEY      the key the platform signs its sign-in links with (accounts/sso.py; at least 32 characters, else
#                   no link signs in). Never in a repository or a log
#   HR_EMBED_FROM   the platform's origins that may show the pages in a frame, separated by spaces
#                   (`https://app.example.uz http://127.0.0.1:8270`); empty: no site may (frame-ancestors 'none')
HR_SSO_KEY = company_setting("HR_SSO_KEY")
HR_EMBED_FROM = company_setting("HR_EMBED_FROM")
DATA_UPLOAD_MAX_MEMORY_SIZE = 65 * 2 ** 20           # the ceiling; each route has its own limit (core.middleware)
APPEND_SLASH = False                                 # every address is exact, as the pages call it

# ---------------------------------------------------------------------------------------------------- the rest
LANGUAGE_CODE = "en"
USE_I18N = True
TIME_ZONE = "UTC"                  # the database keeps timestamptz; the company's own day is runtime/clock.py
USE_TZ = True
STATIC_URL = "/static/"
