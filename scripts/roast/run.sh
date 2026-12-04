#!/usr/bin/env bash
# The hard questions ("roast") for a company's agents, asked of its real model and systems, every answer saved with the
# tools it used and how long it took, for a person to read against the file's last column (README.md beside this file).
#
#   scripts/roast/run.sh <questions.tsv> <out folder> [how many at once, default 3]
#
# The company asked: AGENTCO_ASK, the command that asks one question (the question and --agent are added), e.g.
#   AGENTCO_ASK="./bin/agentco ask --company ../client-x"                                   (a native install)
#   AGENTCO_ASK="docker exec rba-local-runtime-1 python -m agentco ask --company /company"  (services/company)
# Only questions: a write tool an agent asks for waits for an approval, as always; nothing is approved from here.
set -u
questions="${1:?questions.tsv}"; out="${2:?out folder}"; at_once="${3:-3}"
: "${AGENTCO_ASK:=./bin/agentco ask}"
mkdir -p "$out"
export MSYS_NO_PATHCONV=1 AGENTCO_ASK out

one() {
  id="$1"; agent="$2"; q="$3"; expect="$4"; f="$out/$id.txt"; start=$(date +%s)
  { echo "AGENT: $agent"; echo "Q: $q"; echo "GOOD: $expect"; echo "-----"; } > "$f"
  # shellcheck disable=SC2086 — AGENTCO_ASK is a command line on purpose
  timeout 900 $AGENTCO_ASK --agent "$agent" "$q" >> "$f" 2>&1
  echo "----- exit $? · $(( $(date +%s) - start )) s" >> "$f"
  echo "$id $agent $(( $(date +%s) - start )) s"
}
export -f one

tail -n +2 "$questions" | while IFS=$'\t' read -r id agent q expect; do
  [ -n "$id" ] && printf '%s\0%s\0%s\0%s\0' "$id" "$agent" "$q" "$expect"
done | xargs -0 -n4 -P "$at_once" bash -c 'one "$0" "$1" "$2" "$3"'
echo "answers in $out"
