#!/usr/bin/env bash
# Единственная команда, которой агент считает. Запускается из любой папки.
#
#   scripts/ask.sh order      что кончается и сколько заказать
#   scripts/ask.sh quality    можно ли доверять данным
#   scripts/ask.sh abc        кто приносит деньги
#   scripts/ask.sh dead       где заморожены деньги
#   scripts/ask.sh savdo ДАТА1 [ДАТА2] [--nuqta ФИЛИАЛ] [--top N]
#                             продажи за период по снимку учёта: выручка, шт, прибыль,
#                             филиалы, топ товаров, сравнение с прошлым таким же периодом
#   scripts/ask.sh esli ТОВАР [N] [--cena X]   что будет, если купить N штук
#                             (без N — сколько велит формула)
#   scripts/ask.sh team       кто в отделе на смене
#   scripts/ask.sh suppliers  все поставщики: сколько купили, как часто, долг
#   scripts/ask.sh prices     что подорожало и референтные (минимальные) цены
#   scripts/ask.sh debts      кто кому должен: мы поставщикам и поставщики нам
#   scripts/ask.sh sync       выгрузка из учёта + сверка заказов с приходом (пока учёт
#                             не подключён — пересобирает демо-базу, ingest/demo.py)
#   scripts/ask.sh zakaz      заказы после «да»: где они, что опаздывает, срок, платежи
#                             (подробно: scripts/ask.sh zakaz help)
#   scripts/ask.sh zakaz karta N    карточка черновика N с кнопками «Утвердить/Отклонить» в группу
#   scripts/ask.sh zakaz miqdor N СТРОКА ШТ --kto ID --msg M   поправить штуки в черновике
#                             (не утверждает: новая карточка в группу, «да» — кнопкой человека)
#   scripts/ask.sh schema     какие данные вообще есть в базе
#   scripts/ask.sh sql "..."  свой SELECT, если нужен нестандартный разрез
#   scripts/ask.sh majlis     весь мажлис, без отправки
#   scripts/ask.sh document   собрать заявку (файлы в data/documents/)
#   scripts/ask.sh excel dead|order|abc   список целиком в Excel (data/documents/)
#   scripts/ask.sh excel sql "SELECT ..." --nom ИМЯ   любой свой разрез в Excel
#   scripts/ask.sh hisobot [set|off|on|reset ОТЧЁТ [ЧЧ:ММ] --kto ИМЯ]   расписание отчётов из группы
#   scripts/ask.sh jadval [list | on|off ОТЧЁТ | time ОТЧЁТ ЧЧ:ММ] --kto ИМЯ   то же (вкл/выкл, время)
#   scripts/ask.sh document --lang uz   то же, бланк по-узбекски
#   scripts/ask.sh document --postavshik  заказ поставщику, без нашей кухни
#   scripts/ask.sh test       прогнать тесты после правки своего кода
#   scripts/ask.sh fayl oqi|ajrat|csv|skachat ...   присланный файл: прочитать, разбить
#   scripts/ask.sh pochta close ID "ответ"   закрыть письмо другого отдела
#   scripts/ask.sh inbox      ждать входящих из группы (только главный)
#   scripts/ask.sh chat [N]   последние N реплик группы — чей вопрос про «эти»
#   scripts/ask.sh masul КТО "..."  сказать ответственному: упало, чужой, нужен человек
#
# Почему не питоновский однострочник в CLAUDE.md агента: составную
# команду «cd X && python -c ...» правила разрешений не покрывают, и
# агент молча вставал на запросе доступа. Одна команда — одно правило.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
# Настройки машины без ключей (на сервере — общий ящик отделов и база
# склада): «pochta» зовёт pochta.py напрямую, мимо load_env.
if [ -f config/mashina.conf ]; then set -a; . config/mashina.conf; set +a; fi
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3
DB="${TAMINOT_DB:-data/taminot.db}"

# Первой строкой — на какое время данные (src/taminot/ingest/svezhest.py):
# демо или настоящая выгрузка и когда она была. Сбой метки расчёт не
# останавливает. Учёт клиента ещё не подключён — «живого» чтения нет.
svezhest() { "$PY" -m src.taminot.ingest.svezhest --db "$DB" --tiho 2>/dev/null || true; }

case "${1:-}" in
  order)   svezhest; "$PY" -c "import sys;sys.path.insert(0,'.')
from src.taminot.jobs import analyze
from src.taminot.core.order import terms
from src.taminot.web.state import settings
print(analyze.morning_order('$DB', *terms(settings('${CLIENT:-citypharm}'))).text)";;
  quality) svezhest; "$PY" -c "import sys;sys.path.insert(0,'.')
