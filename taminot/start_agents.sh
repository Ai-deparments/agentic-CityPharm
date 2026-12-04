#!/usr/bin/env bash
# Поднять весь отдел снабжения: главный агент и четыре специалиста —
# пять постоянных сессий Claude Code — плюс слушатель кнопки.
#
#   ./start_agents.sh            поднять всех
#   ./start_agents.sh --status   кто жив
#   ./start_agents.sh --stop     погасить
#   ./start_agents.sh boshliq    поднять одного
#
# Это не `claude -p`. Каждый агент — живая сессия (`claude --bg`): она
# помнит разговор, её видно в `claude agents`, к ней можно подсесть
# через `claude attach <имя>`. Сессии видят друг друга и переписываются
# между собой — отсюда и мажлис.
set -uo pipefail
cd "$(dirname "$0")" || exit 1
# Канал Telegram окна, из которого подняли отдел, агентам не передаём:
# 24.10 сессии унаследовали TELEGRAM_STATE_DIR и забрали бота этого окна.
# Сторожа запускаются отсюда же и наследуют уже чистое окружение.
unset TELEGRAM_STATE_DIR
ROOT="$PWD"
# Настройки машины без ключей (сервер): ящик отделов, база склада, порты.
# Сессии, сторожа и кнопка наследуют их отсюда. На маке файла нет.
if [ -f config/mashina.conf ]; then set -a; . config/mashina.conf; set +a; fi
# Долгий токен входа Claude (.secrets/claude-oauth-token), если он лежит:
# claude ниже — функция, она кладёт токен только в окружение самого
# claude. Нет файла — обычный вход, как раньше. Подробно в claude_vhod.py.
. scripts/claude_vhod.sh

PY=.venv/bin/python
[ -x "$PY" ] || PY=python3

