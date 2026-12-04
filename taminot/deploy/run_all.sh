#!/usr/bin/env bash
# Всё разом: пять агентов, сторожа, кнопка — и дашборд.
# Его зовёт launchd (deploy/autostart.sh), руками тоже можно.
#
# Агенты поднимаются и уходят в фон, дашборд остаётся на переднем
# плане: launchd следит именно за ним. Если дашборд упадёт, launchd
# перезапустит этот скрипт, и start_agents.sh пропустит живых.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
echo "$(date '+%F %T') подъём отдела"
./start_agents.sh
exec ./start_dashboard.sh
