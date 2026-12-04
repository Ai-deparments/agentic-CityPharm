#!/usr/bin/env bash
# The company's own server in a two-server install (docs/two-servers.md): its PostgreSQL database (every table, its
# settings, documents, spreadsheets and keys), the tunnel to our server, and its nightly backups. The only thing of
# ours that ever runs here; nothing of the platform's code is installed. Ubuntu 22.04 / 24.04, as root:
#
#   sudo bash data-server.sh --company <id> --peer-key <our server's key> --endpoint <our server's IP>:51820
#   sudo bash data-server.sh status
#
# Our server's key and the line to run come from `sudo scripts/app-tunnel.sh init` on ours. This prints this server's
# key (for `sudo scripts/app-tunnel.sh peer <key>` on ours) and, once, the company's DATABASE_URL for the setup there.
# Run it again to change the key or the endpoint: the database and its data stay; the password is made new.
#
# What it sets up: WireGuard (interface agentco, this server 10.77.0.2, ours 10.77.0.1) that this server opens to
# ours, so nothing here listens on the internet; PostgreSQL listening on localhost and the tunnel only, the company's
# login allowed only from our end of it; a nightly pg_dump at 03:30 kept 14 days in /var/backups/agentco, each run
# recorded in the company's own database (backup_runs), so our `agentco doctor` sees it.
set -euo pipefail

IF=agentco
HERE=10.77.0.2
OURS=10.77.0.1
CONF=/etc/wireguard/$IF.conf
BACKUPS=/var/backups/agentco

die() { echo "✗ $*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || die "run it as root: sudo bash $0 …"

if [ "${1:-}" = status ]; then
  wg show "$IF" || true
  systemctl --no-pager --lines=0 status postgresql wg-quick@$IF agentco-backup.timer || true
  ls -lt "$BACKUPS" 2>/dev/null | head -4 || true
  exit 0
fi

COMPANY="" PEER="" ENDPOINT=""
while [ $# -gt 0 ]; do
  case "$1" in
    --company) COMPANY="${2:-}"; shift 2 ;;
    --peer-key) PEER="${2:-}"; shift 2 ;;
    --endpoint) ENDPOINT="${2:-}"; shift 2 ;;
    *) die "unknown option $1 (see the top of this file)" ;;
  esac