# Главный поднимается последним: он сразу встаёт на входящие и может
# позвать коллегу, а к этому моменту коллеги должны быть на связи.
# Список — из реестра, а не руками: иначе удалённый агент продолжал бы
# подниматься, а новый молча не поднимался бы.
AGENTS=($("$PY" -c "import sys;sys.path.insert(0,'.')
from src.taminot.agents import BOSHLIQ, ROSTER
print(' '.join([a.key for a in ROSTER] + [BOSHLIQ.key]))"))

name_of() { echo "taminot-$1"; }

case "${1:-}" in
  --status)
      echo "═══ сессии отдела ═══"
      claude agents --json 2>/dev/null \
        | "$PY" -c 'import json,sys
rows=[a for a in json.load(sys.stdin) if str(a.get("name","")).startswith("taminot-")]
if not rows: print("  никого не поднято"); sys.exit()
for a in rows:
    print("  %-22s %-10s %s" % (a.get("name"), a.get("state", a.get("status","?")), a.get("id","")))' \
        || echo "  claude agents недоступен"
      echo
      echo "═══ сторож главного ═══"
      if pgrep -f "$ROOT/scripts/navbatchi_watch.sh" >/dev/null; then
          echo "  на страже, pid $(pgrep -f "$ROOT/scripts/navbatchi_watch.sh" | tr '\n' ' ')"
      else
          echo "  НЕ запущен — если главный оборвёт круг, группа оглохнет молча"
      fi
      echo
      echo "═══ сторож отдела ═══"
      if pgrep -f "$ROOT/scripts/otdel_watch.sh" >/dev/null; then
          echo "  на страже, pid $(pgrep -f "$ROOT/scripts/otdel_watch.sh" | tr '\n' ' ')"
      else
          echo "  НЕ запущен — упавшие агенты никто не поднимет, и узнаешь"
          echo "  об этом только когда к такому агенту обратятся"
      fi
      echo
      echo "═══ слушатель кнопки ═══"
      if pgrep -f "$ROOT/scripts/button_worker.py" >/dev/null; then
          echo "  работает, pid $(pgrep -f "$ROOT/scripts/button_worker.py" | tr '\n' ' ')"
      else
          echo "  не запущен"
      fi
      echo
      echo "═══ дашборд ═══"
      for port in "${TAMINOT_API_PORT:-3300}" "${TAMINOT_WEB_PORT:-3400}"; do
          code=$(curl -s -o /dev/null -m 2 -w "%{http_code}" \
                 "http://127.0.0.1:$port/" 2>/dev/null)
          if [ "$code" = "200" ]; then
              echo "  порт $port отвечает"
          else
              echo "  порт $port молчит — ./start_dashboard.sh"
          fi
      done
      exit 0;;
  --stop)
      # claude stop понимает id, а не имя: по имени он молча ничего не
      # гасит, и сессии остаются висеть. Поэтому сначала достаём id.
      ids=$(claude agents --json 2>/dev/null | "$PY" -c 'import json,sys
print(" ".join(a["id"] for a in json.load(sys.stdin)
                if str(a.get("name","")).startswith("taminot-")))')
      for id in $ids; do
          claude stop "$id" >/dev/null 2>&1 && echo "погашен $id"
      done
      [ -z "$ids" ] && echo "сессий отдела не найдено"
      # Гасим по PID, не по шаблону: pkill -f однажды убил чужой процесс.
      for pid in $(pgrep -f "$ROOT/scripts/button_worker.py"); do
          kill "$pid" && echo "слушатель кнопки остановлен, pid $pid"
      done
      # Сторожа гасим раньше главного по смыслу, но порядок тут не
      # важен: он проверяет раз в 45 секунд и успеет увидеть --stop.
      for pid in $(pgrep -f "$ROOT/scripts/navbatchi_watch.sh"); do
          kill "$pid" && echo "сторож главного остановлен, pid $pid"
      done
      for pid in $(pgrep -f "$ROOT/scripts/otdel_watch.sh"); do
          kill "$pid" && echo "сторож отдела остановлен, pid $pid"
      done
      exit 0;;
  "") only_one=no;;
  # Несколько имён подряд: сторож отдела поднимает упавших пачкой, а
  # пять запусков по одному это пять пересборок персон и пять обходов
  # `claude agents`. Одной командой — один обход.
  *)  AGENTS=("$@"); only_one=yes;;
esac

# Персоны и права пересобираются каждый раз: источник правды — реестр
# в коде. Права личные: каждому агенту открыт его собственный модуль,
# чтобы он не вставал посреди работы с просьбой разрешить правку. За
# клиентским столом человека рядом не будет.
"$PY" scripts/make_personas.py >/dev/null || exit 1
"$PY" scripts/make_settings.py >/dev/null || exit 1

