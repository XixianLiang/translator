#!/bin/bash
# Recovery helper for the retired loopback network service. Never create it again:
# macOS reapplies its manual IPv4 setting at boot and can remove 127.0.0.1.
set -euo pipefail

SERVICE="Translator MVP Anchor"
IP="10.10.10.1"
MASK="255.255.255.255"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
STATE_DIR="${STAGE_STATE_DIR:-${SCRIPT_DIR}/../.state}"
STATE_FILE="${STATE_DIR}/ap-anchor.state"
NETWORKSETUP="/usr/sbin/networksetup"
NAT_PLIST="/Library/Preferences/SystemConfiguration/com.apple.nat.plist"

usage() {
  echo "Usage: $0 status | teardown [--apply] | restore-localhost [--apply]"
}

service_exists() {
  local listing
  listing="$("$NETWORKSETUP" -listallnetworkservices 2>&1)" || return 2
  [[ "$listing" != *"AuthorizationCreate() failed"* ]] || return 2
  /usr/bin/printf '%s\n' "$listing" | /usr/bin/awk -v wanted="$SERVICE" '
    /^\*/ { sub(/^\*/, "") }
    $0 == wanted { found=1 }
    END { exit !found }
  '
}

service_on_lo0() {
  local listing
  listing="$("$NETWORKSETUP" -listnetworkserviceorder 2>&1)" || return 2
  [[ "$listing" != *"AuthorizationCreate() failed"* ]] || return 2
  /usr/bin/printf '%s\n' "$listing" | /usr/bin/awk -v wanted="$SERVICE" '
    /^\(\*?[0-9]+\) / {
      name=$0; sub(/^\(\*?[0-9]+\) /, "", name); target=(name == wanted)
    }
    /^\(Hardware Port:/ {
      if (target && /Device: lo0\)/) found=1
      target=0
    }
    END { exit !found }
  '
}

loopback_ipv4_present() {
  /sbin/ifconfig lo0 2>/dev/null | /usr/bin/awk '
    /^[[:space:]]*inet / && $2 == "127.0.0.1" { found=1 }
    END { exit !found }
  '
}

anchor_ipv4_present() {
  /sbin/ifconfig lo0 2>/dev/null | /usr/bin/awk -v wanted="$IP" '
    /^[[:space:]]*inet / && $2 == wanted { found=1 }
    END { exit !found }
  '
}

current_ip() {
  local info
  info="$("$NETWORKSETUP" -getinfo "$SERVICE" 2>&1)" || return 2
  [[ "$info" != *"AuthorizationCreate() failed"* ]] || return 2
  /usr/bin/printf '%s\n' "$info" | /usr/bin/awk -F': ' '/^IP address:/ {print $2; exit}'
}

service_enabled() {
  local value
  value="$("$NETWORKSETUP" -getnetworkserviceenabled "$SERVICE" 2>&1)" || return 2
  [[ "$value" != *"AuthorizationCreate() failed"* ]] || return 2
  case "$value" in
    Enabled) return 0 ;;
    Disabled) return 1 ;;
    *) return 2 ;;
  esac
}

read_owned_marker() {
  [[ -f "$STATE_FILE" ]] || return 1
  /usr/bin/grep -Fqx "service=$SERVICE" "$STATE_FILE" && /usr/bin/grep -Fqx "created=1" "$STATE_FILE"
}

sharing_enabled() {
  local value
  [[ -e "$NAT_PLIST" ]] || return 1
  value="$(/usr/libexec/PlistBuddy -c 'Print :NAT:Enabled' "$NAT_PLIST" 2>/dev/null)" || return 2
  [[ "$value" == "1" ]]
}

cmd="${1:-}"
mode="${2:-}"
if [[ "$cmd" != "status" && "$cmd" != "preflight" && "$cmd" != "setup" && "$cmd" != "teardown" && "$cmd" != "restore-localhost" ]]; then
  usage >&2
  exit 2
fi
if [[ "$mode" != "" && "$mode" != "--apply" ]]; then
  usage >&2
  exit 2
fi

