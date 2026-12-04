#!/usr/bin/env bash
# Расписание ежедневного мажлиса через launchd.
#
# УСТАРЕЛО с 24.10: мажлис и отчёты теперь ставит scripts/raspisanie.sh,
# а время меняется в дашборде. Здесь осталось --show и --off, чтобы снять
# старое расписание, если его включали.
#
#   scripts/majlis_schedule.sh --show   что будет поставлено (ничего не меняет)
#   scripts/majlis_schedule.sh --on     поставить на время из конфига
#   scripts/majlis_schedule.sh --off    снять
#
# Время — `majlis.time` в config/clients/<client>.yaml, по часам этого
# Mac. Не cron: launchd догоняет пропущенный запуск, когда ноутбук
# просыпается, а cron молча пропускает. Двойной отправки при этом не
# будет — scripts/majlis.py помнит, что сегодня мажлис уже ушёл.
#
# Включение — решение человека, а не этого файла: после --on группа
# каждое утро получает сообщения без чьего-либо участия.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
PY=.venv/bin/python
CLIENT="${CLIENT:-citypharm}"
LABEL="uz.citypharm.taminot.majlis"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

vremya=$("$PY" -c "import sys;sys.path.insert(0,'.')
from src.taminot.web.state import settings
print((settings('$CLIENT').get('majlis') or {}).get('time') or '09:00')")
chas=$((10#${vremya%%:*})); minuta=$((10#${vremya##*:}))

case "${1:---show}" in
  --show)
    echo "мажлис каждый день в $vremya ($CLIENT)"
    if launchctl list 2>/dev/null | grep -q "$LABEL"; then
        echo "сейчас: ВКЛЮЧЁН"
    else
        echo "сейчас: выключен"
    fi;;
  --on)
    echo "мажлис теперь в scripts/raspisanie.sh --on (время — в дашборде, «Правила»)"
    exit 1;;
  --off)
    # Метку могли поставить из другой копии проекта: чужой plist не трогаем
    if [ -f "$PLIST" ] && ! grep -q "$ROOT/" "$PLIST"; then
        echo "$PLIST поставлен другим отделом — не трогаю"; exit 1
    fi
    [ -f "$PLIST" ] && launchctl unload "$PLIST" 2>/dev/null
    rm -f "$PLIST" && echo "выключен";;
  *) echo "--show | --on | --off"; exit 2;;
esac