started=0
for a in "${AGENTS[@]}"; do
    nm="$(name_of "$a")"
    dir="$ROOT/agents/$a"
    [ -d "$dir" ] || { echo "нет папки $dir — пропускаю"; continue; }

    # Не grep по имени: сессия в состоянии blocked тоже содержит своё
    # имя в выводе, но позвать её нельзя. Пропустить такую значит
    # оставить дыру в отделе и считать её закрытой.
    # Смотрим все сессии с этим именем, а не первую: первой в списке
    # бывает старая зависшая, и тогда живую копию поднимали бы ещё раз.
    sost=$(claude agents --json 2>/dev/null | "$PY" -c 'import json,sys
try: rows=json.load(sys.stdin)
except Exception: raise SystemExit
st=[a.get("state") or "-" for a in rows if a.get("name") == sys.argv[1]]
print("live" if any(s != "blocked" for s in st) else ("blocked" if st else ""))' "$nm")
    if [ "$sost" = "live" ]; then
        echo "уже поднят: $nm"
        continue
    fi

    # --add-dir нужен, чтобы агент читал код и базу проекта, живя в своей папке.
    # --settings снимает вопрос «включить MCP-серверы проекта?»: без него
    # каждая новая сессия встаёт на этом диалоге и висит, а живой агент
    # висеть не должен. Там же закрыты push, commit и правка кода.
    # Главному нужен другой первый приказ: специалисты ждут, когда их
    # позовут, а он сразу встаёт на входящие и больше не останавливается.
    # ListAgents ему не нужен на старте: это лишний ход до первого
    # ответа, а кто упал, он узнает из отказа SendMessage.
    if [ "$a" = "boshliq" ]; then
        prompt="Ты на смене. Прочитай свой CLAUDE.md и корневой CLAUDE.md проекта. \
Дальше встань на круг и не сходи с него: зови $ROOT/scripts/ask.sh inbox с \
timeout 600000, отвечай на сообщения сам, и что бы он ни вернул — пусто или \
сообщение — после обработки зови его снова. Круг не должен прерываться: если ты \
закончишь ход, отдел оглохнет и заказчик будет писать в пустоту."
    else
        prompt="Ты на смене. Прочитай свой CLAUDE.md и корневой CLAUDE.md проекта и жди. \
Ничего не отправляй в группу, пока тебя не позовут или пока не начнётся мажлис. \
Когда главный агент передаст тебе вопрос человека — ответь в группу сам, \
своим ботом: $ROOT/scripts/say.py $a \"текст\". Когда он спросит для себя — \
ответь ему SendMessage на taminot-boshliq."
    fi
    effort=$("$PY" -c "import sys;sys.path.insert(0,'.')
from src.taminot.agents import BOSHLIQ, BY_KEY
a=BY_KEY.get(sys.argv[1]) or (BOSHLIQ if sys.argv[1]==BOSHLIQ.key else None)
print(a.effort if a else 'medium')" "$a")

    # Только личные настройки. Общий agents/settings.json — шаблон с
    # {ROOT} вместо путей, сам по себе он ничего не разрешает; а если
    # генератор упал, мы до сюда не дошли (exit выше).
    nastr="$dir/settings.json"

    ( cd "$dir" && claude --bg -n "$nm" --add-dir "$ROOT" \
        --effort "$effort" --settings "$nastr" "$prompt" \
        >/dev/null 2>&1 ) && { echo "поднят: $nm"; started=$((started+1)); } \
        || echo "НЕ поднялся: $nm"
done

if ! pgrep -f "$ROOT/scripts/button_worker.py" >/dev/null; then
    mkdir -p logs
    nohup "$PY" "$ROOT/scripts/button_worker.py" >> logs/button.log 2>&1 &
    echo "слушатель кнопки запущен, pid $!"
fi

# Сторож главного. Запускается только когда поднимают весь отдел:
# при ./start_agents.sh boshliq его зовёт сам сторож, и второй
# экземпляр начал бы драться с первым за перезапуск.
if [ "$only_one" = "no" ] && ! pgrep -f "$ROOT/scripts/navbatchi_watch.sh" >/dev/null; then
    nohup "$ROOT/scripts/navbatchi_watch.sh" >> logs/navbatchi-watch.log 2>&1 &
    echo "сторож главного запущен, pid $!"
fi

# Сторож всего отдела. Та же оговорка про only_one, и по той же
# причине: он сам зовёт start_agents.sh со списком упавших, и запуск
# второго экземпляра отсюда означал бы двух сторожей на один отдел.
if [ "$only_one" = "no" ] && ! pgrep -f "$ROOT/scripts/otdel_watch.sh" >/dev/null; then
    nohup "$ROOT/scripts/otdel_watch.sh" >> logs/otdel-watch.log 2>&1 &
    echo "сторож отдела запущен, pid $!"
fi

echo
echo "поднято сессий: $started"
echo "  claude agents            — кто жив"
echo "  claude attach taminot-boshliq  — подсесть к главному"
echo "  ./start_agents.sh --stop — погасить всех"
