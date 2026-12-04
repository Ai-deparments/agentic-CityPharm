#!/usr/bin/env bash
# Поставить отдел снабжения на новый мак — один раз, из корня проекта.
#
#   deploy/setup_mac.sh
#
# Потом автозапуск:  deploy/autostart.sh --on
#
# Скрипт можно гонять повторно: что уже сделано, он пропускает. Ключи
# (.telegram-state/.env и bots.json) через GitHub не ездят — их кладут
# руками, и без них скрипт остановится и скажет, чего не хватает.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
ROOT="$PWD"
ok()   { echo "  ✓ $*"; }
nado() { echo "  ✗ $*"; NADO=1; }
NADO=0

echo "═══ 1. программы ═══"
for p in python3 node npm ffmpeg jq claude; do
    if command -v "$p" >/dev/null; then ok "$p"; else nado "$p — нет"; fi
done
if command -v notebooklm >/dev/null || [ -x "$HOME/.local/bin/notebooklm" ]; then
    ok "notebooklm"
else
    echo "  ! notebooklm нет — голосовые расшифровываться не будут"
    echo "    pipx install 'notebooklm-py[browser]' && notebooklm login"
fi
if [ "$NADO" = 1 ]; then
    echo
    echo "Поставить недостающее:  brew install python node ffmpeg jq"
    echo "Claude Code:            curl -fsSL https://claude.ai/install.sh | bash"
    exit 1
fi

echo "═══ 2. питон ═══"
# pandas и aiogram в requirements закреплены под 3.12: на самом свежем
# питоне колёс может не быть, и pip полезет собирать из исходников.
PYB=$(command -v python3.12 || command -v python3.13 || command -v python3)
[ -x .venv/bin/python ] || "$PYB" -m venv .venv
.venv/bin/pip install -q -r requirements.txt && ok "зависимости"

# Скрипты, которые агенты зовут напрямую, начинаются с абсолютного пути
# к питону проекта: сам python агентам закрыт, а скрипт с шебангом — нет.
# Путь у каждой машины свой, поэтому переписываем здесь.
for f in scripts/*.py; do
    if head -1 "$f" | grep -q '^#!.*/\.venv/bin/python'; then
        sed -i '' "1s|.*|#!$ROOT/.venv/bin/python|" "$f"
        chmod +x "$f"
    fi
done
ok "шебанги указывают на $ROOT/.venv"

echo "═══ 3. ключи ═══"
for f in .telegram-state/.env .telegram-state/bots.json; do
    if [ -f "$f" ]; then chmod 600 "$f"; ok "$f"; else nado "$f — нет"; fi
done
if [ "$NADO" = 1 ]; then
    echo
    echo "Скопируй оба файла со старой машины в $ROOT/.telegram-state/"
    echo "(AirDrop или scp, не через мессенджеры) и запусти скрипт ещё раз."
    exit 1
fi

# Учётная система клиента ещё не подключена: MCP-сервера учёта нет.
# Когда клиент назовёт систему, здесь появится свой .mcp.json (только чтение).

echo "═══ 3а. почта отделов ═══"
# Общий почтовый ящик отделов на этой машине: склад пишет снабжению.
# Код один на машину — тот, что в этом репозитории; склад зовёт его
# по пути ~/otdel-pochta/pochta.py. Сама база там же, права 600.
mkdir -p "$HOME/otdel-pochta"
cp pochta/pochta.py "$HOME/otdel-pochta/pochta.py"
ok "~/otdel-pochta/pochta.py"

echo "═══ 4. база ═══"
mkdir -p data logs
if [ -f data/taminot.db ]; then
    ok "data/taminot.db уже есть"
else
    echo "  учёт не подключён — собираю демо-базу (ingest/demo.py)"
    .venv/bin/python -m src.taminot.ingest.demo --db data/taminot.db || { echo "  ✗ демо-база не собралась"; exit 1; }fi

echo "═══ 5. дашборд ═══"
# Свой кэш npm: общий ~/.npm бывает частично от root после sudo npm,
# и тогда npm ci падает на EACCES.
( cd ui && { [ -d node_modules ] || npm ci --silent --cache "$ROOT/.npm-cache"; } && npm run build --silent >/dev/null ) \
    && ok "собран" || { echo "  ✗ сборка ui упала"; exit 1; }

echo "═══ 6. проверка ═══"
.venv/bin/python -m pytest -q 2>/dev/null | tail -1

echo
echo "Осталось:"
echo "  1. claude — войти в аккаунт, если ещё не вошли (просто запусти claude)"
echo "  2. Погасить отдел на старой машине: ./start_agents.sh --stop"
echo "     Два мака на одних ботах дерутся за сообщения, и оба глохнут."
echo "  3. deploy/autostart.sh --on"
