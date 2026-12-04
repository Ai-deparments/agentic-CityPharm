#!/usr/bin/env bash
# Отчёты и мажлис по расписанию из настроек (scripts/raspisanie.py).
#
#   scripts/raspisanie.sh --show   что и когда уйдёт (ничего не меняет)
#   scripts/raspisanie.sh --on     включить
#   scripts/raspisanie.sh --off    выключить
#
# launchd будит скрипт раз в минуту, а время берётся из настроек на
# каждом запуске: поменяли в дашборде — работает без перезапуска.
#
# Включение — решение человека: после --on группа каждый день получает
# сообщения без чьего-либо участия.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
if [ -f config/mashina.conf ]; then set -a; . config/mashina.conf; set +a; fi
CLIENT="${CLIENT:-citypharm}"
LABEL="uz.citypharm.taminot.raspisanie"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
U="gui/$(id -u)"

# На сервере (Linux) вместо launchd — таймер systemd пользователя из
# deploy/systemd/, тот же раз в минуту. Без linger (loginctl
# enable-linger, ставит root) он живёт, только пока пользователь в системе.
if [ "$(uname -s)" = "Linux" ]; then
    UD="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
    UNIT=taminot-raspisanie
    case "${1:---show}" in
      --show)
        .venv/bin/python scripts/raspisanie.py --client "$CLIENT"
        if systemctl --user is-enabled --quiet "$UNIT.timer" 2>/dev/null; then
            echo "сейчас: ВКЛЮЧЕНО"
        else
            echo "сейчас: выключено"
        fi;;
      --on)
        mkdir -p logs "$UD"
        UPATH="$ROOT/.node/bin:$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
        for f in "$UNIT.service" "$UNIT.timer"; do
            sed -e "s|@ROOT@|$ROOT|g" -e "s|@PATH@|$UPATH|g" -e "s|@CLIENT@|$CLIENT|g" \
                "deploy/systemd/$f" > "$UD/$f" || exit 1
        done
        systemctl --user daemon-reload \
            && systemctl --user enable --now "$UNIT.timer" && echo "включено: $UNIT.timer";;
      --off)
        systemctl --user disable --now "$UNIT.timer" 2>/dev/null
        rm -f "$UD/$UNIT.service" "$UD/$UNIT.timer"
        systemctl --user daemon-reload
        echo "выключено: $UNIT.timer";;
      *) echo "--show | --on | --off"; exit 2;;
    esac
    exit $?
fi

case "${1:---show}" in
  --show)
    .venv/bin/python scripts/raspisanie.py --client "$CLIENT"
    if launchctl print "$U/$LABEL" >/dev/null 2>&1; then
        echo "сейчас: ВКЛЮЧЕНО"
    else
        echo "сейчас: выключено"
    fi;;
  --on)
    mkdir -p logs "$(dirname "$PLIST")"
    cat > "$PLIST" <<XML
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>ProgramArguments</key><array>
    <string>$ROOT/.venv/bin/python</string>
    <string>$ROOT/scripts/raspisanie.py</string>
    <string>--client</string><string>$CLIENT</string>
    <string>--send</string>
  </array>
  <key>EnvironmentVariables</key><dict><key>TZ</key><string>Asia/Tashkent</string></dict>
  <key>StartInterval</key><integer>60</integer>
  <key>StandardOutPath</key><string>$ROOT/logs/raspisanie.log</string>
  <key>StandardErrorPath</key><string>$ROOT/logs/raspisanie.log</string>
</dict></plist>
XML
    launchctl bootout "$U/$LABEL" 2>/dev/null
    launchctl bootstrap "$U" "$PLIST" && echo "включено: $LABEL"
    scripts/majlis_schedule.sh --show | grep -q "ВКЛЮЧЁН" \
        && echo "старое расписание мажлиса ещё стоит — снять: scripts/majlis_schedule.sh --off";;
  --off)
    launchctl bootout "$U/$LABEL" 2>/dev/null
    rm -f "$PLIST" && echo "выключено: $LABEL";;
  *) echo "--show | --on | --off"; exit 2;;
esac
