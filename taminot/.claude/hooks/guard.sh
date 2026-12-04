#!/usr/bin/env bash
# PreToolUse на Bash. Блокирует то, что в CLAUDE.md записано как «нельзя».
#
# Инструкцию можно не прочитать или забыть под конец длинного контекста.
# Этот хук не забывает: он смотрит саму команду и отказывает до запуска.
#
# Вход:  JSON на stdin, берём tool_input.command
# Выход: {"decision":"block","reason":"..."} чтобы остановить, иначе выход 0
set -uo pipefail

CMD="$(jq -r '.tool_input.command // empty' 2>/dev/null)"
[ -z "$CMD" ] && exit 0

deny() {
  jq -nc --arg r "$1" '{decision:"block", reason:$r}'
  exit 0
}

# ─── 1. Отправка изменений наружу. Закон 4 ───
if printf '%s' "$CMD" | grep -qE '(^|[;&|[:space:]])git[[:space:]]+push'; then
  deny "ЗАКОН 4: не пушить без разрешения ответственного. Покажи diff, список файлов и целевую ветку, дождись явного да на это конкретное действие."
fi
if printf '%s' "$CMD" | grep -qE 'gh[[:space:]]+(pr[[:space:]]+(create|merge)|release)'; then
  deny "ЗАКОН 4: создание PR и merge — только с разрешения ответственного."
fi
if printf '%s' "$CMD" | grep -qE '(railway[[:space:]]+(up|deploy|redeploy)|vercel[[:space:]]+(--prod|deploy)|fly[[:space:]]+deploy)'; then
  deny "ЗАКОН 4: деплой запрещён без разрешения. Скажи ответственному, что готово к деплою, и жди ответа."
fi

# ─── 2. Запись в Битрикс мимо MCP. Закон 1 ───
if printf '%s' "$CMD" | grep -qiE 'bitrix|/rest/[0-9]+/'; then
  if printf '%s' "$CMD" | grep -qiE '\.(add|update|delete|set|conduct|cancel|confirm|import|move)\b'; then
    deny "ЗАКОН 1: записывать в Битрикс нельзя. Мы читаем чужую боевую систему, а не меняем её. Для чтения есть bitrix_call и bitrix_batch."
  fi
fi

# ─── 3. Запись в Billz. Закон 2 ───
if printf '%s' "$CMD" | grep -qiE 'billz' && \
   printf '%s' "$CMD" | grep -qE '(-X[[:space:]]*(POST|PUT|PATCH|DELETE)|--request[[:space:]]+(POST|PUT|PATCH|DELETE))'; then
  if ! printf '%s' "$CMD" | grep -qiE 'auth/(login|refresh)'; then
    deny "ЗАКОН 2: писать в Billz нельзя. Разрешены только чтение и авторизация: /v1/auth/login, /v2/auth/refresh."
  fi
fi

# ─── 4. Отправка наружу. Закон 3 ───
if printf '%s' "$CMD" | grep -qiE '(sendmail|/usr/sbin/sendmail|mailx|smtplib|api\.telegram\.org/bot[^/]+/send)'; then
  deny "ЗАКОН 3: агент сам наружу не пишет. Письмо отдаётся снабженцу в личку, отправляет его человек."
fi

# ─── 5. Разрушительное в базе ───
if printf '%s' "$CMD" | grep -qiE '(drop[[:space:]]+(table|database|schema)|truncate[[:space:]]+table|delete[[:space:]]+from[[:space:]]+[a-z_]+[[:space:]]*;)'; then
  deny "Разрушительный SQL. Тестовой базы нет, откатить нечем. Покажи ответственному запрос и сколько строк он затронет."
fi

exit 0
