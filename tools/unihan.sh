#!/bin/bash
# tools/unihan.sh
#
# Puts the Unihan files order.py and the stroke counts read into work/unihan
# (not committed): the version hanzi_order.tsv was made from, by its SHA-256.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION=18.0.0
SUM=4c93ea9c1f636451729a840978f1667a53886af37ba854fdcce109721c63d43e
[ -s work/unihan/Unihan_IRGSources.txt ] && exit 0
mkdir -p work/unihan
zip=$(mktemp)
trap 'rm -f "$zip"' EXIT
curl -fsSL --retry 3 --max-time 120 -o "$zip" "https://www.unicode.org/Public/$VERSION/ucd/Unihan.zip"
python3 - "$zip" "$SUM" <<'EOF'
import hashlib, sys, zipfile
data = open(sys.argv[1], 'rb').read()
got = hashlib.sha256(data).hexdigest()
if got != sys.argv[2]:
    sys.exit(f'Unihan.zip is {got}, not the one expected')
with zipfile.ZipFile(sys.argv[1]) as z:
    z.extractall('work/unihan', [n for n in z.namelist() if n.startswith('Unihan_') and '/' not in n])
EOF
