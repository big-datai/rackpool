#!/bin/bash
# Optional. Run on your main computer: lets other machines hand out jobs too.
#   ./link-pool.sh "mini air" "linux mini air"    first who may send jobs, then who may receive them
# All names are aliases from your ~/.ssh/config. Each sender gets its own key without a passphrase, which can
# run any command on the receivers as your user there. Only link machines you own.
set -uo pipefail
[ $# -eq 2 ] || { echo "usage: $0 \"sender ...\" \"receiver ...\""; exit 2; }
cd "$(dirname "$0")" || exit 1
senders=$1 receivers=$2
S() { ssh -o BatchMode=yes -o LogLevel=ERROR "$@"; }
val() { ssh -G "$1" | awk -v k="$2" '$1==k{print $2; exit}'; }
for m in $senders; do echo "=== $m"
  S "$m" 'mkdir -p ~/.local/bin ~/.config/rack; [ -f ~/.ssh/rack_ed25519 ] || ssh-keygen -q -t ed25519 -N "" -C "rack@$(hostname -s)" -f ~/.ssh/rack_ed25519' </dev/null || continue
  scp -q rack "$m:.local/bin/rack" || continue
  pub=$(S "$m" 'cat ~/.ssh/rack_ed25519.pub' </dev/null); [ -n "$pub" ] || continue
  for t in $receivers; do [ "$t" = "$m" ] && continue
    h=$(val "$t" hostname); u=$(val "$t" user)
    # "restrict": this key can run commands but not forward ports or agents
    printf 'restrict %s\n' "$pub" | S "$t" 'read -r l; f=~/.ssh/authorized_keys; grep -qF "$l" $f || { [ -z "$(tail -c1 $f)" ] || echo >> $f; echo "$l" >> $f; }'
    # pass on host keys this machine already trusts
    ssh-keygen -F "$h" | grep -v '^#' | awk -v h="$(echo "$h" | tr '[:upper:]' '[:lower:]')" '{print h,$2,$3}' | S "$m" 'while read -r l; do grep -qF "$l" ~/.ssh/known_hosts || echo "$l" >> ~/.ssh/known_hosts; done'
    echo "$t $h $u" | S "$m" 'read -r t h u; f=~/.ssh/config; touch $f; chmod 600 $f; grep -qE "^Host $t\$" $f || printf "\nHost %s\n  HostName %s\n  User %s\n  IdentityFile ~/.ssh/rack_ed25519\n  IdentitiesOnly yes\n  LogLevel ERROR\n" $t $h $u >> $f; grep -qx $t ~/.config/rack/hosts 2>/dev/null || echo $t >> ~/.config/rack/hosts'
  done
  S "$m" '$HOME/.local/bin/rack status' </dev/null 2>&1
done