case "$cmd" in
  status)
    echo "service=$SERVICE"
    if service_exists; then
      echo "present=yes"
      if service_enabled; then
        echo "enabled=yes"
        if service_on_lo0; then echo "device=lo0"; else echo "device=not-lo0-or-unverified"; fi
      else
        service_status=$?
        if [[ $service_status -eq 1 ]]; then
          echo "enabled=no"
          echo "device=inactive"
        else
          echo "enabled=unknown"
          echo "device=unverified"
        fi
      fi
      echo "ip=$(current_ip || echo unverified)"
      if read_owned_marker; then echo "owned_by_helper=yes"; else echo "owned_by_helper=no"; fi
    else
      service_status=$?
      if [[ $service_status -eq 1 ]]; then echo "present=no"; else echo "present=unknown (networksetup unavailable)"; fi
      if [[ -f "$STATE_FILE" ]]; then echo "state_marker=present; inspect before proceeding"; else echo "state_marker=absent"; fi
    fi
    if loopback_ipv4_present; then echo "loopback_127=present"; else echo "loopback_127=missing"; fi
    if anchor_ipv4_present; then echo "anchor_10_10_10_1=present"; else echo "anchor_10_10_10_1=missing"; fi
    if sharing_enabled; then
      echo "internet_sharing=enabled"
    else
      sharing_status=$?
      if [[ $sharing_status -eq 1 ]]; then echo "internet_sharing=disabled"; else echo "internet_sharing=unknown"; fi
    fi
    ;;
  preflight)
    echo "Refusing: the persistent lo0 anchor design has been retired because it can remove 127.0.0.1 after reboot." >&2
    exit 1
    ;;
  setup)
    echo "Refusing: setup is disabled. A manual IPv4 service on lo0 can remove 127.0.0.1 after reboot." >&2
    exit 1
    ;;
  teardown)
    if ! read_owned_marker; then
      echo "Refusing: no valid helper ownership marker; nothing will be deleted." >&2
      exit 1
    fi
    if service_exists; then
      :
    else
      service_status=$?
      if [[ $service_status -eq 1 ]]; then
        echo "Owned service is already absent; removing stale helper marker only."
        /bin/rm -f "$STATE_FILE"
        exit 0
      fi
      echo "Refusing: unable to verify whether the owned service exists." >&2
      exit 1
    fi
    if sharing_enabled; then
      echo "Refusing: Internet Sharing is active; turn it off in System Settings before teardown." >&2
      exit 1
    else
      sharing_status=$?
      if [[ $sharing_status -eq 2 ]]; then
        echo "Refusing: unable to confirm Internet Sharing is off." >&2
        exit 1
      fi
    fi
    if service_enabled; then
      :
    else
      service_status=$?
      if [[ $service_status -eq 1 ]]; then
        if loopback_ipv4_present; then
          echo "'$SERVICE' is already disabled; 127.0.0.1/8 is present."
          exit 0
        fi
        echo "ERROR: service is disabled but 127.0.0.1/8 is absent; restore localhost locally." >&2
        exit 1
      fi
      echo "Refusing: unable to verify whether '$SERVICE' is enabled." >&2
      exit 1
    fi
    if service_on_lo0; then :; else
      device_status=$?
      if [[ $device_status -eq 2 ]]; then echo "Refusing: unable to verify the service device." >&2; exit 1; fi
      echo "Refusing: service device or address changed; inspect and restore manually." >&2
      exit 1
    fi
    current="$(current_ip)" || { echo "Refusing: unable to read the service address." >&2; exit 1; }
    phase="$(/usr/bin/awk -F= '$1 == "phase" {print $2; exit}' "$STATE_FILE")"
    if [[ "$current" != "$IP" && ! ( "$phase" == "creating" && ( -z "$current" || "$current" == "0.0.0.0" ) ) ]]; then
      echo "Refusing: service address changed to '$current'; inspect and restore manually." >&2
      exit 1
    fi
    if [[ "$mode" != "--apply" ]]; then
      echo "DRY RUN PASSED: owned '$SERVICE' on lo0 at $current; Internet Sharing is off. Ready to disable only this service."
      exit 0
    fi
    /usr/bin/sudo -v
    /usr/bin/sudo "$NETWORKSETUP" -setnetworkserviceenabled "$SERVICE" off
    if service_enabled; then
      echo "ERROR: '$SERVICE' remains enabled; inspect locally." >&2
      exit 1
    else
      service_status=$?
      if [[ $service_status -ne 1 ]]; then
        echo "ERROR: unable to verify service disablement; inspect locally." >&2
        exit 1
      fi
    fi
    if ! loopback_ipv4_present; then
      echo "Restoring standard 127.0.0.1/8 after disabling the persistent service."
      /usr/bin/sudo /sbin/ifconfig lo0 inet 127.0.0.1 netmask 255.0.0.0 alias
    fi
    if ! loopback_ipv4_present; then
      echo "ERROR: 127.0.0.1/8 is still absent; inspect lo0 locally." >&2
      exit 1
    fi
    /usr/bin/printf 'service=%s\ncreated=1\nphase=disabled\nip=%s\nmask=%s\n' "$SERVICE" "$IP" "$MASK" > "$STATE_FILE"
    /bin/chmod 600 "$STATE_FILE"
    echo "Disabled the helper-owned '$SERVICE' network service; 127.0.0.1/8 is present."
    ;;
  restore-localhost)
    if ! /sbin/ifconfig lo0 >/dev/null 2>&1; then
      echo "Refusing: ifconfig cannot inspect lo0 on this Mac." >&2
      exit 1
    fi
    if ! anchor_ipv4_present; then
      echo "Refusing: lo0 must still have the $IP anchor address; no address changed." >&2
      exit 1
    fi
    if sharing_enabled; then
      echo "Refusing: Internet Sharing is active; turn it off locally before restoring loopback." >&2
      exit 1
    else
      sharing_status=$?
      if [[ $sharing_status -eq 2 ]]; then
        echo "Refusing: unable to confirm Internet Sharing is off." >&2
        exit 1
      fi
    fi
    if loopback_ipv4_present; then
      echo "127.0.0.1/8 is already present on lo0; the $IP anchor remains present. No changes made."
      exit 0
    fi
    if [[ "$mode" != "--apply" ]]; then
      echo "DRY RUN: add only 127.0.0.1/8 to lo0; retain $IP and leave all network services unchanged."
      echo "Plan: sudo /sbin/ifconfig lo0 inet 127.0.0.1 netmask 255.0.0.0 alias"
      exit 0
    fi
    /usr/bin/sudo -v
    /usr/bin/sudo /sbin/ifconfig lo0 inet 127.0.0.1 netmask 255.0.0.0 alias
    if ! loopback_ipv4_present || ! anchor_ipv4_present; then
      echo "ERROR: loopback verification failed; inspect lo0 locally." >&2
      exit 1
    fi
    echo "Restored 127.0.0.1/8 on lo0; verified $IP remains present."
    ;;
esac
