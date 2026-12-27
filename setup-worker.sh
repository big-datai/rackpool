#!/bin/bash
# Run ON each worker Mac. Prints what it would do; add --apply to do it, --undo to revert.
set -euo pipefail
mode=${1:---dry-run}
case $mode in --dry-run|--apply|--undo) ;; *) echo "usage: $0 [--dry-run|--apply|--undo]"; exit 2;; esac
[ "$(uname)" = Darwin ] || { echo "macOS only"; exit 1; }
do_() { echo "+ $*"; [ "$mode" = --dry-run ] || "$@"; }
if [ "$mode" = --undo ]; then
  do_ sudo pmset -a disablesleep 0
  do_ sudo pmset -c sleep 1
  echo "Remote Login left on; turn it off in System Settings > General > Sharing."
  exit
fi
xcode-select -p >/dev/null 2>&1 || echo "NOTE: git is missing; run 'xcode-select --install' on this Mac before it can take jobs"
if nc -z 127.0.0.1 22 >/dev/null 2>&1; then echo "ok Remote Login already on"
else do_ sudo systemsetup -setremotelogin on   # needs Full Disk Access; or use Settings > Sharing
fi
do_ sudo pmset -c sleep 0 tcpkeepalive 1 womp 1                 # never sleep on charger
do_ sudo pmset -a disablesleep 1          # stay awake with lid closed (ALSO on battery: don't bag it)
echo "Host: $(scutil --get LocalHostName).local   User: $(whoami)"
fdesetup status || true
