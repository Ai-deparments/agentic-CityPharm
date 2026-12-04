#!/usr/bin/env bash
# After ./install.sh on a new machine: prove the install runs, with no Claude key and no real license.
#
#   scripts/smoke_install.sh
#
# Makes a throwaway company (with its own database), a throwaway signing key and license (never ours: they live in a
# temporary folder), starts the company, checks that it is alive and answers on its API front, stops it, and drops the
# throwaway database again. No model is called. Used by .github/workflows/install.yml on fresh Linux and macOS machines.
set -euo pipefail
cd "$(dirname "$0")/.."
WORK="$(mktemp -d)"
ID="smoke-$(date +%s)-$$"
CO="$WORK/client-$ID"
export AGENTCO_VENDOR_DIR="$WORK/vendor" AGENTCO_LICENSE_KEYS="$WORK/license_keys.txt" AGENTCO_LANG=en
step() { printf '\n▶ %s\n' "$*"; }

step "a throwaway company: $ID"
mkdir -p "$CO"
.venv/bin/python - "$CO" "$ID" <<'EOF'
import sys, yaml
from pathlib import Path
cfg = yaml.safe_load(Path("clients/examples/demo-fastfood/company.yaml").read_text())
cfg["company"]["id"], cfg["company"]["name"] = sys.argv[2], "Smoke Test Burger"
cfg.setdefault("llm", {})["provider"] = "anthropic"
cfg["people"] = [{"name": "Owner", "telegram_id": 1, "owner": True}]
Path(sys.argv[1], "company.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))
EOF
printf 'ANTHROPIC_API_KEY=placeholder-for-the-smoke-test\n' > "$CO/.env"     # start only checks that one is set
chmod 600 "$CO/.env"

cleanup() {
  ./bin/agentco stop --company "$CO" >/dev/null 2>&1 || true
  .venv/bin/python -c "import sys; from agentco.database import drop; drop(sys.argv[1])" "$ID" \
    || echo "  (the throwaway database agentco_${ID//-/_} is left in PostgreSQL)"
  rm -rf "$WORK"
}
trap cleanup EXIT

step "its database"
./bin/agentco db create --company "$CO"

step "a throwaway signing key and license"
./bin/agentco license keygen --label smoke >/dev/null
./bin/agentco license issue --company "$CO" --months 1 --contact smoke

step "an API front, then start"
./bin/agentco front add app --api --company "$CO" >/dev/null
./bin/agentco start --company "$CO"

step "alive?"
for _ in $(seq 1 30); do
  ./bin/agentco status --company "$CO" | grep -q "last sign of life" && break
  sleep 1
done
./bin/agentco status --company "$CO"
KEY="$(grep '^APP_API_KEY=' "$CO/.env" | cut -d= -f2-)"
PORT="$(.venv/bin/python -c "import yaml,sys; print(yaml.safe_load(open(sys.argv[1]))['fronts']['app']['port'])" "$CO/company.yaml")"
for _ in $(seq 1 30); do
  curl -fsS -H "Authorization: Bearer $KEY" "http://127.0.0.1:$PORT/v1/front" >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS -H "Authorization: Bearer $KEY" "http://127.0.0.1:$PORT/v1/front"
echo
code="$(curl -s -o /dev/null -w '%{http_code}' -H 'Authorization: Bearer wrong-key-wrong-key' "http://127.0.0.1:$PORT/v1/front")"
[ "$code" = 401 ] || { echo "a wrong key got HTTP $code"; exit 1; }

printf '\n✓ installed, licensed, started and answering on this machine\n'
