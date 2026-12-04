#!/usr/bin/env bash
# Our server's end of the tunnel to the company's own server in a two-server install (docs/two-servers.md).
# Ubuntu 22.04 / 24.04, as root:
#
#   sudo scripts/app-tunnel.sh init           WireGuard here; prints the line to run on the company's server
#   sudo scripts/app-tunnel.sh peer <key>     the key scripts/data-server.sh printed there; then checks the tunnel
#   sudo scripts/app-tunnel.sh status
#
# This server is 10.77.0.1, theirs 10.77.0.2. Their server connects to this one (UDP 51820, the only port opened);
# through the tunnel this server reaches their PostgreSQL, and nothing here answers anything they send: only replies
# to our own connections come back in.
set -euo pipefail

IF=agentco
HERE=10.77.0.1
THEIRS=10.77.0.2
PORT=51820
CONF=/etc/wireguard/$IF.conf

die() { echo "✗ $*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || die "run it as root: sudo $0 …"

write_conf() {   # $1: their key, or empty before data-server.sh has run
  umask 077
  {
    echo "# The tunnel to the company's own server (scripts/app-tunnel.sh). Nothing they send is answered."
    echo "[Interface]"
    echo "Address = $HERE/24"
    echo "ListenPort = $PORT"
    echo "PrivateKey = $(cat /etc/wireguard/$IF.key)"
    echo "PostUp = iptables -I INPUT 1 -i %i -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT; iptables -I INPUT 2 -i %i -j DROP"
    echo "PostDown = iptables -D INPUT -i %i -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT; iptables -D INPUT -i %i -j DROP"
    if [ -n "$1" ]; then
      echo
      echo "[Peer]"
      echo "PublicKey = $1"
      echo "AllowedIPs = $THEIRS/32"
    fi
  } > "$CONF"
}

case "${1:-}" in
  init)
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -q >/dev/null
    apt-get install -y -q wireguard iptables >/dev/null
    umask 077
    [ -s /etc/wireguard/$IF.key ] || wg genkey > /etc/wireguard/$IF.key
    PEER="$(sed -n 's/^PublicKey = //p' "$CONF" 2>/dev/null || true)"
    write_conf "$PEER"
    if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then ufw allow $PORT/udp >/dev/null; fi
    systemctl enable -q wg-quick@$IF
    systemctl restart wg-quick@$IF
    IP="$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p')"
    [ -n "$IP" ] || IP=PUBLIC_IP_OF_THIS_SERVER
    echo
    echo "✓ This end is ready. On the company's server, as root (the company's id as in its company.yaml):"
    echo
    echo "    sudo bash data-server.sh --company <id> --peer-key $(wg pubkey < /etc/wireguard/$IF.key) --endpoint $IP:$PORT"
    echo
    echo "  (if $IP is not this server's public IP address, use the public one; the provider's firewall must let UDP $PORT in)"
    ;;
  peer)
    KEY="${2:-}"
    [[ "$KEY" =~ ^[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=$ ]] || die "the key data-server.sh printed on the company's server"
    [ -s /etc/wireguard/$IF.key ] || die "run init first"
    write_conf "$KEY"
    systemctl restart wg-quick@$IF
    for _ in $(seq 1 30); do
      if ping -c 1 -W 1 $THEIRS >/dev/null 2>&1; then
        echo "✓ The tunnel works: $(ping -c 5 -q $THEIRS | tail -1)"
        echo "  Next: ./bin/agentco setup → \"on the company's own server\" → the DATABASE_URL data-server.sh printed"
        exit 0
      fi
      sleep 1
    done
    die "no answer from $THEIRS yet: is data-server.sh done there, and does the provider's firewall let UDP $PORT in here?"
    ;;
  status)
    wg show $IF || true
    ping -c 3 -q $THEIRS || true
    ;;
  *) die "init | peer <key> | status (see the top of this file)" ;;
esac
