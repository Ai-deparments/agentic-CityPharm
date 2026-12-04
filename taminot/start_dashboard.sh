#!/usr/bin/env bash
# Дашборд агента. Открывается на http://127.0.0.1:8276
#
#   ./start_dashboard.sh                       боевая база data/taminot.db
#   ./start_dashboard.sh --db data/demo.db     любая другая
#
# Поднимает две части: счётчик на питоне (8275, отдаёт /api/state) и
# саму страницу на Next (8276). Человек открывает только 8276,
# внутрь 8275 ходит сама страница.
#
# Счётчик слушает только 127.0.0.1 и отдаёт данные только после входа
# (src/taminot/web/auth.py): на странице закупочные цены, маржа и
# остатки клиента. Страница без TAMINOT_WEB_HOST слушает все адреса
# машины — так было на маке.
#
# Порты и адрес страницы — из config/mashina.conf, если он есть
# (TAMINOT_API_PORT, TAMINOT_WEB_PORT, TAMINOT_WEB_HOST). На сервере
# там 127.0.0.1: снаружи страница открывается только через nginx с
# HTTPS. На маке файла нет — всё как раньше, 8275 и 8276.
set -euo pipefail
cd "$(dirname "$0")"
if [ -f config/mashina.conf ]; then set -a; . config/mashina.conf; set +a; fi
# Свой node в .node/ (если системный старше 20) — первым
[ -x .node/bin/node ] && PATH="$PWD/.node/bin:$PATH"
API_PORT="${TAMINOT_API_PORT:-8275}"
WEB_PORT="${TAMINOT_WEB_PORT:-8276}"
WEB_HOST="${TAMINOT_WEB_HOST:-}"

# Кто из наших слушает порт. lsof есть не везде (на сервере может не
# быть) — тогда ss; чужие процессы ни тот, ни другой не покажет и
# убить не даст, и это правильно.
port_pids() {
    if command -v lsof >/dev/null; then
        lsof -ti "TCP:$1" -sTCP:LISTEN 2>/dev/null || true
    else
        ss -ltnpH "sport = :$1" 2>/dev/null | grep -o 'pid=[0-9]*' | cut -d= -f2 || true
    fi
}

PY=.venv/bin/python
[ -x "$PY" ] || PY=python3

DB="data/taminot.db"
ARGS=("$@")
for i in "${!ARGS[@]}"; do
    if [ "${ARGS[$i]}" = "--db" ] && [ $((i+1)) -lt ${#ARGS[@]} ]; then
        DB="${ARGS[$((i+1))]}"
    fi
done

if [ ! -f "$DB" ]; then
    echo "Базы $DB нет. Страница откроется и честно скажет, что считать не на чем."
    echo
    echo "  собрать демо-базу:   scripts/ask.sh sync   (пока учёт не подключён — это демо)"
    echo
fi

mkdir -p logs

# Счётчик. В фоне: страница ходит к нему, человек — нет.
for pid in $(port_pids "$API_PORT"); do kill "$pid" 2>/dev/null; done
nohup "$PY" -m src.taminot.web.server --port "$API_PORT" "$@" >> logs/dashboard-api.log 2>&1 &
api_pid=$!
echo "счётчик:  http://127.0.0.1:$API_PORT  (pid $api_pid, лог logs/dashboard-api.log)"

# Гасим счётчик вместе со страницей: оставленный в фоне питон держит
# порт, и следующий запуск падает на «address already in use».
web_pid=""
trap 'kill "$api_pid" $web_pid 2>/dev/null' EXIT INT TERM

cd ui
[ -d node_modules ] || npm install
# Адрес счётчика Next вшивает при сборке: сменили порт — пересобрать
[ -d .next ] || TAMINOT_API="http://127.0.0.1:$API_PORT" npm run build

for pid in $(port_pids "$WEB_PORT"); do kill "$pid" 2>/dev/null; done
echo "страница: http://${WEB_HOST:-127.0.0.1}:$WEB_PORT"
echo "Ctrl+C — остановить обе части"
# Страница — в фоне и wait, а не на переднем плане: сигнал остановки
# (systemd, launchd) bash обрабатывает только между командами, и с
# next на переднем плане ловушка ждала бы его выхода — служба висела
# до SIGKILL, а обе части оставались сиротами.
if [ -n "$WEB_HOST" ]; then
    npx next start -p "$WEB_PORT" -H "$WEB_HOST" &
else
    npx next start -p "$WEB_PORT" &
fi
web_pid=$!
wait "$web_pid"
