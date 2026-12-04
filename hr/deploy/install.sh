#!/usr/bin/env bash
# HR ilovasi — serverga oʻrnatish / установка на сервер (Ubuntu). Kod bitta, kompaniya — sozlamada:
# deploy/kompaniyalar/<id>.yaml (nomi, brend, tillar, zona, valyuta, foydalanuvchi, papka, baza, xizmat, portlar).
#
#   sudo deploy/install.sh --kompaniya deploy/kompaniyalar/<id>.yaml --tekshir [--domen hr.example.uz]
#        quruq tekshiruv: hech narsani oʻzgartirmaydi, rejani chiqaradi
#   sudo deploy/install.sh --kompaniya deploy/kompaniyalar/<id>.yaml --bajar --domen hr.example.uz
#        oʻrnatish / yangilash (qayta ishga tushirsa boʻladi)
#   sudo deploy/install.sh --kompaniya deploy/kompaniyalar/<id>.yaml --qaytar [--bazani-ham]
#        faqat SHU kompaniya uchun OʻZIMIZ yaratganini olib tashlash (zaxira bilan)
#   deploy/install.sh --kompaniya deploy/kompaniyalar/<id>.yaml --reja
#        istalgan kompyuterda (Mac ham): sozlamani oʻqib, nomlar va yoʻllar rejasini chiqaradi
#
# Qoʻshimcha / доп. флаги:
#   --domen D        sozlamadagi ornatish.domen oʻrniga
#   --caddy-import   Caddyfile da "import" boʻlmasa, bitta qator qoʻshadi (Caddyfile zaxirasi bilan)
#   --caddysiz       Caddyʼga umuman tegmaslik (domen keyin qoʻlda)
#   --port N         sozlamadagi portlar oraligʻidan aniq port
#   --owner-login L  egasining logini (aks holda soʻraladi); --egasiz — egasini keyin yaratish
#   --ha             tasdiqlash savollariga "ha" (faqat --qaytar uchun)
#
# Har bir yaratilgan narsada "hrapp-installer:<xizmat> kompaniya=<id> papka=<papka>" belgisi bor (foydalanuvchi
# izohida — "hrapp-installer <xizmat> <id> <papka>", chunki u yerda ":" boʻlmaydi). --qaytar faqat aynan shu belgini
# oladi: xizmat nomi bir xil, lekin kompaniya yoki papka boshqa boʻlsa — bu ham BEGONA. Bir serverda shu shablondan ikki kompaniya
# boʻlishi mumkin: xizmat nomi boshqa boʻlsa — bu BEGONA, unga tegilmaydi. Sozlamadagi "tegilmasin" roʻyxati — shu
# serverdagi boshqa xizmatlar: --tekshir ularni koʻrsatadi va bizniki ularga tegmasligini tekshiradi.
# Jurnal / лог: /var/log/<xizmat>-install.log. Kodlar: 0 ok, 1 xato, 2 notoʻgʻri ishga tushirish yoki sozlama,
# 3 server mos emas yoki toʻxtatuvchi muammo.
set -euo pipefail
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$(cd "$SCRIPT_DIR/.." && pwd)"
CADDYFILE="/etc/caddy/Caddyfile"
IMPORT_LINE="import /etc/caddy/sites/*.caddy"

MODE=""
KFILE=""
DOMEN=""
CADDY_IMPORT=0
CADDYSIZ=0
BAZANI_HAM=0
HA=0
WANT_PORT=""
OWNER_LOGIN=""
EGASIZ=0

# ------------------------------------------------------------------ chiqish / вывод
say()  { printf '%s\n' "$*"; }
ok()   { printf '  [ok]   %s\n' "$*"; }
info() { printf '  [..]   %s\n' "$*"; }
warn() { printf '  [!]    %s\n' "$*"; WARNS+=("$*"); }
block(){ printf '  [XATO] %s\n' "$*"; BLOCKS+=("$*"); }
die()  { printf '\nXATO / ОШИБКА: %s\n' "$1" >&2; exit "${2:-1}"; }
step() { printf '\n== %s\n' "$*"; }
WARNS=()
BLOCKS=()

usage() {
  awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "${BASH_SOURCE[0]}"
}

# ------------------------------------------------------------------ argumentlar
while [[ $# -gt 0 ]]; do
  case "$1" in
    --tekshir) MODE="tekshir" ;;
    --bajar)   MODE="bajar" ;;
    --qaytar)  MODE="qaytar" ;;
    --reja)    MODE="reja" ;;
    --kompaniya) KFILE="${2:-}"; shift ;;
    --kompaniya=*) KFILE="${1#*=}" ;;
    --domen)   DOMEN="${2:-}"; shift ;;
    --domen=*) DOMEN="${1#*=}" ;;
    --caddy-import) CADDY_IMPORT=1 ;;
    --caddysiz) CADDYSIZ=1 ;;
    --bazani-ham) BAZANI_HAM=1 ;;
    --ha) HA=1 ;;
    --port) WANT_PORT="${2:-}"; shift ;;
    --port=*) WANT_PORT="${1#*=}" ;;
    --owner-login) OWNER_LOGIN="${2:-}"; shift ;;
    --owner-login=*) OWNER_LOGIN="${1#*=}" ;;
    --egasiz) EGASIZ=1 ;;
    -h|--help) usage; exit 0 ;;
    *) usage; die "nomaʼlum parametr / неизвестный параметр: $1" 2 ;;
  esac
  shift
done
[[ -n "$MODE" ]] || { usage; die "rejimni tanlang / выберите режим: --tekshir | --bajar | --qaytar | --reja" 2; }
[[ -n "$KFILE" ]] || die "kompaniya sozlamasi kerak / нужен файл компании: --kompaniya deploy/kompaniyalar/<id>.yaml ($(cd "$SCRIPT_DIR/kompaniyalar" 2>/dev/null && ls -1 ./*.yaml 2>/dev/null | sed 's|^\./||' | paste -sd' ' - || true))" 2
[[ -f "$KFILE" ]] || die "fayl yoʻq / файла нет: $KFILE" 2
KFILE="$(cd "$(dirname "$KFILE")" && pwd)/$(basename "$KFILE")"
command -v python3 >/dev/null || die "python3 yoʻq — sozlamani oʻqib boʻlmaydi / нет python3" 3

# ------------------------------------------------------------------ kompaniya sozlamasi → nomlar
# kompaniya.py: K_* (nomi, brend, tillar…), SH_USER ROOT_DIR DB ROLE XIZMAT PORT_FIRST PORT_LAST MARK UNITS FOREIGN
CFG_SH="$(python3 "$SCRIPT_DIR/kompaniya.py" shell "$KFILE")" || exit 2
eval "$CFG_SH"
[[ -n "$DOMEN" ]] || DOMEN="$K_DOMEN"

APP_DIR="$ROOT_DIR/app"
VENV="$ROOT_DIR/venv"
COMPANY="$ROOT_DIR/company"
ENV_FILE="$COMPANY/.env"
MARK_FILE="$ROOT_DIR/.hrapp-installer"
USER_MARK="hrapp-installer $XIZMAT $K_ID $ROOT_DIR"
OWNER_DONE="$COMPANY/.egasi-yaratildi"
LOG="/var/log/$XIZMAT-install.log"
DEFAULT_SNIPPET="/etc/caddy/sites/$XIZMAT.caddy"
WEB_UNIT="$XIZMAT-web"
KV="$SCRIPT_DIR/kompaniya.py"

if [[ -n "$DOMEN" ]] && ! [[ "$DOMEN" =~ ^[A-Za-z0-9]([A-Za-z0-9-]{0,62}\.)+[A-Za-z]{2,}$ ]]; then
  die "domen notoʻgʻri / неверный домен: $DOMEN" 2
