#!/usr/bin/env bash
# A Bot API server of our own (docs/fronts.md → Big files): Telegram's telegram-bot-api, built from its official
# source and run with --local on 127.0.0.1 under systemd, so a company's bots take and send files of up to 2000 MB
# (the cloud gives a bot 20 MB). It runs as the company's own user: it writes its files readable by itself only (0600),
# and the platform takes them from its folder as they are (a second name on the same disk, no copy). They are deleted
# after KEEP_MINUTES there; what the platform keeps stays. One company per server, as always.
#
#   sudo scripts/telegram-bot-api.sh <company user> [port]       e.g. sudo scripts/telegram-bot-api.sh agentco-tiniq
#
# api_id and api_hash (my.telegram.org → API development tools) are asked on standard input, never taken on the command
# line, and kept in /etc/telegram-bot-api/env (root, 600). REBUILD=1 builds the newest source again.
# Then, for the company (docs/fronts.md → Big files): each bot logged out of the cloud once, TELEGRAM_API_URL in the
# home folder's .env, the company restarted. This script does neither: it never touches a company or a bot.
set -euo pipefail

COMPANY_USER=${1:?"the company's system user, e.g. agentco-tiniq"}
PORT=${2:-8081}
SRC=/usr/local/src/telegram-bot-api
BIN=/usr/local/bin/telegram-bot-api
DATA=/var/lib/telegram-bot-api
ENV_FILE=/etc/telegram-bot-api/env
KEEP_MINUTES=${KEEP_MINUTES:-360}

[ "$(id -u)" = 0 ] || { echo "run it as root (sudo)" >&2; exit 1; }
id "$COMPANY_USER" >/dev/null
case "$PORT" in ''|*[!0-9]*) echo "the port is a number" >&2; exit 1;; esac

if [ ! -x "$BIN" ] || [ "${REBUILD:-}" = 1 ]; then
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q make git zlib1g-dev libssl-dev gperf cmake g++
  if [ -d "$SRC/.git" ]; then
    git -C "$SRC" pull -q --ff-only && git -C "$SRC" submodule update -q --init --recursive
  else
    git clone -q --recursive https://github.com/tdlib/telegram-bot-api.git "$SRC"
  fi
  # TDLib takes a lot of memory to build (about 2 GB a compiler): capped, slow and last in line, so the company's
  # runtime on this machine is never pushed out. About an hour on 4 cores.
  systemd-run --wait --pipe --collect --unit=telegram-bot-api-build -p MemoryMax=4500M -p MemorySwapMax=2G \
    -p Nice=19 -p IOSchedulingClass=idle /bin/bash -c "cd '$SRC' && rm -rf build && mkdir build && cd build \
      && cmake -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX:PATH=/usr/local .. && cmake --build . --target install -j2"
fi
"$BIN" --version

install -d -o "$COMPANY_USER" -g "$COMPANY_USER" -m 700 "$DATA" "$DATA/tmp"
install -d -m 700 /etc/telegram-bot-api
if [ ! -s "$ENV_FILE" ]; then
  read -r -p "api_id: " API_ID
  read -r -s -p "api_hash: " API_HASH
  echo
  case "$API_ID" in ''|*[!0-9]*) echo "api_id is a number" >&2; exit 1;; esac
  case "$API_HASH" in *[!0-9a-f]*|'') echo "api_hash is 32 hex characters" >&2; exit 1;; esac
  (umask 077 && printf 'TELEGRAM_API_ID=%s\nTELEGRAM_API_HASH=%s\n' "$API_ID" "$API_HASH" > "$ENV_FILE")
fi
chown root:root "$ENV_FILE"
chmod 600 "$ENV_FILE"

cat > /etc/systemd/system/telegram-bot-api.service <<EOF
[Unit]
Description=Telegram Bot API server of our own (--local: files up to 2000 MB), 127.0.0.1:$PORT
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$COMPANY_USER
Group=$COMPANY_USER
EnvironmentFile=$ENV_FILE
UMask=0077
ExecStart=$BIN --local --http-ip-address=127.0.0.1 --http-port=$PORT --dir=$DATA --temp-dir=$DATA/tmp --verbosity=1
Restart=always
RestartSec=5
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=$DATA

[Install]
WantedBy=multi-user.target
EOF

# Files given to bots: deleted after KEEP_MINUTES (the platform has copied what it keeps); the bots' own state
# (td.binlog, its database: two levels down) is never touched.
cat > /etc/systemd/system/telegram-bot-api-tidy.service <<EOF
[Unit]
Description=Telegram Bot API server: files older than $KEEP_MINUTES minutes deleted

[Service]
Type=oneshot
ExecStart=/usr/bin/find $DATA -mindepth 3 -type f -mmin +$KEEP_MINUTES -delete
EOF
cat > /etc/systemd/system/telegram-bot-api-tidy.timer <<EOF
[Unit]
Description=Telegram Bot API server: old files deleted every hour

[Timer]
OnCalendar=hourly
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now telegram-bot-api.service telegram-bot-api-tidy.timer
systemctl restart telegram-bot-api.service
sleep 2
systemctl is-active telegram-bot-api.service
echo "Ready: http://127.0.0.1:$PORT. Next, for the company (docs/fronts.md → Big files): log each bot out of the cloud"
echo "once, put TELEGRAM_API_URL=http://127.0.0.1:$PORT in its home folder's .env, restart it."
