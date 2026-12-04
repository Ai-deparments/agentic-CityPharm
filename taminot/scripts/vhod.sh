#!/usr/bin/env bash
# Вход в дашборд City Pharm — Taʼminot: ссылка, логины и пароли. Запускать самому.
#
#   scripts/vhod.sh               ссылка и все сохранённые логины с паролями
#   scripts/vhod.sh novyy ИМЯ     завести вход ИМЯ с новым паролем и показать его
#   scripts/vhod.sh udalit ИМЯ    убрать вход ИМЯ (его вход перестанет работать сразу)
#
# Пароли в открытом виде лежат только в .secrets/dashboard_*.txt (права
# 600, вне git): первая строка — логин, вторая — пароль. В .dashboard/
# хранятся только хеши, по ним пароль не восстановить.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3
PORT=8276
AUTH() { PYTHONPATH=src "$PY" -m taminot.web.auth "$@"; }

case "${1:-}" in
  novyy)
    imya="${2:-}"
    [ -n "$imya" ] || { echo "Как назвать вход? scripts/vhod.sh novyy ИМЯ"; exit 2; }
    out="$(AUTH set "$imya" --gen)" || exit 1
    parol="$(printf '%s\n' "$out" | sed -n 's/^Пароль (показываю один раз): //p')"
    [ -n "$parol" ] || { echo "$out"; exit 1; }
    mkdir -p .secrets && chmod 700 .secrets
    f=".secrets/dashboard_${imya}.txt"
    ( umask 077; printf '%s\n%s\n' "$imya" "$parol" > "$f" )
    echo "Вход «$imya» заведён. Пароль сохранён в $f"
    ;;
  udalit)
    imya="${2:-}"
    [ -n "$imya" ] || { echo "Кого убрать? scripts/vhod.sh udalit ИМЯ"; exit 2; }
    AUTH remove "$imya" || exit 1
    rm -f ".secrets/dashboard_${imya}.txt"
    exit 0
    ;;
  "") ;;
  *) sed -n '2,10p' "$0"; exit 2;;
esac

ip="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"
echo "Дашборд City Pharm — Taʼminot"
echo "  на этом Mac:     http://localhost:$PORT"
[ -n "$ip" ] && echo "  в той же сети:   http://$ip:$PORT"
curl -s -o /dev/null -m 3 "http://127.0.0.1:$PORT/" || echo "  (сейчас не запущен: ./start_dashboard.sh)"
echo
shopt -s nullglob
for f in .secrets/dashboard_*.txt; do
  login="$(sed -n 1p "$f")"; parol="$(sed -n 2p "$f")"
  echo "  логин: $login   пароль: $parol"
done
echo
echo "Все входы дашборда: $(AUTH list | tr '\n' ' ')"
echo "У кого пароля нет в списке выше — его не сохраняли; заведите заново: scripts/vhod.sh novyy ИМЯ"