fi
if [[ -n "$WANT_PORT" ]] && { ! [[ "$WANT_PORT" =~ ^[0-9]+$ ]] || (( WANT_PORT < PORT_FIRST || WANT_PORT > PORT_LAST )); }; then
  die "port ${PORT_FIRST}–$PORT_LAST oraligʻida boʻlsin / порт только ${PORT_FIRST}–$PORT_LAST" 2
fi
if [[ -n "$OWNER_LOGIN" ]] && ! [[ "$OWNER_LOGIN" =~ ^[A-Za-z0-9._@-]{3,64}$ ]]; then
  die "login: 3–64 belgi, harf/raqam/._@- / логин: 3–64 символа" 2
fi

if [[ "$MODE" == "reja" ]]; then
  PYR=python3
  [[ -x "$SRC/.venv/bin/python" ]] && PYR="$SRC/.venv/bin/python"     # schema check needs the app's venv
  say "Reja / план (hech narsa oʻzgarmaydi / ничего не меняется):"
  if [[ -n "$DOMEN" ]]; then "$PYR" "$KV" reja "$KFILE" --domen "$DOMEN"; else "$PYR" "$KV" reja "$KFILE"; fi
  exit 0
fi

# ------------------------------------------------------------------ server mosmi
check_os() {
  if [[ "$(uname -s)" != "Linux" || ! -r /etc/os-release ]]; then
    say "Bu Ubuntu emas ($(uname -s)): oʻrnatuvchi faqat Ubuntu server uchun. Hech narsa oʻzgarmadi."
    say "Это не Ubuntu: установщик только для сервера Ubuntu. Ничего не изменено."
    say "Rejani koʻrish / посмотреть план: $0 --kompaniya $KFILE --reja"
    exit 3
  fi
  local id ver
  id="$(. /etc/os-release && printf '%s' "${ID:-}")"
  ver="$(. /etc/os-release && printf '%s' "${VERSION_ID:-}")"
  if [[ "$id" != "ubuntu" ]]; then
    say "Bu Ubuntu emas ($id $ver). / Это не Ubuntu. Ничего не изменено."
    exit 3
  fi
  OS_DESC="Ubuntu $ver"
}

need_root() {
  [[ "$(id -u)" -eq 0 ]] || die "sudo bilan ishga tushiring / запустите через sudo: sudo $0 --kompaniya $KFILE --$MODE ..." 2
}

start_log() {
  touch "$LOG" && chmod 600 "$LOG"
  exec > >(tee -a "$LOG") 2>&1
  say ""
  say "===== $(date '+%F %T') install.sh --$MODE: $K_ID ($K_NOMI), xizmat $XIZMAT (manba: $SRC, sozlama: $KFILE) ====="
}

# ------------------------------------------------------------------ yordamchilar
pg() { (cd / && sudo -u postgres psql -X -A -t -q -v ON_ERROR_STOP=1 "$@"); }

as_app() { (cd "$ROOT_DIR" && sudo -u "$SH_USER" env HOME="$ROOT_DIR" COMPANY_DIR="$COMPANY" \
  PATH="$ROOT_DIR/.local/bin:$VENV/bin:/usr/local/bin:/usr/bin:/bin" "$@"); }

# .env: oʻqish / yozish python3 orqali (qiymat argvʼda koʻrinmaydi: HRAPP_ENV_VALUE muhitda)
env_get() {
  [[ -f "$1" ]] || return 0
  python3 - "$1" "$2" <<'PY'
import re, sys
path, key = sys.argv[1], sys.argv[2]
for raw in open(path, encoding="utf-8"):
    m = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", raw.rstrip("\n"))
    if m and m.group(1) == key:
        v = m.group(2).strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
            v = v[1:-1]
        print(v)
PY
}

env_set() {   # env_set FILE KEY  (qiymat: $HRAPP_ENV_VALUE)
  python3 - "$1" "$2" <<'PY'
import os, re, sys, tempfile
path, key = sys.argv[1], sys.argv[2]
value = os.environ.get("HRAPP_ENV_VALUE", "")
lines = open(path, encoding="utf-8").read().splitlines() if os.path.exists(path) else []
pat = re.compile(r"^\s*(?:export\s+)?" + re.escape(key) + r"\s*=")
done = False
for i, line in enumerate(lines):
    if pat.match(line):
        lines[i] = f"{key}={value}"
        done = True
        break
if not done:
    lines.append(f"{key}={value}")
st = os.stat(path) if os.path.exists(path) else None
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".env.")
os.fchmod(fd, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
if st:
    os.chown(tmp, st.st_uid, st.st_gid)
os.replace(tmp, path)
PY
}

env_merge_example() {   # namunadagi NOMLAR yoʻq boʻlsa — boʻsh qiymat bilan qoʻshiladi; bor qiymatlar oʻzgarmaydi
  python3 - "$1" "$2" <<'PY'
import os, re, sys, tempfile
target, example = sys.argv[1], sys.argv[2]
key = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
if not os.path.exists(target) or os.path.getsize(target) == 0:
    out = []
    for line in open(example, encoding="utf-8").read().splitlines():
        m = key.match(line)
        out.append(f"{m.group(1)}=" if m else line)          # namunada qiymat boʻlsa ham — boʻsh
else:
    out = open(target, encoding="utf-8").read().splitlines()
    have = {m.group(1) for m in map(key.match, out) if m}
    missing = [m.group(1) for m in map(key.match, open(example, encoding="utf-8").read().splitlines())
               if m and m.group(1) not in have]
    if missing:
        out += ["", "# install.sh qoʻshdi / добавлено"] + [f"{k}=" for k in missing]
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(target), prefix=".env.")
os.fchmod(fd, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")
os.replace(tmp, target)
PY
}

# parol PostgreSQL ga ochiq holda bormaydi: SCRAM-SHA-256 xeshi (parolning oʻzi faqat .env da), va shu sessiyada
# buyruq server jurnaliga yozilmaydi
PG_QUIET="SET log_statement = 'none';
SET log_min_error_statement = 'panic';
SET log_min_duration_statement = -1;
"
scram() {   # HRAPP_PW muhitda → SCRAM-SHA-256$4096:salt$stored:server
  python3 -c 'import base64, hashlib, hmac, os
pw = os.environ["HRAPP_PW"].encode(); salt = os.urandom(16); it = 4096
salted = hashlib.pbkdf2_hmac("sha256", pw, salt, it)
ck = hmac.new(salted, b"Client Key", "sha256").digest(); sk = hmac.new(salted, b"Server Key", "sha256").digest()
b = lambda x: base64.b64encode(x).decode()
print(f"SCRAM-SHA-256${it}:{b(salt)}${b(hashlib.sha256(ck).digest())}:{b(sk)}")'
}

gen_secret() { python3 -c 'import secrets; print(secrets.token_urlsafe(48))'; }
gen_hex()    { python3 -c 'import secrets; print(secrets.token_hex(24))'; }

port_busy() {   # port_busy N → 0 band
  ss -ltnH 2>/dev/null | awk '{print $4}' | grep -Eq "[:.]$1\$"
}

port_taken_by_sibling() {   # shu shablondagi boshqa kompaniya bu portni oʻziga yozib qoʻygan (toʻxtagan boʻlsa ham)
  local p
  for p in ${OTHER_PORTS[@]+"${OTHER_PORTS[@]}"}; do [[ "$p" == "$1" ]] && return 0; done
  return 1
}

