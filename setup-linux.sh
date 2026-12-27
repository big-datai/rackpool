#!/bin/bash
# Run ON a Linux worker. Shows what it would do; --apply does it (asks for sudo).
# --headless also stops the desktop: closes every open window until reboot or
# `sudo systemctl start display-manager`. NoMachine then uses a virtual screen.
set -uo pipefail
apply='' headless=''
for a in "$@"; do case $a in --apply) apply=1;; --headless) headless=1;; *) echo "usage: $0 [--apply] [--headless]"; exit 2;; esac; done
[ "$(uname)" = Linux ] || { echo "Linux only"; exit 1; }
do_() { echo "+ $*"; [ -z "$apply" ] || "$@"; }
export DBUS_SESSION_BUS_ADDRESS=${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/$(id -u)/bus}
# never sleep, never blank the screen
do_ sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
if command -v gsettings >/dev/null; then
  do_ gsettings set org.gnome.desktop.session idle-delay 0
  do_ gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type nothing
fi
# NoMachine: no monitor icon or pop-ups
cfg=/usr/NX/etc/node.cfg
if [ -f "$cfg" ]; then
  changed=
  for k in DisplayMonitorIcon DisplayMonitorNotifications; do
    grep -qE "^$k 0" "$cfg" && { echo "ok $k 0"; continue; }
    changed=1
    if grep -qE "^#? *$k " "$cfg"; then do_ sudo sed -i -E "s/^#? *$k .*/$k 0/" "$cfg"
    else echo "+ add '$k 0' to $cfg"; [ -z "$apply" ] || echo "$k 0" | sudo tee -a "$cfg" >/dev/null; fi
  done
  [ -z "$changed" ] || do_ sudo /etc/NX/nxserver --restart
fi
[ -z "$headless" ] || do_ sudo systemctl stop display-manager
[ -n "$apply" ] || echo "Nothing changed. Add --apply to do this."
