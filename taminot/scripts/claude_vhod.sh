# Источается (`. scripts/claude_vhod.sh`) из start_agents.sh и сторожей.
#
# Подменяет `claude` функцией: если лежит долгий токен входа
# (.secrets/claude-oauth-token, `claude setup-token`), каждый вызов идёт
# через scripts/claude_vhod.py exec — тот кладёт токен в окружение
# только самого claude и заменяет себя им (exec). Токен не проходит ни
# через переменные этой оболочки, ни через argv, ни через лог.
#
# Файла нет — зовётся обычный claude, ровно как раньше: интерактивный
# вход из ~/.claude.
#
# Почему и сторожам, хотя сессии поднимает start_agents.sh: фоновые
# сессии живут в демоне Claude, и демон берёт окружение того вызова,
# который его поднял. Кто бы из нас ни поднял его первым — с токеном.
_KV_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -x "$_KV_ROOT/.venv/bin/python" ]; then
    _KV_PY="$_KV_ROOT/.venv/bin/python"
else
    _KV_PY=python3
fi
claude() {
    if [ -e "$_KV_ROOT/.secrets/claude-oauth-token" ]; then
        "$_KV_PY" "$_KV_ROOT/scripts/claude_vhod.py" exec claude "$@"
    else
        command claude "$@"
    fi
}
