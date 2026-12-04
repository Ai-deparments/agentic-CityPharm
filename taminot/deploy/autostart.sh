#!/usr/bin/env bash
# Автозапуск отдела при входе в мак.
#
#   deploy/autostart.sh --on     включить и поднять сейчас
#   deploy/autostart.sh --off    выключить (сам отдел не гасит)
#   deploy/autostart.sh --show   что стоит
#
# Агент пользователя, а не системный демон: claude живёт в учётке
# пользователя и без неё не войдёт. Значит, в мак должен быть выполнен
# вход — включи автовход в «Пользователи и группы».
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
ROOT="$PWD"
LABEL="uz.citypharm.taminot.otdel"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

case "${1:---show}" in
  --on)
      # launchd не читает профиль оболочки: PATH собираем сейчас,
      # пока он настоящий, иначе claude и node не найдутся.
      CLAUDE_DIR="$(dirname "$(command -v claude)")"
      NODE_DIR="$(dirname "$(command -v node)")"
      mkdir -p logs "$(dirname "$PLIST")"
      cat > "$PLIST" <<XML
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array><string>$ROOT/deploy/run_all.sh</string></array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <!-- без этого launchd при перезапуске скрипта убил бы и агентов, и сторожей -->
  <key>AbandonProcessGroup</key><true/>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>$CLAUDE_DIR:$NODE_DIR:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>TZ</key><string>Asia/Tashkent</string>
  </dict>
  <key>StandardOutPath</key><string>$ROOT/logs/autostart.log</string>
  <key>StandardErrorPath</key><string>$ROOT/logs/autostart.log</string>
</dict>
</plist>
XML
      launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
      launchctl bootstrap "gui/$(id -u)" "$PLIST" && echo "автозапуск включён, лог: logs/autostart.log"
      echo "Мажлис по расписанию включается отдельно: scripts/majlis_schedule.sh --on";;
  --off)
      launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
      rm -f "$PLIST"
      echo "автозапуск выключен; отдел гасится так: ./start_agents.sh --stop";;
  --show)
      if launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1; then
          echo "автозапуск включён ($PLIST)"
      else
          echo "автозапуск выключен"
      fi
      ./start_agents.sh --status;;
  *) echo "deploy/autostart.sh --on | --off | --show"; exit 1;;
esac
