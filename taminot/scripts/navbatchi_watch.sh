#!/usr/bin/env bash
# Сторож главного агента: следит, чтобы отдел не оглох молча.
#
# Имя файла осталось от дежурного: до 20.10 группу слушал отдельный
# агент-пересыльщик. Теперь слушает и отвечает главный (`boshliq`), а
# правило то же — круг прослушки держит модель, а не код.
#
#   scripts/navbatchi_watch.sh          встать на страже
#   scripts/navbatchi_watch.sh --once   один круг, для проверки
#
# Запускается из start_agents.sh рядом со слушателем кнопки.
#
# Зачем он нужен. Главный держит группу тем, что бесконечно зовёт
# `ask.sh inbox`. Но это решение языковой модели, а не цикл в коде:
# модель может посчитать работу законченной и завершить ход. Снаружи
# это выглядит как тишина — заказчик пишет в группу, и ему никто не
# отвечает. Молчаливый отказ хуже громкого, поэтому здесь сторож.
#
# Почему заново, а не `claude respawn`. respawn перезапускает сессию,
# чтобы она подхватила свежий бинарник, и что он сделает с оборванным
# кругом — не обещано. А start_agents.sh выдаёт главному тот самый
# первый приказ, с которого круг начинается. Теряется память разговора,
# но журнал группы (`ask.sh chat`) её восполняет.
#
# Два круга подряд, а не один: сразу после передачи вопроса коллеге
# главный на долю секунды бывает idle, и поднимать его в этот момент
# значило бы рубить живого.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3

GAP="${NAVBATCHI_WATCH_GAP:-45}"      # секунд между проверками
LOG="$ROOT/logs/navbatchi-watch.log"
mkdir -p "$ROOT/logs"

say() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }
# claude — с долгим токеном входа, если он лежит (scripts/claude_vhod.sh).
. scripts/claude_vhod.sh

# Печатает статус главного: busy | idle | нет
status() {
    claude agents --json 2>/dev/null | "$PY" -c 'import json,sys
try: rows=json.load(sys.stdin)
except Exception: print("нет"); raise SystemExit
for a in rows:
    if a.get("name")=="taminot-boshliq":
        print(a.get("status") or a.get("state") or "нет"); raise SystemExit
print("нет")'
}

tishina=0
pauza=0
vhod=0
say "сторож главного встал, проверка каждые ${GAP} с"

while true; do
    # Лимит подписки кончился — поднимать незачем: каждый подъём упрётся
    # в тот же лимит. limit.py сам скажет группе, какой лимит и когда
    # откроется, и вернёт 10. 02–03.11 без этого сторож поднимал главного
    # каждые полторы минуты, а группа молчала.
    "$PY" scripts/limit.py tekshir >>"$LOG" 2>&1
    if [ $? -eq 10 ]; then
        [ "$pauza" = 1 ] || say "лимит Claude закончился — главного не поднимаю до сброса"
        pauza=1; tishina=0
        [ "${1:-}" = "--once" ] && exit 0
        sleep "$GAP"; continue
    fi
    [ "$pauza" = 1 ] && say "лимит открылся, сторожу как обычно"
    pauza=0
    # Вход Claude истёк — то же самое: подъём упрётся в «Login expired».
    # claude_vhod.py один раз скажет группе и вернёт 11.
    "$PY" scripts/claude_vhod.py tekshir >>"$LOG" 2>&1
    if [ $? -eq 11 ]; then
        [ "$vhod" = 1 ] || say "вход Claude истёк — главного не поднимаю"
        vhod=1; tishina=0
        [ "${1:-}" = "--once" ] && exit 0
        sleep "$GAP"; continue
    fi
    [ "$vhod" = 1 ] && say "вход восстановлен, сторожу как обычно"
    vhod=0
    st="$(status)"
    case "$st" in
        busy|working)
            tishina=0;;
        нет)
            say "главного нет в списке сессий, поднимаю"
            ./start_agents.sh boshliq >>"$LOG" 2>&1
            tishina=0;;
        *)
            tishina=$((tishina + 1))
            if [ "$tishina" -ge 2 ]; then
                say "главный молчит второй раз подряд (статус $st), поднимаю заново"
                ids=$(claude agents --json 2>/dev/null | "$PY" -c 'import json,sys
print(" ".join(a["id"] for a in json.load(sys.stdin)
                if a.get("name")=="taminot-boshliq" and a.get("id")))')
                for id in $ids; do claude stop "$id" >/dev/null 2>&1; done
                ./start_agents.sh boshliq >>"$LOG" 2>&1
                tishina=0
            fi;;
    esac
    [ "${1:-}" = "--once" ] && exit 0
    sleep "$GAP"
done
