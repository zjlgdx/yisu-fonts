#!/bin/bash
# tools/cloud_setup.sh
#
# Readies a Claude Code cloud session for work on the fonts: potrace, a CJK
# font for the sheets' labels, .venv with requirements.txt, gitleaks, Unihan.
# .claude/settings.json runs it when a session starts. Anywhere else it does
# nothing. What it could not get is said and the session starts all the same.
[ "${CLAUDE_CODE_REMOTE:-}" = true ] || exit 0
cd "$(dirname "$0")/.." || exit 0
SUDO=$([ "$(id -u)" = 0 ] || echo sudo)
LOG=$(mktemp -d)

system() {
  command -v potrace && [ -e /usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc ] && return 0
  $SUDO apt-get update -qq || true      # one source that is down must not stop the rest
  DEBIAN_FRONTEND=noninteractive $SUDO apt-get install -y -qq --no-install-recommends potrace fonts-noto-cjk
}

venv() {
  .venv/bin/python -c 'import fontTools, numpy, PIL, ots' && return 0
  if command -v uv; then
    uv venv -q --clear --python '>=3.12' .venv && uv pip install -q --python .venv/bin/python -r requirements.txt
  else
    python3 -m venv --clear .venv && .venv/bin/pip install -q -r requirements.txt
  fi
}

leaks() {
  command -v gitleaks && return 0
  local v=8.30.1 sum=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb tgz=$LOG/gitleaks.tgz
  curl -fsSL --retry 3 --max-time 120 -o "$tgz" "https://github.com/gitleaks/gitleaks/releases/download/v$v/gitleaks_${v}_linux_x64.tar.gz" &&
    echo "$sum  $tgz" | sha256sum -c - && $SUDO tar -xzf "$tgz" -C /usr/local/bin gitleaks
}

unihan() { bash tools/unihan.sh; }

for step in system venv leaks unihan; do
  { "$step" >"$LOG/$step" 2>&1 || echo "$step" >"$LOG/$step.failed"; } &
done
wait
missing=$(cat "$LOG"/*.failed 2>/dev/null | tr '\n' ' ')
if [ -z "$missing" ]; then
  echo "The fonts' tools are ready: .venv, potrace, gitleaks, work/unihan."
else
  echo "tools/cloud_setup.sh could not set up: $missing(logs in $LOG). unihan needs www.unicode.org among the environment's allowed domains; only tools/hz_count.py and new rows need it."
fi
exit 0