from src.taminot.jobs import analyze
print(analyze.data_quality('$DB').text)";;
  abc)     svezhest; "$PY" -c "import sys;sys.path.insert(0,'.')
from src.taminot.jobs import analyze
print(analyze.abc_report('$DB').text)";;
  dead)    svezhest; "$PY" -c "import sys;sys.path.insert(0,'.')
from src.taminot.jobs import analyze
print(analyze.dead_stock('$DB').text)";;
  suppliers|prices|debts) svezhest; "$PY" scripts/postavshiki.py "$1" "$DB";;
  sync)
    # Источник — config/clients/<client>.yaml: source. Пока demo: учётная
    # система клиента не известна, настоящего адаптера нет (README).
    src_kind="$("$PY" -c "import sys;sys.path.insert(0,'.')
from src.taminot.web.state import settings
print(settings('${CLIENT:-citypharm}').get('source') or 'demo')" 2>/dev/null)"
    if [ "$src_kind" != "demo" ]; then
        echo "Источник «$src_kind» в config/clients/${CLIENT:-citypharm}.yaml указан, но адаптера src/taminot/ingest/$src_kind.py ещё нет."
        exit 2
    fi
    "$PY" -m src.taminot.ingest.demo --db "$DB" && "$PY" -c "import sys;sys.path.insert(0,'.')
from src.taminot.jobs import posle_sync
print(posle_sync.run('$DB'))";;
  zakaz)   shift; svezhest; "$PY" scripts/zakaz.py --db "$DB" "$@";;
  excel)   shift; svezhest; "$PY" scripts/excel.py --db "$DB" "$@";;   # ro'yxat → Excel в data/documents/
  hisobot|jadval) shift; "$PY" scripts/hisobot.py "$@";;   # qaysi hisobot qachon — guruhdan
  esli)    shift; svezhest; "$PY" scripts/esli.py --db "$DB" "$@";;
  savdo|sales) shift; svezhest; "$PY" scripts/savdo.py --db "$DB" "$@";;   # продажи за период
  team)    "$PY" -c "import sys;sys.path.insert(0,'.')
from src.taminot.web.state import team
t=team()
print('на смене %d из %d' % (t['alive'], len(t['members'])))
for m in t['members']:
    print('  %-2s %-28s %-22s %s' % (m['emoji'], m['name_uz'], m['name_ru'],
          'ждёт данных' if m['blocked'] else ('на смене' if m['live'] else 'не поднят')))";;
  schema)
    # Агенту, которому «нечем считать», надо уметь самому проверить,
    # не появились ли данные. Без этого он лезет в sqlite3 напрямую,
    # упирается в разрешения и молча встаёт — так и случилось 19.10.
    "$PY" -c "import sqlite3,sys
sys.path.insert(0,'.')
con=sqlite3.connect('$DB')
rows=con.execute(\"SELECT name FROM sqlite_master WHERE type='table' ORDER BY name\").fetchall()
if not rows: print('база пустая или её нет:', '$DB'); sys.exit()
print('%-26s %10s  %s' % ('таблица','строк','период'))
for (t,) in rows:
    n=con.execute('SELECT COUNT(*) FROM \"%s\"' % t).fetchone()[0]
    span=''
    cols=[c[1] for c in con.execute('PRAGMA table_info(\"%s\")' % t)]
    for c in cols:
        if 'date' in c.lower():
            a,b=con.execute('SELECT MIN(\"%s\"),MAX(\"%s\") FROM \"%s\"'%(c,c,t)).fetchone()
            if a: span='%s: %s … %s'%(c,a,b)
            break
    print('%-26s %10d  %s' % (t,n,span))
    pass
if '$DB' and __import__('os').path.exists('$DB.demo'): print(); print('Это демо-база (ingest/demo.py): учёт клиента ещё не подключён.')";;
  sql)
    # Только чтение: писать в учётную систему и в свою базу агент не
    # должен, это закон 1 и 2. Проверка грубая, но её достаточно —
    # агент не противник, он просто не должен мочь испортить данные.
    q="${2:-}"
    case "$(echo "$q" | tr 'A-Z' 'a-z' | sed 's/^[[:space:]]*//')" in
      select*|with*|"pragma table_info"*) ;;
      *) echo "можно только SELECT (или PRAGMA table_info(таблица)). Запрос был: $q"; exit 2;;
    esac
    svezhest
    "$PY" -c "import sqlite3,sys
