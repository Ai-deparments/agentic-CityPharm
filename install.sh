#!/usr/bin/env bash
# Agent Company — one-command install, on the computer or server that will host ONE company:
#
#   git clone <this repository> agent-company && cd agent-company && ./install.sh
#
# It installs what is missing — the Python packages into ./.venv, the web pages built from frontend/ (Node 22+); PostgreSQL (and on Linux python3-venv) through apt or
# Homebrew, after asking — then starts the setup wizard: the company, the Claude API key, the Telegram bot. The wizard
# creates the company's own database, starts the company and turns auto-start on.
#
#   ./install.sh              all of the above
#   ./install.sh --web        the same, with the setup as a page in the browser (on a server: opened through an SSH
#                             tunnel, the terminal prints the command); a company's zip from the office is uploaded there
#   ./install.sh --yes        install missing system packages without asking
#   ./install.sh --no-setup   install only (then: ./bin/agentco setup)
#   ./install.sh --lang uz    any other option goes to the setup wizard
#   PYTHON=python3.12 ./install.sh    use this Python (default: the newest 3.10+ found)
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(pwd)"
OS="$(uname -s)"
YES=0; SETUP=1; ARGS=()
for a in "$@"; do
  case "$a" in
    --yes|-y) YES=1 ;;
    --no-setup) SETUP=0 ;;
    *) ARGS+=("$a") ;;
  esac
done

if [ -t 1 ]; then G=$'\033[32m'; R=$'\033[31m'; Y=$'\033[33m'; B=$'\033[1m'; N=$'\033[0m'; else G=; R=; Y=; B=; N=; fi
ok()   { printf '  %s✓%s %s\n' "$G" "$N" "$*"; }
warn() { printf '  %s!%s %s\n' "$Y" "$N" "$*"; }
fail() { printf '  %s✗%s %s\n' "$R" "$N" "$*" >&2; }

ask() {            # ask "question": yes with --yes; else the person answers (Enter = yes); no terminal = no
  [ "$YES" = 1 ] && return 0
  [ -t 0 ] || return 1
  local answer
  read -r -p "  $1 [Y/n] " answer || return 1
  case "$answer" in ""|[yY]*|[hH]a) return 0 ;; *) return 1 ;; esac
}
as_root() {        # as root directly, else through sudo (it asks for this user's password)
  if [ "$(id -u)" = 0 ]; then "$@"; elif command -v sudo >/dev/null 2>&1; then sudo "$@"; else return 1; fi
}
has_apt() { [ "$OS" = Linux ] && command -v apt-get >/dev/null 2>&1; }
apt_install() {
  as_root env DEBIAN_FRONTEND=noninteractive apt-get update -qq >/dev/null &&
    as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "$@" >/dev/null
}
pg_up() { (exec 3<>/dev/tcp/127.0.0.1/5432) 2>/dev/null; }

printf '%sAgent Company — install%s\n' "$B" "$N"

# 1. Python 3.10+ (newest first; Django 5.2 needs it: docs/decisions/015-django.md)
PY=""
find_python() {
  for c in ${PYTHON:-} python3.13 python3.12 python3.11 python3.10 python3 python; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
      PY="$(command -v "$c")"; return 0
    fi
  done
  return 1
}
if ! find_python && has_apt && ask "Python 3 is missing. Install it with apt?"; then
  apt_install python3 python3-venv || true
  find_python || true
fi
if [ -z "$PY" ]; then
  fail "Python 3.10 or newer is needed."
  case "$OS" in
    Darwin) echo "    Install it from https://www.python.org/downloads/ (or: brew install python@3.12), then run ./install.sh again." ;;
    Linux)  echo "    Install it: sudo apt update && sudo apt install -y python3 python3-venv, then run ./install.sh again." ;;
    *)      echo "    Install Python 3.10+ from https://www.python.org/downloads/, then run ./install.sh again." ;;
  esac
  exit 1
fi
VER="$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
ok "Python $VER ($PY)"

# 2. A private virtual environment in this folder
make_venv() { rm -rf .venv; "$PY" -m venv .venv >/dev/null 2>&1; }
if [ -x .venv/bin/python ] && ! .venv/bin/python -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
  warn "The virtual environment was made with an older Python: making it again with $VER."
  rm -rf .venv                                          # an older Python cannot run this version (Django 5.2)
fi
if [ ! -x .venv/bin/python ] && ! make_venv; then
  if ! { has_apt && ask "Python's venv module is missing. Install python3-venv with apt?" && apt_install python3-venv && make_venv; }; then
    rm -rf .venv
    fail "Could not create a virtual environment."
    [ "$OS" = Linux ] && echo "    Fix: sudo apt install -y python3-venv   (then run ./install.sh again)"
    exit 1
  fi
fi
ok "Virtual environment: $ROOT/.venv"