done
[[ "$COMPANY" =~ ^[a-z0-9][a-z0-9_-]{0,39}$ ]] || die "--company: the company's id, as in its company.yaml (e.g. shifo)"
[[ "$PEER" =~ ^[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=$ ]] || die "--peer-key: our server's key, from app-tunnel.sh init"
[[ "$ENDPOINT" =~ ^[A-Za-z0-9.-]+:[0-9]{2,5}$ ]] || die "--endpoint: our server's address and port, e.g. 203.0.113.10:51820"
DB="agentco_${COMPANY//-/_}"

echo "· Installing PostgreSQL and WireGuard"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q >/dev/null
apt-get install -y -q postgresql wireguard iptables >/dev/null

echo "· The tunnel to our server"
umask 077
[ -s /etc/wireguard/$IF.key ] || wg genkey > /etc/wireguard/$IF.key
KEY="$(wg pubkey < /etc/wireguard/$IF.key)"
cat > "$CONF" <<EOF
# The tunnel to the platform's server (scripts/data-server.sh). Only its connection to PostgreSQL (and its ping) comes in.
[Interface]
Address = $HERE/24
PrivateKey = $(cat /etc/wireguard/$IF.key)
PostUp = iptables -I INPUT 1 -i %i -s $OURS -p tcp --dport 5432 -j ACCEPT; iptables -I INPUT 2 -i %i -s $OURS -p icmp --icmp-type echo-request -j ACCEPT; iptables -I INPUT 3 -i %i -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT; iptables -I INPUT 4 -i %i -j DROP
PostDown = iptables -D INPUT -i %i -s $OURS -p tcp --dport 5432 -j ACCEPT; iptables -D INPUT -i %i -s $OURS -p icmp --icmp-type echo-request -j ACCEPT; iptables -D INPUT -i %i -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT; iptables -D INPUT -i %i -j DROP

[Peer]
PublicKey = $PEER
Endpoint = $ENDPOINT
AllowedIPs = $OURS/32
PersistentKeepalive = 25
EOF
systemctl enable -q wg-quick@$IF
systemctl restart wg-quick@$IF

echo "· PostgreSQL: on localhost and the tunnel only"
VER="$(ls /etc/postgresql | sort -V | tail -1)"
[ -n "$VER" ] || die "PostgreSQL did not install"
PGCONF=/etc/postgresql/$VER/main
mkdir -p "$PGCONF/conf.d"
printf "# scripts/data-server.sh: localhost and the tunnel to the platform's server, nothing else\nlisten_addresses = 'localhost,%s'\n" \
  "$HERE" > "$PGCONF/conf.d/agentco.conf"
chmod 644 "$PGCONF/conf.d/agentco.conf"                      # umask 077 above: PostgreSQL must read it
LINE="host $DB $DB $OURS/32 scram-sha-256"
grep -qxF "$LINE" "$PGCONF/pg_hba.conf" || echo "$LINE" >> "$PGCONF/pg_hba.conf"
mkdir -p /etc/systemd/system/postgresql@.service.d          # the tunnel's address exists before PostgreSQL binds it
printf "[Unit]\nAfter=wg-quick@%s.service\nWants=wg-quick@%s.service\n" "$IF" "$IF" \
  > /etc/systemd/system/postgresql@.service.d/agentco.conf
systemctl daemon-reload

PASSWORD="$(head -c 24 /dev/urandom | base64 | tr -d '+/=' | head -c 32)"
runuser -u postgres -- psql -X -q -v ON_ERROR_STOP=1 <<EOF
DO \$\$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$DB') THEN ALTER ROLE $DB LOGIN PASSWORD '$PASSWORD';
  ELSE CREATE ROLE $DB LOGIN PASSWORD '$PASSWORD'; END IF;
END \$\$;
SELECT 'CREATE DATABASE $DB OWNER $DB' WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = '$DB')\gexec
REVOKE ALL ON DATABASE $DB FROM PUBLIC;
EOF
systemctl restart postgresql

echo "· Nightly backups in $BACKUPS, 14 days"
install -d -m 700 -o postgres -g postgres "$BACKUPS"
cat > /usr/local/sbin/agentco-backup <<'EOF'
#!/usr/bin/env bash
# One backup of the company's database (scripts/data-server.sh), recorded in its backup_runs table.
set -uo pipefail
DB="$1"; DIR=/var/backups/agentco; FILE="$DIR/$DB-$(date +%F).dump"
if OUT="$(pg_dump -Fc -d "$DB" -f "$FILE.part" 2>&1)" && mv "$FILE.part" "$FILE"; then
  SIZE="$(stat -c %s "$FILE")"
  find "$DIR" -name "$DB-*.dump" -mtime +14 -delete
  psql -X -q -d "$DB" -c "INSERT INTO backup_runs (at, ok, size) VALUES (now(), true, $SIZE)" >/dev/null 2>&1 || true
else
  rm -f "$FILE.part"
  WHY="$(printf '%s' "$OUT" | tail -1 | tr -d "'" | head -c 280)"
  psql -X -q -d "$DB" -c "INSERT INTO backup_runs (at, ok, detail) VALUES (now(), false, '$WHY')" >/dev/null 2>&1 || true
  exit 1
fi
EOF
chmod 755 /usr/local/sbin/agentco-backup
cat > /etc/systemd/system/agentco-backup.service <<EOF
[Unit]
Description=Backup of the company's database ($DB)
[Service]
Type=oneshot
User=postgres
ExecStart=/usr/local/sbin/agentco-backup $DB
EOF
cat > /etc/systemd/system/agentco-backup.timer <<EOF
[Unit]
Description=Nightly backup of the company's database
[Timer]
OnCalendar=*-*-* 03:30
Persistent=true
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable -q --now agentco-backup.timer

echo
echo "✓ Done. Two things for the platform's server:"
echo
echo "  1. This server's key, there:   sudo scripts/app-tunnel.sh peer $KEY"
echo "  2. In its setup, \"on the company's own server\", paste (shown only now; keep it nowhere else):"
echo
echo "     postgresql://$DB:$PASSWORD@$HERE:5432/$DB"
echo
