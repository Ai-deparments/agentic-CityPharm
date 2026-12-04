#!/usr/bin/env bash
# HR ilovasi — serverga paket (Makda) / пакет для сервера (на Маке). Kod hamma kompaniyalar uchun bitta.
#
#   deploy/paket.sh                 git HEAD + tayyor frontend yigʻmasi → deploy/out/hr-app-<commit>.tar.gz
#                                   (kompaniya sozlamalarisiz: <id>.yaml alohida serverga koʻchiriladi)
#   deploy/paket.sh --kompaniya ID  xuddi shu kod + FAQAT shu kompaniyaning yaml i va logosi → hr-app-<commit>-<id>.tar.gz
#                                   ID.yaml qidiriladi: $HR_KOMPANIYALAR (boʻlmasa ~/hr-kompaniyalar), keyin
#                                   deploy/kompaniyalar (repoda faqat namuna.yaml). Haqiqiy kompaniyalar repoda saqlanmaydi.
#   deploy/paket.sh --ishchi        HEAD oʻrniga ishchi nusxa (commit qilinmagan fayllar ham; .gitignore dagilar yoʻq)
#   deploy/paket.sh --qur           avval frontend va tma ni yigʻadi (npm run build; node_modules boʻlishi kerak)
#
# Boshqa kompaniyalarning sozlamasi hech qachon paketga tushmaydi (ularda boshqa serverlar haqida maʼlumot bor).
# Paketda: kod (git), hrapp/apps/pages/static/app/{hr,tma} (yigʻma), deploy/. YOʻQ: node_modules, .venv, .git, .env.
# Serverda:
#   tar -xzf hr-app-….tar.gz && cd hr-app && sudo deploy/install.sh --kompaniya deploy/kompaniyalar/<id>.yaml --tekshir
set -euo pipefail

ISHCHI=0
QUR=0
KID=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --ishchi) ISHCHI=1 ;;
    --qur) QUR=1 ;;
    --kompaniya) KID="${2:-}"; shift ;;
    --kompaniya=*) KID="${1#*=}" ;;
    -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
    *) echo "nomaʼlum parametr / неизвестный параметр: $1" >&2; exit 2 ;;
  esac
  shift
done

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
STATIC="hrapp/apps/pages/static/app"

if (( QUR )); then
  for d in frontend tma; do
    [[ -d "$d/node_modules" ]] || { echo "$d/node_modules yoʻq — avval: (cd $d && npm ci)  (trafik!)" >&2; exit 1; }
    echo "== $d: npm run build"
    (cd "$d" && npm run build)
  done
fi
for d in hr tma; do
  [[ -f "$STATIC/$d/index.html" ]] || { echo "$STATIC/$d yigʻilmagan — deploy/paket.sh --qur yoki (cd frontend|tma && npm run build)" >&2; exit 1; }
done

VERSION="$(python3 -c 'import re,sys; print(re.search(r"^version\s*=\s*\"([^\"]+)\"", open("pyproject.toml").read(), re.M).group(1))')"
if (( ISHCHI )); then
  REV="ishchi-$(date +%Y%m%d-%H%M)"
elif REV="$(git rev-parse --short HEAD 2>/dev/null)"; then
  if [[ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ]]; then
    echo "Diqqat: commit qilinmagan oʻzgarishlar bor — ular paketga KIRMAYDI (HEAD $REV). Kerak boʻlsa --ishchi." >&2
  fi
else
  echo "git da hali commit yoʻq — --ishchi bilan ishga tushiring / коммитов нет: используйте --ishchi" >&2
  exit 1
fi

NAME="hr-app"
KLOGO=""
KFON=""
KSRC=""                                          # the folder the company's yaml (and its logo) is read from
KOMPANIYALAR="${HR_KOMPANIYALAR:-$HOME/hr-kompaniyalar}"
if [[ -n "$KID" ]]; then
  [[ "$KID" =~ ^[a-z][a-z0-9-]{1,31}$ ]] || { echo "kompaniya id notoʻgʻri / неверный id: $KID" >&2; exit 2; }
  for dir in "$KOMPANIYALAR" deploy/kompaniyalar; do
    if [[ -f "$dir/$KID.yaml" ]]; then KSRC="$dir"; break; fi
  done
  [[ -n "$KSRC" ]] || { echo "$KID.yaml yoʻq ($KOMPANIYALAR, deploy/kompaniyalar) / нет файла компании" >&2; exit 2; }
  KLOGO="$(python3 deploy/kompaniya.py shell "$KSRC/$KID.yaml" | sed -n "s/^K_LOGO_REL=//p" | tr -d "'")"
  KFON="$(python3 deploy/kompaniya.py shell "$KSRC/$KID.yaml" | sed -n "s/^K_FON_REL=//p" | tr -d "'")"
