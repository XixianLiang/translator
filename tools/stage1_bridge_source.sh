#!/bin/bash
# Experimental local-only source for macOS Internet Sharing. Never touches lo0,
# Wi-Fi, NAT, or Internet Sharing itself. Run on the Mac, not over a remote shell.
set -euo pipefail

SERVICE='Thunderbolt Bridge'
DEVICE='bridge0'
IP='10.10.10.1'
MASK='255.255.255.255'
OLD_SERVICE='Translator MVP Anchor'
STATE="$(cd "$(dirname "$0")/.." && pwd)/.state/bridge-source.state"
NAT_PLIST='/Library/Preferences/SystemConfiguration/com.apple.nat.plist'

usage() { echo "Usage: $0 status | setup [--apply] | teardown [--apply]"; }
loopback_ok() { /sbin/ifconfig lo0 | /usr/bin/awk '$1=="inet" && $2=="127.0.0.1" {ok=1} END {exit !ok}'; }
bridge_has_ip() { /sbin/ifconfig "$DEVICE" | /usr/bin/awk -v ip="$IP" '$1=="inet" && $2==ip {ok=1} END {exit !ok}'; }
default_device() { /sbin/route -n get default 2>/dev/null | /usr/bin/awk '$1=="interface:" {print $2; exit}'; }
service_info() { /usr/sbin/networksetup -getinfo "$SERVICE"; }
sharing_off() {
  [[ -f "$NAT_PLIST" ]] || return 0
  local enabled
  enabled="$(/usr/libexec/PlistBuddy -c 'Print :NAT:Enabled' "$NAT_PLIST" 2>/dev/null)" || return 2
  [[ "$enabled" == '0' ]]
}
bridge_service_ok() {
  /usr/sbin/networksetup -listnetworkserviceorder | /usr/bin/awk -v wanted="$SERVICE" -v device="$DEVICE" '
    /^\([*0-9]+\) / {name=$0; sub(/^\([*0-9]+\) /,"",name); target=(name==wanted)}
    /^\(Hardware Port:/ {if (target && index($0,"Device: " device ")")) ok=1; target=0}
    END {exit !ok}'
}
old_anchor_off() {
  [[ "$(/usr/sbin/networksetup -getnetworkserviceenabled "$OLD_SERVICE" 2>/dev/null)" == 'Disabled' ]]
}
preflight() {
  bridge_service_ok || { echo "Expected $SERVICE on $DEVICE; no changes made." >&2; return 1; }
  [[ "$(/usr/sbin/networksetup -getnetworkserviceenabled "$SERVICE")" == 'Enabled' ]] || {
    echo "$SERVICE is disabled; no changes made." >&2; return 1;
  }
  old_anchor_off || { echo "Old lo0 anchor must remain disabled; no changes made." >&2; return 1; }
  loopback_ok || { echo "127.0.0.1 is missing; no changes made." >&2; return 1; }
  if sharing_off; then :; else echo "Turn off Internet Sharing before changing the source." >&2; return 1; fi
  [[ "$(default_device)" == 'en0' ]] || { echo "Default network route is not Wi-Fi en0; inspect first." >&2; return 1; }
}
manual_info_ok() {
  local info
  info="$(service_info)" || return 1
  [[ "$info" == *'Manual Configuration'* && "$info" == *"IP address: $IP"* && "$info" == *"Subnet mask: $MASK"* ]]
}
owned() { [[ -f "$STATE" ]] && /usr/bin/grep -Fqx "service=$SERVICE" "$STATE" && /usr/bin/grep -Fqx "device=$DEVICE" "$STATE"; }

cmd="${1:-}"; mode="${2:-}"
[[ "$cmd" == status || "$cmd" == setup || "$cmd" == teardown ]] || { usage >&2; exit 2; }
[[ -z "$mode" || "$mode" == '--apply' ]] || { usage >&2; exit 2; }
if [[ "$cmd" == status ]]; then
  echo "service=$SERVICE device=$DEVICE"
  service_info
  if bridge_has_ip; then echo "bridge_ip=$IP"; else echo 'bridge_ip=absent'; fi
  if loopback_ok; then echo 'loopback_127=present'; else echo 'loopback_127=MISSING'; fi
  echo "default_device=$(default_device)"
  if sharing_off; then echo 'internet_sharing=off'; else echo 'internet_sharing=on-or-unknown'; fi
  if owned; then echo 'owned_by_helper=yes'; else echo 'owned_by_helper=no'; fi
  exit 0
fi

preflight
if [[ "$cmd" == setup ]]; then
  [[ ! -e "$STATE" ]] || { echo "State file already exists; inspect status before setup." >&2; exit 1; }
  info="$(service_info)"
  [[ "$info" == *'DHCP Configuration'* && "$info" != *'Manual Configuration'* ]] || {
    echo "$SERVICE is not in its expected DHCP baseline; no changes made." >&2; exit 1;
  }
  if [[ "$mode" != '--apply' ]]; then
    echo "DRY RUN: set only '$SERVICE' ($DEVICE) to $IP/$MASK; then verify lo0 and default route."
    exit 0
  fi
  /usr/bin/sudo -v
  /usr/bin/sudo /usr/sbin/networksetup -setmanual "$SERVICE" "$IP" "$MASK"
  if ! manual_info_ok || ! bridge_has_ip || ! loopback_ok || [[ "$(default_device)" != 'en0' ]]; then
    echo 'Source validation failed; restoring Thunderbolt Bridge to DHCP.' >&2
    /usr/bin/sudo /usr/sbin/networksetup -setdhcp "$SERVICE"
    exit 1
  fi
  /bin/mkdir -p "$(dirname "$STATE")"
  /usr/bin/printf 'service=%s\ndevice=%s\nip=%s\n' "$SERVICE" "$DEVICE" "$IP" > "$STATE"
  /bin/chmod 600 "$STATE"
  echo "Ready: $SERVICE has $IP; lo0 and Wi-Fi default route remain intact."
  echo 'In System Settings, choose Thunderbolt Bridge as source and Wi-Fi as destination; enable sharing manually.'
else
  owned || { echo 'No matching helper state; refusing to alter the service.' >&2; exit 1; }
  manual_info_ok || { echo 'Bridge configuration changed; inspect before restoring.' >&2; exit 1; }
  if [[ "$mode" != '--apply' ]]; then
    echo "DRY RUN: restore only '$SERVICE' to DHCP after Internet Sharing is off."
    exit 0
  fi
  /usr/bin/sudo -v
  /usr/bin/sudo /usr/sbin/networksetup -setdhcp "$SERVICE"
  info="$(service_info)"
  [[ "$info" == *'DHCP Configuration'* ]] || { echo 'DHCP restoration could not be verified.' >&2; exit 1; }
  loopback_ok || { echo '127.0.0.1 is missing; inspect locally.' >&2; exit 1; }
  /bin/rm "$STATE"
  echo "$SERVICE restored to DHCP; lo0 still has 127.0.0.1."
fi
