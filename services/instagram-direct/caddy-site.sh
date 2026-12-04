#!/usr/bin/env bash
# The webhook's HTTPS address: a Caddy site that passes https://$DOMAIN$WEBHOOK_PATH to the bridge on 127.0.0.1, and
# nothing else (every other path: 404). Ubuntu/Debian with Caddy installed, as root. Idempotent: run it again to change
# the domain.
#
#   DOMAIN=ig.example.uz bash caddy-site.sh
#
# The platform rewrites /etc/caddy/Caddyfile with its own sites only (./bin/agentco front public, ui public), so a
# systemd path unit (agentco-instagram-direct-caddy.path) puts this site's block back each time the file changes.
set -euo pipefail

DOMAIN="${DOMAIN:?DOMAIN=ig.example.uz is needed (its DNS A record points to this server)}"
PORT="${PORT:-8350}"
WEBHOOK_PATH="${WEBHOOK_PATH:-/webhook}"
ETC=/etc/agentco-instagram-direct
MARK="# agentco-instagram-direct:"

[ "$(id -u)" = 0 ] || { echo "run it as root"; exit 1; }
command -v caddy >/dev/null || { echo "Caddy is not installed (./bin/agentco ui public installs it)"; exit 1; }
[[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ ]] || { echo "DOMAIN: letters, digits, dots and dashes only"; exit 1; }
[[ "$PORT" =~ ^[0-9]+$ ]] || { echo "PORT: a number"; exit 1; }
[[ "$WEBHOOK_PATH" =~ ^/[A-Za-z0-9/_-]*$ ]] || { echo "WEBHOOK_PATH: e.g. /webhook"; exit 1; }

install -d -m 755 "$ETC"
cat > "$ETC/site.caddy" <<EOF
$MARK $DOMAIN (services/instagram-direct). Kept here by agentco-instagram-direct-caddy.path when the platform rewrites this file.
$DOMAIN {
	request_body {
		max_size 1MiB
	}
	handle $WEBHOOK_PATH {
		reverse_proxy 127.0.0.1:$PORT
	}
	handle /media/* {
		reverse_proxy 127.0.0.1:$PORT
	}
	handle {
		respond 404
	}
}
EOF

cat > "$ETC/keep-site.sh" <<'EOF'
#!/usr/bin/env bash
# Put the Instagram webhook's block back into /etc/caddy/Caddyfile when it is missing.
set -euo pipefail
F=/etc/caddy/Caddyfile
grep -qF "# agentco-instagram-direct:" "$F" 2>/dev/null && exit 0
tmp=$(mktemp); chmod 644 "$tmp"
{ cat "$F" 2>/dev/null || true; printf '\n'; cat /etc/agentco-instagram-direct/site.caddy; } > "$tmp"
if runuser -u caddy -- caddy validate --config "$tmp" --adapter caddyfile >/dev/null 2>&1; then
  install -m 644 "$tmp" "$F"
  systemctl reload caddy || systemctl restart caddy
else
  echo "the Caddyfile with the Instagram webhook did not validate; left as it was" >&2
fi
rm -f "$tmp"
EOF
chmod 755 "$ETC/keep-site.sh"

cat > /etc/systemd/system/agentco-instagram-direct-caddy.service <<EOF
[Unit]
Description=Keep the Instagram webhook's site in the Caddyfile
[Service]
Type=oneshot
ExecStart=$ETC/keep-site.sh
EOF
cat > /etc/systemd/system/agentco-instagram-direct-caddy.path <<EOF
[Unit]
Description=Watch the Caddyfile for the Instagram webhook's site
[Path]
PathChanged=/etc/caddy/Caddyfile
[Install]
WantedBy=multi-user.target
EOF

# another domain before: its block goes, so the new one is added
if grep -qF "$MARK" /etc/caddy/Caddyfile 2>/dev/null && ! grep -qF "$MARK $DOMAIN " /etc/caddy/Caddyfile; then
  python3 - <<'PY'
import re
p = "/etc/caddy/Caddyfile"
s = open(p, encoding="utf-8").read()
s = re.sub(r"\n?# agentco-instagram-direct:.*?\n[^\n]+ \{\n(?:\t[^\n]*\n)*\}\n?", "\n", s, flags=re.S)
open(p, "w", encoding="utf-8").write(s)
PY
fi

systemctl daemon-reload
systemctl enable --now agentco-instagram-direct-caddy.path >/dev/null
"$ETC/keep-site.sh"
echo "webhook address: https://$DOMAIN$WEBHOOK_PATH (Meta's App Dashboard → Instagram → API setup → Configure webhooks)"