# faqat birinchi qatori aynan "# hrapp-installer:<xizmat>" boʻlgan fayl bizniki (boshqa xizmat nomi — begona)
file_ours() { [[ -f "$1" ]] && [[ "$(head -n 1 "$1")" == "# $MARK" ]]; }
unit_ours() {   # belgi + User va WorkingDirectory ham bizniki
  local f="/etc/systemd/system/$1.service"
  file_ours "$f" || return 1
  [[ "$(awk -F= '/^User=/ {print $2; exit}' "$f")" == "$SH_USER" ]] || return 1
  [[ "$(awk -F= '/^WorkingDirectory=/ {print $2; exit}' "$f")" == "$ROOT_DIR" ]]
}
root_ours() { [[ -f "$MARK_FILE" ]] && [[ "$(head -n 1 "$MARK_FILE")" == "$MARK" ]]; }

render() {   # render SHABLON → stdout (kompaniya.py: @BREND@ @PAPKA@ @FOYDALANUVCHI@ … oʻrniga)
  python3 "$KV" render "$KFILE" "$1" --port "${PORT:-0}" --domen "$DOMEN"
}

# Caddy: Caddyfile dagi "import <glob>" ni topib, snippet qayerga yozilishini aniqlaydi
detect_snippet() {
  SNIPPET=""
  SNIPPET_IMPORTED=0
  [[ -f "$CADDYFILE" ]] || return 0
  local arg dir pat
  while read -r arg; do
    [[ "$arg" == *"*"* ]] || continue
    [[ "$arg" == /* ]] || arg="/etc/caddy/$arg"
    dir="$(dirname "$arg")"; pat="$(basename "$arg")"
    SNIPPET="$dir/${pat/\*/$XIZMAT}"
    SNIPPET_IMPORTED=1
    return 0
  done < <(awk '/^import[[:space:]]+/ {print $2}' "$CADDYFILE")
  SNIPPET="$DEFAULT_SNIPPET"
}

caddy_validate() { caddy validate --config "$CADDYFILE" --adapter caddyfile >"/tmp/$XIZMAT-caddy-validate.log" 2>&1; }

# ------------------------------------------------------------------ TEKSHIR
PG_PORT=""
PORT=""
OS_DESC=""
SNIPPET=""
SNIPPET_IMPORTED=0
OTHER_PORTS=()

check_siblings() {
  step "Shu shablondagi boshqa kompaniyalar / другие компании этого шаблона"
  local f m user wd envf p n=0
  for f in /etc/systemd/system/*-web.service; do
    [[ -f "$f" ]] || continue
    m="$(head -n 1 "$f")"
    [[ "$m" == "# hrapp-installer:"* ]] || continue
    [[ "$m" != "# $MARK" ]] || continue
    m="${m#\# hrapp-installer:}"
    n=$((n + 1))
    user="$(awk -F= '/^User=/ {print $2; exit}' "$f")"
    wd="$(awk -F= '/^WorkingDirectory=/ {print $2; exit}' "$f")"
    envf="$(awk -F= '/^EnvironmentFile=/ {print $2; exit}' "$f")"
    p=""; if [[ -n "$envf" && -f "$envf" ]]; then p="$(env_get "$envf" HRAPP_PORT)"; fi
    if [[ -n "$p" ]]; then OTHER_PORTS+=("$p"); fi
    info "$m: foydalanuvchi $user, $wd, port ${p:-?} — begona, TEGMAYMIZ"
    if [[ "$user" == "$SH_USER" ]]; then block "foydalanuvchi $SH_USER boshqa kompaniyaniki ($m) — sozlamada boshqasini tanlang"; fi
    if [[ "$wd" == "$ROOT_DIR" || "$wd" == "$ROOT_DIR"/* || "$ROOT_DIR" == "$wd"/* ]]; then
      block "papka $ROOT_DIR boshqa kompaniya ($m, $wd) bilan ustma-ust"
    fi
  done
  (( n )) || info "yoʻq"
}

check_all() {
  step "Kompaniya / компания"
  ok "$K_ID — $K_NOMI (brend «$K_BREND», $K_TILLAR, $K_ZONA, $K_VALYUTA); sozlama $KFILE"
  ok "xizmat $XIZMAT, foydalanuvchi $SH_USER, papka $ROOT_DIR, baza/rol $DB/$ROLE, portlar $PORT_FIRST–$PORT_LAST"

  step "Server / сервер"
  ok "$OS_DESC, $(nproc) yadro, xotira $(awk '/MemTotal/ {printf "%.1f GB", $2/1048576}' /proc/meminfo)"

  step "Python"
  local pv
  pv="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
  if python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then ok "python3 $pv"
  else block "python3 $pv — 3.10 yoki yangisi kerak / нужен ≥ 3.10"; fi
  if python3 -c 'import venv, ensurepip' 2>/dev/null; then ok "venv bor"
  else block "python3 venv yoʻq / нет venv: sudo apt install python3-venv (yoki python${pv}-venv)"; fi

  step "PostgreSQL"
  if ! command -v psql >/dev/null; then
    block "psql yoʻq / нет psql"
  elif ! PGV="$(pg -c 'show server_version' 2>/dev/null)"; then
    block "PostgreSQL ga 'sudo -u postgres psql' bilan ulanib boʻlmadi / не удалось подключиться"
  else
    PG_PORT="$(pg -c 'show port')"
    ok "PostgreSQL $PGV, port $PG_PORT"
    local r d
    r="$(pg -c "select coalesce(shobj_description(oid,'pg_authid'),'-') from pg_roles where rolname='$ROLE'")"
    d="$(pg -c "select coalesce(shobj_description(oid,'pg_database'),'-') from pg_database where datname='$DB'")"
    if [[ -z "$r" ]]; then info "rol $ROLE yoʻq — yaratiladi"
    elif [[ "$r" == "$MARK" ]]; then ok "rol $ROLE bor, bizniki"
    elif [[ "$r" == hrapp-installer:* ]]; then block "rol $ROLE boshqa kompaniyaniki (${r#hrapp-installer:}) — tegmaymiz"
    else block "rol $ROLE bor, lekin BIZNIKI EMAS — tegmaymiz / роль чужая"; fi
    if [[ -z "$d" ]]; then info "baza $DB yoʻq — yaratiladi"
    elif [[ "$d" == "$MARK" ]]; then ok "baza $DB bor, bizniki"
    elif [[ "$d" == hrapp-installer:* ]]; then block "baza $DB boshqa kompaniyaniki (${d#hrapp-installer:}) — tegmaymiz"
    else block "baza $DB bor, lekin BIZNIKI EMAS — tegmaymiz / база чужая"; fi
    if pg -c "select 1 from pg_hba_file_rules where type in ('host','hostssl','hostnossl') and (address like '127.%' or address in ('0.0.0.0','all','samehost')) and auth_method in ('scram-sha-256','md5','password') limit 1" 2>/dev/null | grep -q 1; then
      ok "pg_hba: 127.0.0.1 orqali parol bilan kirish bor"
    else
      warn "pg_hba: 127.0.0.1 qoidasi topilmadi — migrate ulana olmasligi mumkin / проверьте pg_hba.conf"
    fi
  fi

  step "Caddy"
  if (( CADDYSIZ )); then
    info "--caddysiz: Caddyʼga tegmaymiz"
  elif ! command -v caddy >/dev/null; then
    block "caddy yoʻq / нет caddy (yoki --caddysiz)"
  else
    ok "$(caddy version 2>/dev/null | head -1)"
    if systemctl is-active --quiet caddy; then ok "caddy ishlayapti"; else warn "caddy xizmati faol emas / caddy не активен"; fi
    detect_snippet
    if (( SNIPPET_IMPORTED )); then ok "Caddyfile import qiladi: snippet → $SNIPPET"
    elif (( CADDY_IMPORT )); then info "Caddyfile da import yoʻq: --caddy-import bilan 1 qator qoʻshiladi (zaxira bilan): $IMPORT_LINE"
    else warn "Caddyfile da 'import' yoʻq. Snippet $SNIPPET ga yoziladi, lekin ishlashi uchun Caddyfile oxiriga OʻZINGIZ qoʻshing: $IMPORT_LINE  (yoki --caddy-import)"; fi
    if [[ -e "$SNIPPET" ]]; then
      if file_ours "$SNIPPET"; then ok "snippet bor, bizniki (yangilanadi)"; else block "$SNIPPET bor, lekin BIZNIKI EMAS"; fi
    fi
    if [[ -z "$DOMEN" ]]; then
      if [[ "$MODE" == "bajar" ]]; then block "--domen kerak (masalan --domen hr.example.uz) yoki --caddysiz"
      else warn "--domen berilmagan: --bajar uchun kerak boʻladi"; fi
    else
      local clash ip
      clash="$(grep -rlsF -- "$DOMEN" /etc/caddy 2>/dev/null | grep -vxF "$SNIPPET" || true)"
      if [[ -z "$clash" ]]; then ok "domen $DOMEN Caddyʼda band emas"; else block "domen $DOMEN allaqachon bor: $clash — tegmaymiz"; fi
      ip="$(getent hosts "$DOMEN" | awk '{print $1}' | head -1 || true)"
      if [[ -n "$ip" ]]; then info "DNS: $DOMEN → $ip (shu server ekanini tekshiring: $(hostname -I 2>/dev/null | awk '{print $1}'))"
      else warn "DNS: $DOMEN topilmadi — sertifikat olinmaydi, A-yozuvni qoʻshing / нет A-записи"; fi
    fi
  fi

  step "Frontend yigʻmasi / сборка фронта"
  local f missing=0
  for f in hr tma; do
    if [[ -f "$SRC/hrapp/apps/pages/static/app/$f/index.html" ]]; then ok "static/app/$f tayyor"
    else missing=1; fi
  done
  if (( missing )); then
    block "paketda frontend yigʻmasi yoʻq (hrapp/apps/pages/static/app/{hr,tma}) — Makda: deploy/paket.sh --qur"
  fi

  step "Claude CLI"
  if id "$SH_USER" >/dev/null 2>&1 && as_app bash -c 'command -v claude' >/dev/null 2>&1; then
    ok "$SH_USER uchun claude bor: $(as_app bash -c 'command -v claude')"
    if [[ -d "$ROOT_DIR/.claude" ]]; then ok "$ROOT_DIR/.claude bor (kirilgan boʻlishi mumkin)"
    else info "kirish kerak: sudo -u $SH_USER -H claude"; fi
  elif command -v claude >/dev/null; then
    local cp; cp="$(command -v claude)"
    case "$cp" in
      /root/*|/home/*) warn "claude $cp da — $SH_USER u yerga kira olmaydi; $SH_USER uchun alohida oʻrnating (README)";;
      *) ok "claude bor: $cp (kirish: sudo -u $SH_USER -H claude)";;
    esac
  else
    warn "claude CLI yoʻq — agentlar ishlamaydi; oʻrnatish README da / не установлен"
  fi

  check_siblings

  step "Port (${PORT_FIRST}–$PORT_LAST)"
  local cur=""; if [[ -f "$ENV_FILE" ]]; then cur="$(env_get "$ENV_FILE" HRAPP_PORT)"; fi
  if [[ -n "$WANT_PORT" ]]; then
    if port_taken_by_sibling "$WANT_PORT"; then
      block "port $WANT_PORT boshqa kompaniyaniki"
    elif port_busy "$WANT_PORT" && ! { [[ "$cur" == "$WANT_PORT" ]] && systemctl is-active --quiet "$WEB_UNIT"; }; then
      block "port $WANT_PORT band / занят"
    else PORT="$WANT_PORT"; ok "port $PORT (berilgan)"; fi
  elif [[ -n "$cur" ]] && systemctl is-active --quiet "$WEB_UNIT" 2>/dev/null; then
    PORT="$cur"; ok "port $PORT — oʻzimizniki, ishlayapti"
  else
    local p
    for ((p = PORT_FIRST; p <= PORT_LAST; p++)); do
      if ! port_busy "$p" && ! port_taken_by_sibling "$p"; then PORT="$p"; break; fi
    done
    if [[ -n "$PORT" ]]; then ok "port: $PORT (boʻsh)"; else block "${PORT_FIRST}–${PORT_LAST} da boʻsh port yoʻq"; fi
  fi

  step "Joy va xotira / место и память"
  local base free_mb mem_mb
  base="$(dirname "$ROOT_DIR")"; [[ -d "$base" ]] || base=/
  free_mb="$(df -Pm "$base" | awk 'NR==2 {print $4}')"
  mem_mb="$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)"
  if (( free_mb < 1024 )); then block "diskda ${free_mb} MB — kamida 1 GB kerak"
  elif (( free_mb < 3072 )); then warn "diskda ${free_mb} MB — 3 GB dan kam"
  else ok "disk: ${free_mb} MB boʻsh"; fi
  if (( mem_mb < 1024 )); then warn "boʻsh xotira ${mem_mb} MB — bots 2G gacha oladi"
  else ok "xotira: ${mem_mb} MB boʻsh (web 1G, bots 2G, scheduler 1G gacha)"; fi

  step "Bizniki yoki yoʻq / наше или чужое"
  if getent passwd "$SH_USER" >/dev/null; then
    local home gecos
    home="$(getent passwd "$SH_USER" | cut -d: -f6)"; gecos="$(getent passwd "$SH_USER" | cut -d: -f5)"
    if [[ "$home" == "$ROOT_DIR" && "$gecos" == "$USER_MARK" ]]; then ok "foydalanuvchi $SH_USER bizniki"
    else block "foydalanuvchi $SH_USER bor, lekin BIZNIKI EMAS (home=$home, izoh=$gecos)"; fi
  else info "foydalanuvchi $SH_USER yoʻq — yaratiladi"; fi
  if [[ -e "$ROOT_DIR" ]]; then
    if root_ours; then ok "$ROOT_DIR bizniki (yangilanadi)"; else block "$ROOT_DIR bor, lekin BIZNIKI EMAS"; fi
  else info "$ROOT_DIR yoʻq — yaratiladi"; fi
  local u
  for u in "${UNITS[@]}"; do
    if [[ -f "/etc/systemd/system/$u.service" ]]; then
      if unit_ours "$u"; then ok "$u.service bizniki"
      else block "$u.service bor, lekin BIZNIKI EMAS ($(head -n 1 "/etc/systemd/system/$u.service" | cut -c1-120); User=$(awk -F= '/^User=/ {print $2; exit}' "/etc/systemd/system/$u.service"))"; fi
    else info "$u.service yoʻq — oʻrnatiladi"; fi
  done

  step "Begona xizmatlar (sozlamadagi tegilmasin) — TEGMAYMIZ / чужие службы — НЕ трогаем"
  if (( ${#FOREIGN[@]} == 0 )); then info "roʻyxat boʻsh (kompaniya sozlamasida tegilmasin: [])"; fi
  local pat name fu fwd found
  for pat in ${FOREIGN[@]+"${FOREIGN[@]}"}; do
    found=0
    while read -r name; do
      [[ -n "$name" ]] || continue
      found=1
      fu="$(systemctl show -p User --value "$name" 2>/dev/null || true)"
      fwd="$(systemctl show -p WorkingDirectory --value "$name" 2>/dev/null || true)"
      info "$pat: $name ($(systemctl is-active "$name" 2>/dev/null || true); user ${fu:-root}, ${fwd:-—})"
      if [[ -n "$fu" && "$fu" == "$SH_USER" ]]; then block "$name ham $SH_USER foydalanuvchisida ishlaydi — sozlamada boshqa foydalanuvchi tanlang"; fi
      if [[ -n "$fwd" && ( "$fwd" == "$ROOT_DIR" || "$fwd" == "$ROOT_DIR"/* ) ]]; then block "$name ning papkasi $fwd — bizning $ROOT_DIR ichida"; fi
      if [[ -n "$fwd" && "$ROOT_DIR" == "$fwd"/* ]]; then block "bizning $ROOT_DIR — $name papkasi ($fwd) ichida"; fi
    done < <({ systemctl list-units --all --no-legend --plain "$pat" 2>/dev/null | awk '{print $1}'
               systemctl list-unit-files --no-legend "$pat" 2>/dev/null | awk '$1 !~ /@\.service$/ {print $1}'; } | sort -u)
    (( found )) || info "$pat: yoʻq"
  done
  for u in "${UNITS[@]}"; do ok "$u.service hech bir tegilmasin shabloniga toʻgʻri kelmaydi (kompaniya.py tekshirdi)"; done
}

print_plan() {
  step "Reja / план (--bajar)"
  say "  1. foydalanuvchi $SH_USER (login yoʻq, home $ROOT_DIR, izoh «$USER_MARK»)"
  say "  2. kod → $APP_DIR, venv → $VENV (pip install -e app[runtime,telegram])"
  say "  3. $COMPANY: company.yaml (sozlamadan: kompaniya, brend${K_LOGO:+, logo → $K_LOGO_DEST}${K_FON:+, fon → $K_FON_DEST}, web.port), .env (600; DJANGO_SECRET_KEY, DATABASE_URL, HRAPP_PORT=${PORT:-?})"
  say "  4. PostgreSQL: rol $ROLE (LOGIN, superuser emas) + baza $DB; hrapp migrate; hrapp starter (boshlangʻich toʻplam)"
  say "  5. systemd: $WEB_UNIT (yoqiladi), $XIZMAT-bots / $XIZMAT-scheduler (oʻrnatiladi, yoqilmaydi)"
  if (( CADDYSIZ )); then say "  6. Caddy: tegilmaydi (--caddysiz)"
  else say "  6. Caddy: ${SNIPPET:-$DEFAULT_SNIPPET} → ${DOMEN:-<domen>} → 127.0.0.1:${PORT:-?}; caddy validate, keyin reload"; fi
  say "  7. egasining birinchi akkaunti (parol terminalda soʻraladi, birinchi kirishda almashtiriladi)"
}

summary_checks() {
  step "Natija / итог"
  if (( ${#BLOCKS[@]} )); then
    say "  Toʻxtatuvchi muammolar / блокирующие проблемы: ${#BLOCKS[@]}"
    local b; for b in "${BLOCKS[@]}"; do say "   - $b"; done
  else
    say "  Toʻxtatuvchi muammo yoʻq / блокирующих проблем нет."
  fi
  if (( ${#WARNS[@]} )); then say "  Ogohlantirishlar / предупреждения: ${#WARNS[@]} (yuqorida [!])"; fi
  return 0
}

# ------------------------------------------------------------------ BAJAR
on_err() {
  say ""
  say "XATO $1-qatorda / ошибка в строке $1. Jurnal: $LOG"
  say "Qayta urinish xavfsiz (--bajar qayta). Olib tashlash: sudo $0 --kompaniya $KFILE --qaytar"
}

write_company_yaml() {
  local pub="" tmp rc=0 msg stamp
  if [[ -n "$DOMEN" ]]; then pub="https://$DOMEN"; fi
  tmp="$(mktemp)"
  if [[ -f "$COMPANY/company.yaml" ]]; then
    "$VENV/bin/python" "$KV" company-yaml "$KFILE" --example "$SCRIPT_DIR/company.yaml.example" --port "$PORT" \
      --public-url "$pub" --mavjud "$COMPANY/company.yaml" >"$tmp" 2>"$tmp.msg" || rc=$?
    msg="$(cat "$tmp.msg")"
    if (( rc == 10 )); then
      ok "company.yaml — sozlamadagi qiymatlar bir xil, tegmadik"
    elif (( rc == 0 )); then
      stamp="$(date +%Y%m%d-%H%M%S)"
      cp -p "$COMPANY/company.yaml" "$COMPANY/company.yaml.bak-$stamp"
      install -o "$SH_USER" -g "$SH_USER" -m 600 "$tmp" "$COMPANY/company.yaml"
      ok "company.yaml yangilandi: $msg (oldingisi: company.yaml.bak-$stamp)"
    else
      rm -f "$tmp" "$tmp.msg"
      die "company.yaml ni yangilab boʻlmadi: $msg"
    fi
  else
    python3 "$KV" company-yaml "$KFILE" --example "$SCRIPT_DIR/company.yaml.example" --port "$PORT" \
      --public-url "$pub" >"$tmp"
    install -o "$SH_USER" -g "$SH_USER" -m 600 "$tmp" "$COMPANY/company.yaml"
    ok "company.yaml — $(basename "$KFILE") dan yaratildi"
  fi
  rm -f "$tmp" "$tmp.msg"
  if [[ -n "$K_LOGO" ]]; then
    [[ -f "$K_LOGO" && ! -L "$K_LOGO" ]] || die "logo oddiy fayl boʻlsin (havola emas): $K_LOGO" 2
    install -d -o "$SH_USER" -g "$SH_USER" -m 700 "$COMPANY/brand"
    install -o "$SH_USER" -g "$SH_USER" -m 600 "$K_LOGO" "$COMPANY/$K_LOGO_DEST"
    ok "logo → $COMPANY/$K_LOGO_DEST"
  fi
  if [[ -n "$K_FON" ]]; then
    [[ -f "$K_FON" && ! -L "$K_FON" ]] || die "fon oddiy fayl boʻlsin (havola emas): $K_FON" 2
    install -d -o "$SH_USER" -g "$SH_USER" -m 700 "$COMPANY/brand"
    install -o "$SH_USER" -g "$SH_USER" -m 600 "$K_FON" "$COMPANY/$K_FON_DEST"
    ok "fon (kirish sahifasi surati) → $COMPANY/$K_FON_DEST"
  fi
}

do_install() {
  trap 'on_err $LINENO' ERR

  step "1. Foydalanuvchi $SH_USER"
  if ! getent passwd "$SH_USER" >/dev/null; then
    useradd --system --home-dir "$ROOT_DIR" --no-create-home --shell /usr/sbin/nologin --comment "$USER_MARK" "$SH_USER"
    ok "yaratildi"
  else ok "bor"; fi
  install -d -o "$SH_USER" -g "$SH_USER" -m 750 "$ROOT_DIR"
  if [[ ! -f "$MARK_FILE" ]]; then
    printf '%s\n%s — %s\n' "$MARK" "$K_BREND" "$(date -Is)" > "$MARK_FILE"; chmod 644 "$MARK_FILE"
  fi

  step "2. Kod / код → $APP_DIR"
  if [[ "$SRC" == "$APP_DIR" ]]; then
    info "oʻrnatilgan nusxadan ishga tushirildi — kod nusxalanmaydi"
  else
    rm -rf "$APP_DIR.new"
    install -d -m 750 "$APP_DIR.new"
    tar -C "$SRC" --exclude=./.git --exclude=./.venv --exclude='*/node_modules' --exclude='*/__pycache__' \
        --exclude=./build --exclude='*.egg-info' --exclude=./deploy/out --exclude=./deploy/kompaniyalar \
        -cf - . | tar -C "$APP_DIR.new" -xf -
    # boshqa kompaniyalarning sozlamasi bu serverga tushmaydi: faqat shu kompaniyaning yaml i va logosi
    install -d -m 750 "$APP_DIR.new/deploy/kompaniyalar"
    install -m 640 "$KFILE" "$APP_DIR.new/deploy/kompaniyalar/$(basename "$KFILE")"
    if [[ -n "$K_LOGO" ]]; then
      install -d -m 750 "$(dirname "$APP_DIR.new/deploy/kompaniyalar/$K_LOGO_REL")"
      install -m 640 "$K_LOGO" "$APP_DIR.new/deploy/kompaniyalar/$K_LOGO_REL"
    fi
    if [[ -n "$K_FON" ]]; then
      install -d -m 750 "$(dirname "$APP_DIR.new/deploy/kompaniyalar/$K_FON_REL")"
      install -m 640 "$K_FON" "$APP_DIR.new/deploy/kompaniyalar/$K_FON_REL"
    fi
    rm -rf "$APP_DIR.old"
    if [[ -d "$APP_DIR" ]]; then mv "$APP_DIR" "$APP_DIR.old"; fi
    mv "$APP_DIR.new" "$APP_DIR"
    rm -rf "$APP_DIR.old"
    ok "nusxalandi"
  fi
  chown -R root:"$SH_USER" "$APP_DIR"
  chmod -R u=rwX,g=rX,o= "$APP_DIR"

  step "3. venv → $VENV"
  [[ -x "$VENV/bin/python" ]] || python3 -m venv "$VENV"
  "$VENV/bin/pip" install --disable-pip-version-check -q --upgrade pip wheel
  # editable: the code runs from $APP_DIR, next to marketplace/ (the agents, packages and connectors it reads)
  "$VENV/bin/pip" install --disable-pip-version-check -q -e "$APP_DIR[runtime,telegram]"
  chown -R root:"$SH_USER" "$VENV"
  chmod -R u=rwX,g=rX,o= "$VENV"
  ok "$("$VENV/bin/python" -c 'import hrapp, sys; print("hrapp", getattr(hrapp, "__version__", "?"), "python", sys.version.split()[0])')"

  step "4. Kompaniya papkasi / папка компании → $COMPANY"
  install -d -o "$SH_USER" -g "$SH_USER" -m 700 "$COMPANY"
  write_company_yaml
  [[ -f "$ENV_FILE" ]] || install -o "$SH_USER" -g "$SH_USER" -m 600 /dev/null "$ENV_FILE"
  env_merge_example "$ENV_FILE" "$SCRIPT_DIR/env.example"
  chown "$SH_USER:$SH_USER" "$ENV_FILE"; chmod 600 "$ENV_FILE"
  if [[ -z "$(env_get "$ENV_FILE" DJANGO_SECRET_KEY)" ]]; then
    HRAPP_ENV_VALUE="$(gen_secret)" env_set "$ENV_FILE" DJANGO_SECRET_KEY; ok "DJANGO_SECRET_KEY yaratildi"
  fi
  HRAPP_ENV_VALUE="$PORT" env_set "$ENV_FILE" HRAPP_PORT
  if [[ -n "$DOMEN" && -z "$(env_get "$ENV_FILE" HRAPP_PUBLIC_URL)" ]]; then
    HRAPP_ENV_VALUE="https://$DOMEN" env_set "$ENV_FILE" HRAPP_PUBLIC_URL
  fi
  ok ".env (600, $SH_USER), HRAPP_PORT=$PORT"

  step "5. PostgreSQL: rol va baza $DB"
  local pw=""
  if [[ -z "$(pg -c "select 1 from pg_roles where rolname='$ROLE'")" ]]; then
    pw="$(gen_hex)"
    printf "%sCREATE ROLE %s LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD '%s';\nCOMMENT ON ROLE %s IS '%s';\n" \
      "$PG_QUIET" "$ROLE" "$(HRAPP_PW="$pw" scram)" "$ROLE" "$MARK" | pg
    ok "rol $ROLE yaratildi"
  elif [[ -z "$(env_get "$ENV_FILE" DATABASE_URL)" ]]; then
    pw="$(gen_hex)"
    printf "%sALTER ROLE %s PASSWORD '%s';\n" "$PG_QUIET" "$ROLE" "$(HRAPP_PW="$pw" scram)" | pg
    ok "rol $ROLE bor (bizniki) — .env da DATABASE_URL yoʻq edi, yangi parol berildi"
  else ok "rol $ROLE bor"; fi
  if [[ -n "$pw" ]]; then
    HRAPP_ENV_VALUE="postgresql://$ROLE:$pw@127.0.0.1:$PG_PORT/$DB" env_set "$ENV_FILE" DATABASE_URL
    pw=""
  fi
  if [[ -z "$(pg -c "select 1 from pg_database where datname='$DB'")" ]]; then
    pg -c "CREATE DATABASE $DB OWNER $ROLE ENCODING 'UTF8' TEMPLATE template0"
    pg -c "COMMENT ON DATABASE $DB IS '$MARK'"
    pg -c "REVOKE ALL ON DATABASE $DB FROM PUBLIC"
    ok "baza $DB yaratildi"
  else ok "baza $DB bor"; fi
  if as_app "$VENV/bin/python" -c 'import psycopg; from hrapp.envfile import read_env; psycopg.connect(read_env("'"$ENV_FILE"'")["DATABASE_URL"], connect_timeout=5).close()'; then
    ok "$SH_USER bazaga ulanadi"
  else
    die "$SH_USER bazaga ulana olmadi — pg_hba.conf da 127.0.0.1 uchun scram-sha-256 qoidasini tekshiring"
  fi
  as_app "$VENV/bin/hrapp" migrate
  ok "migrate"
  # the starter set (taʼtil turlari, nazorat roʻyxati shablonlari, yollash bosqichlari, ish vaqti, sozlamalar):
  # only what is missing, so a re-run or an existing company keeps its own
  as_app "$VENV/bin/hrapp" starter
  ok "starter"

  step "6. systemd"
  local kind u tmp
  for kind in web bots scheduler; do
    u="$XIZMAT-$kind"
    tmp="$(mktemp)"
    render "$SCRIPT_DIR/systemd/$kind.service.tmpl" >"$tmp"
    install -o root -g root -m 644 "$tmp" "/etc/systemd/system/$u.service"
    rm -f "$tmp"
  done
  # the database's nightly backup (pg_dump as postgres, 7 days kept): its own two units, ours by the mark only
  for kind in service timer; do
    tmp="$(mktemp)"
    render "$SCRIPT_DIR/systemd/zaxira.$kind.tmpl" >"$tmp"
    install -o root -g root -m 644 "$tmp" "/etc/systemd/system/$XIZMAT-zaxira.$kind"
    rm -f "$tmp"
  done
  # the hourly sync with the company's Odoo (hrapp odoo-sync, Odoo only read): installed only when the company's .env
  # has ODOO_URL (a company without Odoo gets no timer and no hourly "skipped" in the journal); its result is shown on
  # the employees page. ODOO_URL added later: run --bajar again.
  local odoo=0
  if [[ -n "$(env_get "$ENV_FILE" ODOO_URL)" ]]; then
    odoo=1
    for kind in service timer; do
      tmp="$(mktemp)"
      render "$SCRIPT_DIR/systemd/odoo-sync.$kind.tmpl" >"$tmp"
      install -o root -g root -m 644 "$tmp" "/etc/systemd/system/$XIZMAT-odoo-sync.$kind"
      rm -f "$tmp"
    done
  elif [[ -f "/etc/systemd/system/$XIZMAT-odoo-sync.timer" ]]; then
    systemctl disable --now "$XIZMAT-odoo-sync.timer" >/dev/null 2>&1 || true
    rm -f "/etc/systemd/system/$XIZMAT-odoo-sync.timer" "/etc/systemd/system/$XIZMAT-odoo-sync.service"
    info "ODOO_URL yoʻq: Odoo sinxronlash taymeri olib tashlandi / таймер Odoo снят (нет ODOO_URL)"
  fi
  systemctl daemon-reload
  systemctl enable --now "$XIZMAT-zaxira.timer" >/dev/null 2>&1 && ok "$XIZMAT-zaxira.timer: har kecha pg_dump $DB → /var/backups/$XIZMAT-db (7 kun)"
  if (( odoo )); then
    systemctl enable --now "$XIZMAT-odoo-sync.timer" >/dev/null 2>&1 && ok "$XIZMAT-odoo-sync.timer: har soat Odoo → HR (Odoo faqat oʻqiladi)"
  else
    info "Odoo yoʻq (ODOO_URL boʻsh): sinxronlash taymeri oʻrnatilmadi / без Odoo таймер не ставится"
  fi
  systemctl enable "$WEB_UNIT" >/dev/null 2>&1
  systemctl restart "$WEB_UNIT"
  for u in "$XIZMAT-bots" "$XIZMAT-scheduler"; do
    if systemctl is-active --quiet "$u"; then systemctl restart "$u"; ok "$u qayta ishga tushirildi"
    else info "$u oʻrnatildi, YOQILMAGAN (tokenlardan keyin)"; fi
  done
  local i up=0
  for ((i = 0; i < 30; i++)); do
    if python3 -c "import sys, urllib.request, urllib.error
try:
    urllib.request.urlopen('http://127.0.0.1:$PORT/', timeout=2)
except urllib.error.HTTPError:
    pass
except Exception:
    sys.exit(1)" 2>/dev/null; then up=1; break; fi
    sleep 1
  done
  if (( up )); then ok "$WEB_UNIT javob beryapti: 127.0.0.1:$PORT"
  else warn "$WEB_UNIT 30 s da javob bermadi — journalctl -u $WEB_UNIT -n 80"; fi

  step "7. Caddy"
  if (( CADDYSIZ )); then
    info "--caddysiz: oʻtkazib yuborildi"
  else
    detect_snippet
    local prev="" cf_backup=""
    if [[ -f "$SNIPPET" ]]; then prev="$(mktemp)"; cp -p "$SNIPPET" "$prev"; fi
    if (( ! SNIPPET_IMPORTED )) && (( CADDY_IMPORT )); then
      cf_backup="$CADDYFILE.$XIZMAT-bak.$(date +%Y%m%d-%H%M%S)"
      cp -p "$CADDYFILE" "$cf_backup"
      printf '\n%s  # %s\n' "$IMPORT_LINE" "$MARK" >> "$CADDYFILE"
      SNIPPET="$DEFAULT_SNIPPET"; SNIPPET_IMPORTED=1
      ok "Caddyfile ga import qoʻshildi (zaxira: $cf_backup)"
    fi
    [[ -d "$(dirname "$SNIPPET")" ]] || install -d -m 755 "$(dirname "$SNIPPET")"
    render "$SCRIPT_DIR/caddy/site.caddy.tmpl" > "$SNIPPET.tmp"
    chmod 644 "$SNIPPET.tmp"; mv "$SNIPPET.tmp" "$SNIPPET"
    if caddy_validate; then
      systemctl reload caddy && ok "caddy validate ok, reload — https://$DOMEN"
    else
      say "  caddy validate xato / ошибка:"; sed 's/^/    /' "/tmp/$XIZMAT-caddy-validate.log" | tail -15
      if [[ -n "$prev" ]]; then mv "$prev" "$SNIPPET"; else rm -f "$SNIPPET"; fi
      if [[ -n "$cf_backup" ]]; then cp -p "$cf_backup" "$CADDYFILE"; fi
      warn "Caddy oʻzgarishlari qaytarildi, reload qilinmadi / изменения Caddy откатаны"
    fi
    if [[ -n "$prev" && -f "$prev" ]]; then rm -f "$prev"; fi
    if (( ! SNIPPET_IMPORTED )); then
      warn "Caddyfile oxiriga OʻZINGIZ qoʻshing, keyin 'caddy validate && systemctl reload caddy': $IMPORT_LINE"
    fi
  fi

  step "8. Egasining akkaunti / аккаунт владельца"
  if [[ -f "$OWNER_DONE" ]]; then
    ok "avval yaratilgan"
  elif (( EGASIZ )) || [[ ! -t 0 ]]; then
    info "keyin: sudo -u $SH_USER env HOME=$ROOT_DIR COMPANY_DIR=$COMPANY $VENV/bin/hrapp owner --login <login>"
  else
    local login="$OWNER_LOGIN"
    while [[ -z "$login" ]]; do
      read -r -p "  Egasining logini / логин владельца: " login </dev/tty
      [[ "$login" =~ ^[A-Za-z0-9._@-]{3,64}$ ]] || { say "  3–64 belgi: harf, raqam, . _ @ -"; login=""; }
    done
    say "  Parolni hrapp oʻzi soʻraydi (koʻrinmaydi, tarixga yozilmaydi; birinchi kirishda almashtiriladi)."
    if as_app "$VENV/bin/hrapp" owner --login "$login" </dev/tty >/dev/tty 2>&1; then
      install -o "$SH_USER" -g "$SH_USER" -m 600 /dev/null "$OWNER_DONE"
      ok "egasi '$login' yaratildi"
    else
      warn "egasi yaratilmadi — qayta: sudo -u $SH_USER env HOME=$ROOT_DIR COMPANY_DIR=$COMPANY $VENV/bin/hrapp owner --login $login"
    fi
  fi

  trap - ERR
  next_steps
}

next_steps() {
  local run="sudo -u $SH_USER env HOME=$ROOT_DIR COMPANY_DIR=$COMPANY $VENV/bin/hrapp"
  step "Keyingi qadamlar / дальше (README: deploy/README.md)"
  say "  1) Tokenlarni yozing / впишите токены:  sudo -u $SH_USER nano $ENV_FILE  (yoki sudoedit)"
  say "     TELEGRAM_BOT_TOKEN, ONBOARDING_BOT_TOKEN, HR_CANDIDATE_BOT_TOKEN,"
  say "     HR_TG_API_ID, HR_TG_API_HASH, HR_TG_SESSION, HH_CLIENT_ID, HH_CLIENT_SECRET, HH_REDIRECT_URI,"
  say "     HH_USER_AGENT_CONTACT, HR_FINANCE_MCP_TOKEN"
  say "  2) Claude kirish / вход Claude:  sudo -u $SH_USER -H claude   (obuna bilan oʻzingiz kirasiz, /exit)"
  say "  3) hh.uz:  $run hh login"
  say "  4) Botlar va scheduler ni yoqish / включить:"
  say "     sudo systemctl enable --now $XIZMAT-bots $XIZMAT-scheduler && sudo systemctl restart $WEB_UNIT"
  say "  5) Tekshirish / проверка:  systemctl status ${UNITS[*]} ; journalctl -u $WEB_UNIT -f ;"
  say "     $run check"
  if [[ -n "$DOMEN" ]]; then say "  Sayt / сайт: https://$DOMEN"; fi
  say "  Olib tashlash / откат: sudo $0 --kompaniya $KFILE --qaytar [--bazani-ham]"
}

# ------------------------------------------------------------------ QAYTAR
confirm() {   # confirm "savol" "kutilgan javob"
  (( HA )) && return 0
  [[ -t 0 ]] || die "tasdiq kerak: terminalda ishga tushiring yoki --ha / нужно подтверждение" 2
  local ans; read -r -p "$1 " ans </dev/tty
  [[ "$ans" == "$2" ]]
}

do_rollback() {
  step "Qaytarish / откат: $K_ID ($K_NOMI) — faqat \"$MARK\" belgisi borlar"
  confirm "$XIZMAT ($K_NOMI) ni olib tashlaymizmi? (zaxira /var/backups ga) [ha/yoʻq]:" "ha" || die "bekor qilindi / отменено" 1
  local stamp backup u
  stamp="$(date +%Y%m%d-%H%M%S)"
  backup="/var/backups/$XIZMAT-$stamp"

  step "1. systemd"
  for u in "${UNITS[@]}"; do
    if unit_ours "$u"; then
      systemctl disable --now "$u" >/dev/null 2>&1 || true
      rm -f "/etc/systemd/system/$u.service"
      ok "$u olib tashlandi"
    elif [[ -f "/etc/systemd/system/$u.service" ]]; then
      warn "$u.service bizniki emas — tegmadik"
    fi
  done
  for u in "$XIZMAT-odoo-sync.timer" "$XIZMAT-odoo-sync.service"; do   # the hourly Odoo sync: ours by the mark
    if file_ours "/etc/systemd/system/$u"; then
      systemctl disable --now "$u" >/dev/null 2>&1 || true
      rm -f "/etc/systemd/system/$u"
      ok "$u olib tashlandi"
    fi
  done
  for u in "$XIZMAT-zaxira.timer" "$XIZMAT-zaxira.service"; do   # the nightly backup: User=postgres, ours by the mark
    if file_ours "/etc/systemd/system/$u"; then
      systemctl disable --now "$u" >/dev/null 2>&1 || true
      rm -f "/etc/systemd/system/$u"
      ok "$u olib tashlandi (zaxiralar qoldi: /var/backups/$XIZMAT-db)"
    fi
  done
  systemctl daemon-reload
  systemctl reset-failed "${UNITS[@]/%/.service}" >/dev/null 2>&1 || true

  step "2. Caddy"
  local f moved=() saved
  if command -v caddy >/dev/null && [[ -d /etc/caddy ]]; then
    install -d -m 700 "$backup"
    while IFS= read -r f; do
      [[ "$f" == "$CADDYFILE" ]] && continue
      file_ours "$f" || continue
      saved="$backup/caddy-$(basename "$f")"
      mv "$f" "$saved"; moved+=("$f|$saved")
    done < <(grep -rlsxF "# $MARK" /etc/caddy 2>/dev/null || true)
    if (( ${#moved[@]} )); then
      if caddy_validate; then
        systemctl reload caddy && ok "snippet olib tashlandi, caddy reload"
      else
        local m; for m in "${moved[@]}"; do mv "${m#*|}" "${m%%|*}"; done
        warn "snippetsiz caddy validate xato — snippet joyiga qaytarildi, reload qilinmadi:"
        tail -5 "/tmp/$XIZMAT-caddy-validate.log" | sed 's/^/    /'
      fi
    else info "snippet topilmadi"; fi
    if grep -qF "# $MARK" "$CADDYFILE" 2>/dev/null; then
      info "Caddyfile dagi '$IMPORT_LINE  # $MARK' qatori qoldirildi (zararsiz, boshqa kompaniyaga ham kerak boʻlishi mumkin)"
    fi
  fi

  step "3. Zaxira / бэкап → $backup"
  install -d -m 700 "$backup"
  local db_ours="" role_ours=""
  if command -v psql >/dev/null; then
    db_ours="$(pg -c "select 1 from pg_database where datname='$DB' and shobj_description(oid,'pg_database')='$MARK'" 2>/dev/null || true)"
    role_ours="$(pg -c "select 1 from pg_roles where rolname='$ROLE' and shobj_description(oid,'pg_authid')='$MARK'" 2>/dev/null || true)"
  fi
  if [[ -n "$db_ours" ]]; then
    (cd / && sudo -u postgres pg_dump -Fc "$DB") > "$backup/$DB.dump"
    chmod 600 "$backup/$DB.dump"
    ok "pg_dump → $backup/$DB.dump"
  fi
  if root_ours; then
    if [[ -f "$ENV_FILE" ]]; then cp -p "$ENV_FILE" "$backup/env"; chmod 600 "$backup/env"; ok ".env → $backup/env"; fi
    if [[ -d "$COMPANY" ]]; then tar -C "$ROOT_DIR" -czf "$backup/company.tgz" company; chmod 600 "$backup/company.tgz"; ok "company → $backup/company.tgz"; fi
    if [[ -d "$ROOT_DIR/.claude" ]]; then tar -C "$ROOT_DIR" -czf "$backup/claude.tgz" .claude; chmod 600 "$backup/claude.tgz"; fi
  fi

  step "4. $ROOT_DIR"
  if root_ours; then
    if getent passwd "$SH_USER" >/dev/null && [[ "$(getent passwd "$SH_USER" | cut -d: -f5)" == "$USER_MARK" ]]; then
      pkill -u "$SH_USER" >/dev/null 2>&1 || true
    fi
    rm -rf "$ROOT_DIR"
    ok "oʻchirildi"
  elif [[ -e "$ROOT_DIR" ]]; then
    warn "$ROOT_DIR da bizning belgi yoʻq — tegmadik"
  else info "yoʻq"; fi

  step "5. Baza va rol / база и роль"
  if (( BAZANI_HAM )); then
    if [[ -n "$db_ours" || -n "$role_ours" ]]; then
      confirm "Baza '$DB' va rol '$ROLE' OʻCHIRILADI (zaxira: $backup). Tasdiq uchun '$DB' deb yozing:" "$DB" \
        || die "bekor qilindi — baza qoldi" 1
      if [[ -n "$db_ours" ]]; then pg -c "DROP DATABASE $DB WITH (FORCE)"; ok "baza $DB oʻchirildi"; fi
      if [[ -n "$role_ours" ]]; then pg -c "DROP ROLE $ROLE"; ok "rol $ROLE oʻchirildi"; fi
    else info "bizning baza/rol yoʻq"; fi
  else
    info "baza va rol QOLDI (oʻchirish: --bazani-ham)"
  fi

  step "6. Foydalanuvchi $SH_USER"
  if getent passwd "$SH_USER" >/dev/null; then
    if [[ "$(getent passwd "$SH_USER" | cut -d: -f5)" == "$USER_MARK" ]]; then
      if pgrep -u "$SH_USER" >/dev/null 2>&1; then warn "$SH_USER jarayonlari hali bor — userdel keyinroq"
      else userdel "$SH_USER" && ok "oʻchirildi"; fi
    else warn "$SH_USER bizniki emas — tegmadik"; fi
  fi

  step "Tayyor / готово"
  say "  Zaxira / бэкап: $backup"
  say "  Tiklash: pg_restore -d $DB $backup/$DB.dump ; tar -C $ROOT_DIR -xzf $backup/company.tgz"
}

# ------------------------------------------------------------------ main
check_os
need_root
if [[ "$MODE" != "tekshir" ]]; then start_log; fi     # --tekshir diskka hech narsa yozmaydi

case "$MODE" in
  tekshir)
    check_all
    print_plan
    summary_checks
    (( ${#BLOCKS[@]} == 0 )) || exit 3
    say ""
    say "Hech narsa oʻzgarmadi / ничего не изменено. Davomi: sudo $0 --kompaniya $KFILE --bajar --domen ${DOMEN:-<domen>}"
    ;;
  bajar)
    check_all
    summary_checks
    (( ${#BLOCKS[@]} == 0 )) || die "avval yuqoridagi muammolarni hal qiling / сначала исправьте проблемы выше" 3
    print_plan
    do_install
    ;;
  qaytar)
    do_rollback
    ;;
esac
