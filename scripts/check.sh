#!/usr/bin/env bash
# Bramka jakości: szybki check, który musi przejść przed scaleniem.
# Uruchamiany lokalnie, w sesji Claude i w CI (job "check"). Kończy się błędem, gdy cokolwiek nie przejdzie.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== 1/3 składnia Pythona"
python3 -m compileall -q custom_components tests

echo "== 2/3 pliki JSON"
for f in hacs.json custom_components/qvcloud/manifest.json custom_components/qvcloud/strings.json custom_components/qvcloud/translations/*.json; do
  python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$f" || { echo "Niepoprawny JSON: $f" >&2; exit 1; }
done

echo "== 3/3 testy (regresje + akceptacyjne)"
python3 -m pytest -q tests
echo "OK: scripts/check.sh przeszedł"
