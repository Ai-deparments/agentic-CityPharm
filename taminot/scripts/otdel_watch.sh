#!/usr/bin/env bash
# Сторож всего отдела: следит, чтобы сессии не умирали молча.
#
#   scripts/otdel_watch.sh          встать на страже
#   scripts/otdel_watch.sh --once   один круг, для проверки
#
# Зачем он нужен, а старого сторожа дежурного мало. 19.10 в 21:48
# человек спросил в группе про продажи. Дежурный услышал за секунду и
# адресовал Аналитику — и получил «No agent named taminot-tahlilchi is
# reachable». Пять сессий из десяти к тому моменту закончились сами:
# агент доделал работу, закончил ход, сессия завершилась. Снаружи это
# не видно никак — отдел выглядит живым, пока кого-то не позовут.
#
# Последствие не «агент не ответил», а хуже: вопрос ушёл Начальнику, и
# он посчитал всё сам, не своим делом и вдвое дольше. Мёртвый коллега
# стоит человеку двух минут ожидания, и человек не понимает, почему.
#
# Поэтому сторож проверяет весь список. Поднимает пачкой: поднять
# пятерых одной командой дешевле, чем пять раз по одному.
#
# Главного (`boshliq`) сторожит отдельно `navbatchi_watch.sh` — у него
# другое правило (два пустых круга подряд, а не отсутствие в списке),
# потому что главный может быть жив, но выпасть из круга прослушки. Два
# сторожа на одну сессию дрались бы за перезапуск, поэтому здесь его нет.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3

GAP="${OTDEL_WATCH_GAP:-60}"
LOG="$ROOT/logs/otdel-watch.log"
mkdir -p "$ROOT/logs"
say() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }
# claude — с долгим токеном входа, если он лежит (scripts/claude_vhod.sh).
. scripts/claude_vhod.sh

# Список — из реестра, а не из переменной здесь: иначе новый агент
# появится в коде и молча не попадёт под охрану.
nuzhny() {
    "$PY" -c "import sys;sys.path.insert(0,'.')
from src.taminot.agents import ROSTER
print(' '.join(a.key for a in ROSTER))"
}

# «На смене» — не то же самое, что «есть в списке». Сессия в состоянии
# blocked числится в `claude agents`, но на SendMessage отвечает
# «No agent named ... is reachable» — проверено 20.10. Снаружи отдел
# при этом рапортует «10 из 10», а вопрос человека упирается в
# недостижимого коллегу. Считаем живыми только тех, кого реально
# можно позвать.
#
# Имя без приставки — через removeprefix, а не срезом [8:]: срез верен
# только для «taminot-» (8 букв). 24.10 в копии проекта с другой
# приставкой сторож из-за этого не видел живым никого и каждую минуту
# поднимал новые копии агентов — за полчаса набралось 28 сессий.
zhivye() {
    claude agents --json 2>/dev/null | "$PY" -c 'import json,sys
try: rows=json.load(sys.stdin)
except Exception: raise SystemExit
print(" ".join(a["name"].removeprefix("taminot-") for a in rows
                if (a.get("name") or "").startswith("taminot-")
                and a.get("state") != "blocked"))'
}

# Погасить зависших перед подъёмом. Имя занято мёртвой сессией, и
# start_agents.sh без этого скажет «уже поднят» и пройдёт мимо.
pogasit() {
    claude agents --json 2>/dev/null | "$PY" -c 'import json,sys
try: rows=json.load(sys.stdin)
except Exception: raise SystemExit
nuzh=set(sys.argv[1].split())
print(" ".join(a["id"] for a in rows
                if (a.get("name") or "").startswith("taminot-")
                and a.get("state") == "blocked"
                and a["name"].removeprefix("taminot-") in nuzh))' "$1"
}

pauza=0
vhod=0
say "сторож отдела встал, проверка каждые ${GAP} с"

while true; do
    # Лимит подписки кончился — поднимать незачем: каждый подъём упрётся
    # в тот же лимит. limit.py сам скажет группе, какой лимит и когда
    # откроется, и вернёт 10. 02–03.11 без этого сторож поднимал специалистов
    # каждые полторы минуты, а группа молчала.
    "$PY" scripts/limit.py tekshir >>"$LOG" 2>&1
    if [ $? -eq 10 ]; then
        [ "$pauza" = 1 ] || say "лимит Claude закончился — агентов не поднимаю до сброса"
        pauza=1
        [ "${1:-}" = "--once" ] && exit 0
        sleep "$GAP"; continue
    fi
    [ "$pauza" = 1 ] && say "лимит открылся, сторожу как обычно"
    pauza=0
    # Вход Claude истёк (или токен неверный) — поднимать тоже незачем:
    # 25–27.11 сторож поднимал специалистов ~42 раза в час, и каждый
    # подъём упирался в «Login expired». claude_vhod.py проверяет журнал
    # и пробу, один раз говорит группе и возвращает 11.
    "$PY" scripts/claude_vhod.py tekshir >>"$LOG" 2>&1
    if [ $? -eq 11 ]; then
        [ "$vhod" = 1 ] || say "вход Claude истёк — агентов не поднимаю"
        vhod=1
        [ "${1:-}" = "--once" ] && exit 0
        sleep "$GAP"; continue
    fi
    [ "$vhod" = 1 ] && say "вход восстановлен, сторожу как обычно"
    vhod=0
    est="$(zhivye)"
    propali=""
    for k in $(nuzhny); do
        case " $est " in *" $k "*) ;; *) propali="$propali $k";; esac
    done
    if [ -n "$propali" ]; then
        say "нет на смене:$propali — поднимаю"
        for id in $(pogasit "$propali"); do
            claude stop "$id" >/dev/null 2>&1 \
                && say "погашена зависшая сессия $id"
        done
        # shellcheck disable=SC2086
        ./start_agents.sh $propali >>"$LOG" 2>&1
        say "поднял:$propali"
    fi
    [ "${1:-}" = "--once" ] && exit 0
    sleep "$GAP"
done
