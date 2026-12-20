#!/bin/bash
# Experimental, local-only Internet Sharing source for this Mac.
# Creates an owned feth pair and Ethernet Bond. Does not configure lo0, Wi-Fi,
# Clash, pf, NAT, or Internet Sharing; preserves an existing default route.
set -euo pipefail

SERVICE='Translator Local Source'
AUTO_SERVICE="$SERVICE Configuration"
BOND='bond0'
MEMBER='feth80'
PEER='feth81'
IP='10.10.10.1'
MASK='255.255.255.255'
OLD_SERVICE='Translator MVP Anchor'
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STATE="$ROOT/.state/feth-bond-source.state"
NAT_PLIST='/Library/Preferences/SystemConfiguration/com.apple.nat.plist'

usage() { echo "Usage: $0 status | setup [--apply] | restore [--apply] | prune [--apply] | teardown [--apply]"; }
exists() { /sbin/ifconfig "$1" >/dev/null 2>&1; }
service_exists() {
  /usr/sbin/networksetup -listallnetworkservices | /usr/bin/awk -v wanted="$1" '
    NR > 1 {sub(/^\*/, ""); if ($0 == wanted) found=1} END {exit !found}'
}
loopback_ok() { /sbin/ifconfig lo0 | /usr/bin/awk '$1=="inet" && $2=="127.0.0.1" {ok=1} END {exit !ok}'; }
bond_has_ip() { /sbin/ifconfig "$BOND" 2>/dev/null | /usr/bin/awk -v ip="$IP" '$1=="inet" && $2==ip {ok=1} END {exit !ok}'; }
default_device() { /sbin/route -n get default 2>/dev/null | /usr/bin/awk '$1=="interface:" {print $2; exit}'; }
bond_port() {
  /usr/sbin/networksetup -listallhardwareports | /usr/bin/awk -v device="$BOND" '
    /^Hardware Port: / {name=substr($0, 16)}
    /^Device: / {if ($2 == device) {print name; exit}}'
}
sharing_off() {
  [[ -f "$NAT_PLIST" ]] || return 0
  local enabled
  enabled="$(/usr/libexec/PlistBuddy -c 'Print :NAT:Enabled' "$NAT_PLIST" 2>/dev/null)" || return 2
  [[ "$enabled" == '0' ]]
}
owned() {
  [[ -f "$STATE" ]] &&
    /usr/bin/grep -Fqx "service=$SERVICE" "$STATE" &&
    /usr/bin/grep -Fqx "bond=$BOND" "$STATE" &&
    /usr/bin/grep -Fqx "member=$MEMBER" "$STATE" &&
    /usr/bin/grep -Fqx "peer=$PEER" "$STATE"
}
report() {
  if exists "$MEMBER"; then echo "$MEMBER=present"; else echo "$MEMBER=absent"; fi
  if exists "$PEER"; then echo "$PEER=present"; else echo "$PEER=absent"; fi
  if exists "$BOND"; then echo "$BOND=present"; else echo "$BOND=absent"; fi
  if service_exists "$SERVICE"; then
    echo "service=$SERVICE"
    /usr/sbin/networksetup -getinfo "$SERVICE"
  else echo 'service=absent'; fi
  if service_exists "$AUTO_SERVICE"; then echo 'auto_dhcp_service=present'; else echo 'auto_dhcp_service=absent'; fi
  if bond_has_ip; then echo "source_ip=$IP"; else echo 'source_ip=absent'; fi
  if loopback_ok; then echo 'loopback_127=present'; else echo 'loopback_127=MISSING'; fi
  local current_default
  current_default="$(default_device)"
  echo "default_device=${current_default:-none}"
  if sharing_off; then echo 'internet_sharing=off'; else echo 'internet_sharing=on-or-unknown'; fi
  if owned; then echo 'owned_by_helper=yes'; else echo 'owned_by_helper=no'; fi
}
preflight_common() {
  [[ "$(/usr/sbin/networksetup -getnetworkserviceenabled "$OLD_SERVICE" 2>/dev/null)" == 'Disabled' ]] || {
    echo "Old lo0 Anchor must remain disabled." >&2; return 1;
  }
  loopback_ok || { echo '127.0.0.1 is missing; stop and inspect before changing networking.' >&2; return 1; }
  sharing_off || { echo 'Turn off Internet Sharing before changing the source.' >&2; return 1; }
}
preflight_setup() {
  preflight_common || return 1
  [[ ! -e "$STATE" ]] || { echo "State file already exists: $STATE" >&2; return 1; }
  for name in "$MEMBER" "$PEER" "$BOND"; do
    ! exists "$name" || { echo "$name already exists; refusing to reuse it." >&2; return 1; }
  done
  ! service_exists "$SERVICE" || { echo "$SERVICE already exists; refusing to reuse it." >&2; return 1; }
  ! service_exists "$AUTO_SERVICE" || { echo "$AUTO_SERVICE already exists; refusing to reuse it." >&2; return 1; }
}
service_on_bond() {
  /usr/sbin/networksetup -listnetworkserviceorder | /usr/bin/awk -v wanted="${1:-$SERVICE}" -v device="$BOND" '
    /^\([*0-9]+\) / {name=$0; sub(/^\([*0-9]+\) /,"",name); target=(name==wanted)}
    /^\(Hardware Port:/ {if (target && index($0,"Device: " device ")")) ok=1; target=0}
    END {exit !ok}'
}
check_ready() {
  local baseline="$1" failed=0 info current_default
  for name in "$MEMBER" "$PEER" "$BOND"; do
    exists "$name" || { echo "CHECK FAILED: $name is absent." >&2; failed=1; }
  done
  service_on_bond || { echo "CHECK FAILED: '$SERVICE' is not bound to $BOND." >&2; failed=1; }
  ! service_exists "$AUTO_SERVICE" || { echo "CHECK FAILED: extra DHCP service '$AUTO_SERVICE' remains." >&2; failed=1; }
  if service_exists "$SERVICE"; then
    [[ "$(/usr/sbin/networksetup -getnetworkserviceenabled "$SERVICE")" == 'Enabled' ]] || {
      echo "CHECK FAILED: '$SERVICE' is disabled." >&2; failed=1;
    }
    info="$(/usr/sbin/networksetup -getinfo "$SERVICE")"
    [[ "$info" == *'Manual Configuration'* && "$info" == *"IP address: $IP"* && "$info" == *"Subnet mask: $MASK"* ]] || {
      echo "CHECK FAILED: '$SERVICE' does not have $IP/$MASK." >&2; failed=1;
    }
  fi
  bond_has_ip || { echo "CHECK FAILED: $BOND has no $IP address." >&2; failed=1; }
  /sbin/ifconfig -b "$BOND" 2>/dev/null | /usr/bin/grep -Fq 'bond mode: static' || {
    echo "CHECK FAILED: $BOND is not in static mode." >&2; failed=1;
  }
  /sbin/ifconfig -b "$BOND" 2>/dev/null | /usr/bin/grep -Eq "bond interface: $MEMBER([[:space:]]|$)" || {
    echo "CHECK FAILED: $MEMBER is not a runtime member of $BOND." >&2; failed=1;
  }
  /sbin/ifconfig "$MEMBER" 2>/dev/null | /usr/bin/grep -Fq "peer: $PEER" || {
    echo "CHECK FAILED: $MEMBER is not paired with $PEER." >&2; failed=1;
  }
  loopback_ok || { echo 'CHECK FAILED: 127.0.0.1 disappeared.' >&2; failed=1; }
  current_default="$(default_device)"
  if [[ -n "$baseline" && "$current_default" != "$baseline" ]]; then
    echo "CHECK FAILED: default route changed from $baseline to ${current_default:-none}." >&2; failed=1
  elif [[ -z "$baseline" && "$current_default" == "$BOND" ]]; then
    echo "CHECK FAILED: $BOND became the default route during offline setup." >&2; failed=1
  fi
  sharing_off || { echo 'CHECK FAILED: Internet Sharing changed unexpectedly.' >&2; failed=1; }
  (( failed == 0 ))
}
cleanup_owned() {
  local failed=0
  if service_exists "$SERVICE"; then
    service_on_bond || { echo "Refusing cleanup: '$SERVICE' no longer belongs to $BOND." >&2; return 1; }
    /usr/bin/sudo /usr/sbin/networksetup -setnetworkserviceenabled "$SERVICE" off || failed=1
  fi
  if exists "$BOND" && exists "$MEMBER"; then
    /usr/bin/sudo /sbin/ifconfig "$BOND" -bonddev "$MEMBER" || failed=1
  fi
  if service_exists "$SERVICE"; then
    /usr/bin/sudo /usr/sbin/networksetup -removenetworkservice "$SERVICE" || failed=1
  fi
  if service_exists "$AUTO_SERVICE"; then
    service_on_bond "$AUTO_SERVICE" || { echo "Refusing cleanup: '$AUTO_SERVICE' is not on $BOND." >&2; return 1; }
    /usr/bin/sudo /usr/sbin/networksetup -setnetworkserviceenabled "$AUTO_SERVICE" off || failed=1
    /usr/bin/sudo /usr/sbin/networksetup -removenetworkservice "$AUTO_SERVICE" || failed=1
  fi
  if exists "$BOND"; then
    /usr/bin/sudo /usr/sbin/networksetup -deleteBond "$BOND" || failed=1
  fi
  if exists "$MEMBER"; then /usr/bin/sudo /sbin/ifconfig "$MEMBER" -peer || failed=1; fi
  for name in "$PEER" "$MEMBER"; do
    if exists "$name"; then
      /usr/bin/sudo /sbin/ifconfig "$name" down || failed=1
      /usr/bin/sudo /sbin/ifconfig "$name" destroy || failed=1
    fi
  done
  for name in "$MEMBER" "$PEER" "$BOND"; do
    ! exists "$name" || { echo "Cleanup incomplete: $name remains." >&2; failed=1; }
  done
  ! service_exists "$SERVICE" || { echo "Cleanup incomplete: $SERVICE remains." >&2; failed=1; }
  ! service_exists "$AUTO_SERVICE" || { echo "Cleanup incomplete: $AUTO_SERVICE remains." >&2; failed=1; }
  (( failed == 0 ))
}

cmd="${1:-}"; mode="${2:-}"
[[ "$cmd" == status || "$cmd" == setup || "$cmd" == restore || "$cmd" == prune || "$cmd" == teardown ]] || { usage >&2; exit 2; }
[[ -z "$mode" || "$mode" == '--apply' ]] || { usage >&2; exit 2; }
if [[ "$cmd" == status ]]; then report; exit 0; fi

if [[ "$cmd" == setup ]]; then
  preflight_setup
  baseline="$(default_device)"
  if [[ "$mode" != '--apply' ]]; then
    echo "DRY RUN: create $MEMBER <-> $PEER, $BOND, then a separate '$SERVICE' network service at $IP/$MASK."
    echo "Current default route: ${baseline:-none (offline)}. Internet Sharing stays off."
    exit 0
  fi
  /usr/bin/sudo -v
  /bin/mkdir -p "$(dirname "$STATE")"
  /usr/bin/printf 'service=%s\nbond=%s\nmember=%s\npeer=%s\n' "$SERVICE" "$BOND" "$MEMBER" "$PEER" > "$STATE"
  /bin/chmod 600 "$STATE"
  success=0
  rollback() {
    if (( success == 0 )); then
      echo 'Setup did not validate; removing owned source.' >&2
      if cleanup_owned; then /bin/rm -f "$STATE"; else echo "Cleanup incomplete; keep $STATE and run teardown --apply locally." >&2; fi
    fi
  }
  trap rollback EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  /usr/bin/sudo /sbin/ifconfig "$MEMBER" create
  /usr/bin/sudo /sbin/ifconfig "$PEER" create
  /usr/bin/sudo /sbin/ifconfig "$MEMBER" peer "$PEER"
  /usr/bin/sudo /sbin/ifconfig "$MEMBER" up
  /usr/bin/sudo /sbin/ifconfig "$PEER" up
  /usr/bin/sudo /usr/sbin/networksetup -createBond "$SERVICE"
  exists "$BOND" || { echo "Expected $BOND was not created." >&2; exit 1; }
  port="$(bond_port)"
  [[ -n "$port" ]] || { echo "The new $BOND did not appear as a network hardware port." >&2; exit 1; }
  /usr/bin/sudo /sbin/ifconfig "$BOND" bondmode static
  /usr/bin/sudo /sbin/ifconfig "$BOND" bonddev "$MEMBER"
  /usr/bin/sudo /usr/sbin/networksetup -createnetworkservice "$SERVICE" "$port"
  service_on_bond || { echo "The new service is not attached to $BOND." >&2; exit 1; }
  if service_exists "$AUTO_SERVICE"; then
    service_on_bond "$AUTO_SERVICE" || { echo "The automatic service is not attached to $BOND." >&2; exit 1; }
    /usr/bin/sudo /usr/sbin/networksetup -removenetworkservice "$AUTO_SERVICE"
  fi
  /usr/bin/sudo /usr/sbin/networksetup -setmanual "$SERVICE" "$IP" "$MASK"
  # configd may apply a new service asynchronously. An explicit runtime address
  # is confined to this owned bond and disappears when the bond is removed.
  for attempt in 1 2 3 4 5; do
    bond_has_ip && break
    /bin/sleep 1
  done
  if ! bond_has_ip; then
    echo "Service IPv4 is configured but $BOND has no address; applying its runtime address."
    /usr/bin/sudo /sbin/ifconfig "$BOND" inet "$IP" netmask "$MASK" up
    /bin/sleep 1
  fi
  if ! bond_has_ip; then
    echo "Diagnostic: runtime state of $BOND:" >&2
    /sbin/ifconfig "$BOND" >&2 || true
    /sbin/ifconfig -b "$BOND" >&2 || true
  fi
  /bin/sleep 2
  check_ready "$baseline" || exit 1
  success=1
  trap - EXIT
  echo "Source ready: $SERVICE ($BOND) at $IP. Internet Sharing is still off."
  echo 'No internet connection is required. Check local services before enabling Internet Sharing.'
elif [[ "$cmd" == restore ]]; then
  preflight_common
  owned || { echo 'No matching ownership record; refusing to restore network objects.' >&2; exit 1; }
  exists "$BOND" && service_on_bond || { echo "Expected '$SERVICE' on $BOND." >&2; exit 1; }
  if exists "$MEMBER" || exists "$PEER"; then
    if check_ready "$(default_device)"; then
      echo "Source already ready: $SERVICE ($BOND) at $IP."
      exit 0
    fi
    echo 'Virtual interfaces are only partially restored; refusing to replace them.' >&2
    exit 1
  fi
  baseline="$(default_device)"
  if [[ "$mode" != '--apply' ]]; then
    echo "DRY RUN: restore $MEMBER <-> $PEER and $BOND at $IP; default route: ${baseline:-none (offline)}."
    exit 0
  fi
  /usr/bin/sudo -v
  success=0
  rollback_restore() {
    if (( success == 0 )); then
      echo 'Restore did not validate; removing only the newly created virtual interfaces.' >&2
      /usr/bin/sudo /sbin/ifconfig "$BOND" -bonddev "$MEMBER" 2>/dev/null || true
      if exists "$MEMBER"; then /usr/bin/sudo /sbin/ifconfig "$MEMBER" -peer 2>/dev/null || true; fi
      for name in "$PEER" "$MEMBER"; do
        if exists "$name"; then
          /usr/bin/sudo /sbin/ifconfig "$name" down 2>/dev/null || true
          /usr/bin/sudo /sbin/ifconfig "$name" destroy 2>/dev/null || true
        fi
      done
    fi
  }
  trap rollback_restore EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  /usr/bin/sudo /sbin/ifconfig "$MEMBER" create
  /usr/bin/sudo /sbin/ifconfig "$PEER" create
  /usr/bin/sudo /sbin/ifconfig "$MEMBER" peer "$PEER"
  /usr/bin/sudo /sbin/ifconfig "$MEMBER" up
  /usr/bin/sudo /sbin/ifconfig "$PEER" up
  /usr/bin/sudo /sbin/ifconfig "$BOND" bondmode static
  /usr/bin/sudo /sbin/ifconfig "$BOND" bonddev "$MEMBER"
  if ! bond_has_ip; then /usr/bin/sudo /sbin/ifconfig "$BOND" inet "$IP" netmask "$MASK" up; fi
  /bin/sleep 2
  check_ready "$baseline" || exit 1
  success=1
  trap - EXIT
  echo "Source restored: $SERVICE ($BOND) at $IP. No internet connection is required."
elif [[ "$cmd" == prune ]]; then
  owned || { echo 'No matching ownership record; refusing to remove a service.' >&2; exit 1; }
  sharing_off || { echo 'Turn off Internet Sharing before pruning the extra service.' >&2; exit 1; }
  service_on_bond || { echo "Expected '$SERVICE' on $BOND." >&2; exit 1; }
  if [[ "$mode" != '--apply' ]]; then
    echo "DRY RUN: remove only the extra DHCP service '$AUTO_SERVICE' from $BOND."
    exit 0
  fi
  baseline="$(default_device)"
  /usr/bin/sudo -v
  if service_exists "$AUTO_SERVICE"; then
    service_on_bond "$AUTO_SERVICE" || { echo "Extra service is not on $BOND; refusing removal." >&2; exit 1; }
    /usr/bin/sudo /usr/sbin/networksetup -removenetworkservice "$AUTO_SERVICE"
  fi
  if ! bond_has_ip; then /usr/bin/sudo /sbin/ifconfig "$BOND" inet "$IP" netmask "$MASK" up; fi
  /bin/sleep 2
  check_ready "$baseline"
  echo "Only '$SERVICE' remains on $BOND; loopback and any existing default route are intact."
else
  owned || { echo 'No matching ownership record; refusing to remove network objects.' >&2; exit 1; }
  sharing_off || { echo 'Turn off Internet Sharing before removing the source.' >&2; exit 1; }
  if [[ "$mode" != '--apply' ]]; then
    echo "DRY RUN: remove only '$SERVICE', $BOND, $MEMBER and $PEER."
    exit 0
  fi
  /usr/bin/sudo -v
  cleanup_owned || { echo "Partial cleanup; keep $STATE for another teardown attempt." >&2; exit 1; }
  /bin/rm "$STATE"
  loopback_ok || { echo 'Cleanup finished, but 127.0.0.1 is missing; inspect locally.' >&2; exit 1; }
  echo 'Owned virtual source removed; 127.0.0.1 remains present.'
fi
