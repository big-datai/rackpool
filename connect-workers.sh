#!/bin/bash
# Run on your MAIN computer: ./connect-workers.sh mini.local linux-box.local   (or user@host, or an alias from ~/.ssh/config)
# Asks for each worker's username, installs your SSH key there, and registers it with rack.
# You type the worker's password straight into ssh; nothing is stored.
set -uo pipefail
[ $# -gt 0 ] || { echo "usage: $0 host.local ..."; exit 2; }
hosts=${RACK_HOSTS:-$HOME/.config/rack/hosts}
mkdir -p "$(dirname "$hosts")"; touch "$hosts"
key=
for k in id_ed25519 id_ecdsa id_rsa; do [ -f "$HOME/.ssh/$k.pub" ] && { key=$HOME/.ssh/$k; break; }; done
if [ -z "$key" ]; then key=$HOME/.ssh/id_ed25519; ssh-keygen -t ed25519 -f "$key" || exit 1; fi
bad=0
for h in "$@"; do
  case $h in
    *@*) t=$h ;;
    *) read -r -p "Username on $h [$(whoami)]: " u; t="${u:-$(whoami)}@$h" ;;
  esac
  ssh-copy-id -i "$key.pub" "$t" || { echo "!! $t: could not install key"; bad=1; continue; }
  if ssh -o BatchMode=yes -o ConnectTimeout=5 "$t" 'git --version' </dev/null; then
    grep -qxF "$t" "$hosts" || echo "$t" >> "$hosts"
    echo "ok $t"
  else
    echo "!! $t: key login or git failed. Passphrase on the key? Load it once: ssh-add $key (macOS: ssh-add --apple-use-keychain $key)"
    echo "   No git there? macOS: xcode-select --install. Linux: install the package git"; bad=1
  fi
done
exit $bad