fi
for k in deploy/kompaniyalar/*.yaml "$KOMPANIYALAR"/*.yaml; do   # every company's settings must read before it ships
  [[ -f "$k" ]] || continue
  python3 deploy/kompaniya.py shell "$k" >/dev/null || { echo "$k: sozlama xato — paket yigʻilmadi" >&2; exit 1; }
done
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/$NAME"
if (( ISHCHI )); then
  git ls-files -z -co --exclude-standard | tar --null -T - -cf - | tar -xf - -C "$STAGE/$NAME"
else
  git archive --format=tar HEAD | tar -xf - -C "$STAGE/$NAME"
fi
# other companies' settings never ship: only the one asked for (its yaml and logo, as kompaniya.py read them)
rm -rf "$STAGE/$NAME/deploy/kompaniyalar"
mkdir -p "$STAGE/$NAME/deploy/kompaniyalar"
if [[ -n "$KID" ]]; then
  cp -p "$KSRC/$KID.yaml" "$STAGE/$NAME/deploy/kompaniyalar/"
  if [[ -n "$KLOGO" ]]; then
    mkdir -p "$(dirname "$STAGE/$NAME/deploy/kompaniyalar/$KLOGO")"
    cp -p "$KSRC/$KLOGO" "$STAGE/$NAME/deploy/kompaniyalar/$KLOGO"
  fi
  if [[ -n "$KFON" ]]; then
    mkdir -p "$(dirname "$STAGE/$NAME/deploy/kompaniyalar/$KFON")"
    cp -p "$KSRC/$KFON" "$STAGE/$NAME/deploy/kompaniyalar/$KFON"
  fi
fi
# never shipped, whatever git has
rm -rf "$STAGE/$NAME/.env" "$STAGE/$NAME/deploy/out" "$STAGE/$NAME/frontend/node_modules" "$STAGE/$NAME/tma/node_modules"
find "$STAGE/$NAME" \( -name '.env' -o -name '*.pyc' -o -name '__pycache__' -o -name '.DS_Store' \) -prune -exec rm -rf {} +
mkdir -p "$STAGE/$NAME/$STATIC"
cp -R "$STATIC/hr" "$STATIC/tma" "$STAGE/$NAME/$STATIC/"
chmod +x "$STAGE/$NAME/deploy/install.sh" "$STAGE/$NAME/deploy/paket.sh" 2>/dev/null || true
printf 'version=%s\nrev=%s\nmade=%s\n' "$VERSION" "$REV" "$(date -u +%FT%TZ)" > "$STAGE/$NAME/deploy/PAKET"

mkdir -p deploy/out
OUT="deploy/out/$NAME-$REV${KID:+-$KID}.tar.gz"
COPYFILE_DISABLE=1 tar -czf "$OUT" -C "$STAGE" "$NAME"
shasum -a 256 "$OUT" | awk '{print $1}' > "$OUT.sha256"
echo
echo "Tayyor / готово: $OUT ($(du -h "$OUT" | cut -f1)), sha256 $(cat "$OUT.sha256")"
echo "Serverga / на сервер:"
echo "  scp $OUT <server>:/tmp/"
if [[ -z "$KID" ]]; then echo "  scp $KOMPANIYALAR/<id>.yaml <server>:/tmp/hr-app/deploy/kompaniyalar/   (va logosi, boʻlsa)"; fi
echo "  ssh <server> 'cd /tmp && tar -xzf $(basename "$OUT") && cd $NAME && sudo deploy/install.sh --kompaniya deploy/kompaniyalar/<id>.yaml --tekshir --domen <domen>'"