con=sqlite3.connect('file:$DB?mode=ro', uri=True)
cur=con.execute(sys.argv[1])
names=[d[0] for d in cur.description or []]
print(' | '.join(names))
for r in cur.fetchmany(50): print(' | '.join('' if v is None else str(v) for v in r))
if cur.fetchone() is not None:
    print('… показаны первые 50 строк, есть ещё. Весь список — файлом: ask.sh excel sql \"...\" --nom ИМЯ')" "$q";;
  chat)
    # История группы. Bot API историю чата не отдаёт вообще — метода
    # нет, — поэтому мы пишем её сами при каждой отправке и каждом
    # входящем. Без этого агент, поднятый заново, не знает ни своих
    # прошлых реплик, ни чужих, и на «закажи вот эти» ответить не может.
    "$PY" -c "import sys;sys.path.insert(0,'.');sys.path.insert(0,'scripts')
import load_env; load_env.load()
from src.taminot.agents import tg
from src.taminot.web.state import settings
cid=(settings('${CLIENT:-citypharm}').get('majlis') or {}).get('chat_id')
n=int(sys.argv[1]) if len(sys.argv)>1 and sys.argv[1].isdigit() else 30
tg.podrezat()
rows=tg.istoriya(cid, n)
if not rows: print('журнал пуст: с его появления в группе ещё не писали'); sys.exit()
print('Последние %d реплик группы, старые сверху:' % len(rows)); print()
for r in rows:
    print('[%s] %s:' % (r['at'][11:], r['kto']))
    for line in (r['text'] or '').split(chr(10)):
        print('    ' + line)
    print()" "${2:-}";;
  inbox)
    # Висит, пока в группе не появится сообщение от человека из
    # списка. Блокирующая по замыслу: главный спит внутри вызова,
    # а не опрашивает Telegram в цикле. Зовёт только главный.
    shift
    "$PY" scripts/inbox.py "$@";;
  majlis)   svezhest; "$PY" scripts/majlis.py --db "$DB";;
  # masul: агенту незачем знать, как зовут ответственного — тогда и
  # клиенту он его не назовёт (scripts/masul.py).
  masul) shift; "$PY" scripts/masul.py "$@";;
  # "$@" целиком: нужны --lang uz и --postavshik, и перечислять здесь
  # каждый будущий флаг значит забыть его ровно тогда, когда он нужен.
  document) shift; svezhest; "$PY" scripts/document.py --db "$DB" "$@";;
  # Проверка собственной правки. Без неё право править свой код
  # означало бы право молча его сломать: двадцать приёмочных тестов —
  # единственное, что отличает «починил» от «кажется, починил».
  #
  #   ask.sh test              весь набор
  #   ask.sh test test_render  только свой файл, пока правишь
  test)
    shift
    if [ $# -eq 0 ]; then
        "$PY" -m pytest tests -q 2>&1 | tail -25
    else
        "$PY" -m pytest "tests/$1.py" -q 2>&1 | tail -25
    fi;;
  # Файл из группы (Excel поставщика, CSV): прочитать, разбить на новые
  # файлы, докачать, если связь сорвала. Сам код — scripts/fayl.py.
  fayl) shift; "$PY" scripts/fayl.py "$@";;
  # Почта отделов. Наш адрес — taminot, его подставляем сами: агент не
  # должен уметь писать от чужого имени или закрывать чужие письма.
  pochta) shift
      case "${1:-}" in
        close) shift; "$PY" pochta/pochta.py close --kto taminot "$@";;
        send)  shift; "$PY" pochta/pochta.py send --ot taminot "$@";;
        list)  shift; "$PY" pochta/pochta.py list --komu taminot "$@";;
        *) echo "ask.sh pochta close ID \"ответ\" | send --komu X --tip T --tema \"...\" | list"; exit 1;;
      esac;;
  help|-h|--help|"")
    # Список команд — из шапки этого файла, а не отдельной строкой: 24.11
    # «help» показывал 14 команд из 30 (не было savdo, excel, zakaz, hisobot),
    # и агент отвечал людям «не могу», хотя команда была (разбор 02.12).
    sed -n 's/^#   scripts\/ask.sh /  /p' "$0"
    echo "  ask.sh savdo — продажи по снимку (день, филиал, товар)."
    echo "  Нет нужной команды — не считай сам и не отвечай «не могу» сразу: проверь этот список, потом ask.sh masul."
    ;;
  *)
    echo "Нет команды «$1». Все команды:"
    sed -n 's/^#   scripts\/ask.sh /  /p' "$0"
    exit 2;;
esac
