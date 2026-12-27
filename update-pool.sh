#!/bin/bash
# Installs this folder's rack on this Mac and every machine that runs rack itself. Tests first: nothing is installed when one fails.
#   ./update-pool.sh            tests, then install
#   ./update-pool.sh --check    only say which machines have which version
set -euo pipefail
cd "$(dirname "$0")"
want=$(shasum -a 256 rack | cut -c1-12)
have() { if [ "$1" = here ]; then shasum -a 256 ~/.local/bin/rack; else ssh -n -o BatchMode=yes -o ConnectTimeout=5 "$1" 'f=$HOME/.local/bin/rack; [ -e $f ] && { shasum -a 256 $f || sha256sum $f; }' 2>/dev/null; fi | cut -c1-12; }
hosts=$(sed 's/#.*//' ~/.config/rack/hosts | awk 'NF {print $1}')
if [ "${1:-}" != --check ]; then
  python3 test_rack.py
  install -m755 rack ~/.local/bin/rack
  for h in $hosts; do
    [ -n "$(have "$h" || true)" ] || continue   # a pure worker needs no rack
    scp -q rack "$h:.local/bin/rack.new" && ssh -n "$h" 'chmod 755 ~/.local/bin/rack.new && mv ~/.local/bin/rack.new ~/.local/bin/rack'
  done
  launchctl kickstart -k "gui/$(id -u)/local.rack.ui" 2>/dev/null || true
fi
for h in here $hosts; do v=$(have "$h" || true); echo "$h: ${v:-no rack (worker only) or offline} $([ "$v" = "$want" ] && echo current || { [ -z "$v" ] || echo OLD; })"; done