# 3. Python packages
echo "  Installing packages (1–2 minutes the first time)…"
.venv/bin/python -m pip install --quiet --disable-pip-version-check --upgrade pip >/dev/null 2>&1 || true
if ! .venv/bin/python -m pip install --quiet --disable-pip-version-check -e ".[runtime]"; then
  fail "Package install failed (see above). Check the internet connection, then run ./install.sh again."
  exit 1
fi
ok "Packages installed"
chmod +x bin/agentco
ok "Command: $ROOT/bin/agentco"

# 3b. The web pages: built here from their React sources (frontend/), never kept in git (docs/developers.md)
node_major() { node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0; }
if ! command -v node >/dev/null 2>&1 || [ "$(node_major)" -lt 22 ]; then
  fail "Node.js 22 or newer is needed to build the web pages."
  case "$OS" in
    Darwin) echo "    Install it: brew install node@22 — then ./install.sh again" ;;
    Linux)  echo "    Install it from the official archive (nodejs.org/dist, linux-x64, checked against SHASUMS256.txt) into /usr/local, or with nvm — then ./install.sh again" ;;
  esac
  exit 1
fi
echo "  Building the web pages…"
if (cd frontend && npm ci --no-audit --no-fund --loglevel=error >/dev/null && npm run build >/dev/null); then
  ok "Web pages built (Node $(node --version))"
else
  fail "The web pages did not build (cd frontend && npm ci && npm run build shows why)."
  exit 1
fi

# 4. PostgreSQL: each company keeps its data in its own database on this machine, never in this folder
BREW_PG=""
[ "$OS" = Darwin ] && command -v brew >/dev/null 2>&1 && \
  BREW_PG="$(brew list --formula 2>/dev/null | grep -E '^postgresql(@[0-9]+)?$' | tail -1 || true)"
start_pg() {
  if [ "$OS" = Darwin ]; then
    brew services start "$BREW_PG" >/dev/null 2>&1 || true
  elif command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
    as_root systemctl enable --now postgresql >/dev/null 2>&1 || true
  else
    as_root service postgresql start >/dev/null 2>&1 || true
  fi
  for _ in $(seq 1 30); do pg_up && return 0; sleep 1; done
  return 1
}
if ! pg_up; then
  if has_apt; then
    if [ ! -d /usr/lib/postgresql ] && ask "PostgreSQL (the company's database) is not installed. Install it with apt?"; then
      apt_install postgresql || warn "apt could not install PostgreSQL."
    fi
    if [ -d /usr/lib/postgresql ]; then start_pg || true; fi
  elif [ "$OS" = Darwin ] && command -v brew >/dev/null 2>&1; then
    if [ -z "$BREW_PG" ] && ask "PostgreSQL (the company's database) is not installed. Install it with Homebrew?"; then
      brew install postgresql@17 >/dev/null && BREW_PG=postgresql@17 || warn "Homebrew could not install PostgreSQL."
    fi
    if [ -n "$BREW_PG" ]; then start_pg || true; fi
  fi
fi
if pg_up; then
  ok "PostgreSQL is running"
else
  warn "PostgreSQL is not running; the setup needs it for the company's database."
  case "$OS" in
    Darwin) echo "    Install and start it: brew install postgresql@17 && brew services start postgresql@17 — then ./install.sh again" ;;
    Linux)  echo "    Install and start it: sudo apt-get install -y postgresql && sudo systemctl enable --now postgresql — then ./install.sh again" ;;
  esac
fi

# 5. ffmpeg: turns the agents' spoken answers into Telegram voice messages (docs/voice.md); without it they come as text
if command -v ffmpeg >/dev/null 2>&1; then
  ok "ffmpeg is installed (voice answers)"
elif has_apt && ask "ffmpeg (for voice answers in Telegram) is not installed. Install it with apt?"; then
  if apt_install ffmpeg; then ok "ffmpeg installed (voice answers)"; else warn "apt could not install ffmpeg: voice answers will come as text."; fi
elif [ "$OS" = Darwin ] && command -v brew >/dev/null 2>&1 && ask "ffmpeg (for voice answers in Telegram) is not installed. Install it with Homebrew?"; then
  if brew install ffmpeg >/dev/null; then ok "ffmpeg installed (voice answers)"; else warn "Homebrew could not install ffmpeg: voice answers will come as text."; fi
else
  warn "ffmpeg is not installed: voice answers come as text until it is (Linux: sudo apt-get install -y ffmpeg; macOS: brew install ffmpeg)."
fi

# 6. The company: the wizard asks for the keys, creates the database, starts the company
if [ "$SETUP" = 0 ]; then
  echo
  echo "Next: ./bin/agentco setup"
  exit 0
fi
echo
exec .venv/bin/python -m agentco setup ${ARGS[@]+"${ARGS[@]}"}
