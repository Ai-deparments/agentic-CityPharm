#!/usr/bin/env bash
# Мажлис по расписанию. Перед ним — свежая выгрузка (ask.sh sync):
# считать по вчерашним остаткам смысла нет.
#
# Дважды в день не отправит: отметка о сегодняшнем мажлисе лежит
# в logs/majlis-sent-<дата>. Повторный мажлис в группе хуже, чем
# пропущенный — люди перестают читать.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
ROOT="$PWD"
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3

TODAY=$(date +%Y-%m-%d)
MARK="logs/majlis-sent-$TODAY"
mkdir -p logs

if [ -f "$MARK" ]; then
    echo "$(date '+%F %T') мажлис сегодня уже был, пропускаю"
    exit 0
fi

echo "$(date '+%F %T') выгрузка (ask.sh sync)"
scripts/ask.sh sync || echo "   выгрузка не удалась — мажлис пойдёт по вчерашним данным, Сторож это скажет вслух"

echo "$(date '+%F %T') мажлис"
if "$PY" scripts/majlis.py --db data/taminot.db --send; then
    touch "$MARK"
    find logs -name 'majlis-sent-*' -mtime +7 -delete 2>/dev/null
else
    echo "мажлис не отправлен"
    exit 1
fi
