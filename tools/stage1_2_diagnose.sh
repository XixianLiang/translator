#!/bin/bash
# Read-only inventory for Stage 1/2. This script does not change network or power settings.
set -euo pipefail

echo "== Host =="
sw_vers
printf 'model: '
sysctl -n hw.model 2>/dev/null || echo unavailable
printf 'arch: '
uname -m

echo "== Hardware ports =="
(/usr/sbin/networksetup -listallhardwareports) || true

echo "== IPv4 addresses (lo0, en0, bridge interfaces) =="
/sbin/ifconfig | awk '
  /^[a-zA-Z0-9]+:/ { iface=$1; sub(/:$/, "", iface) }
  /inet / && (iface == "lo0" || iface == "en0" || iface ~ /^bridge[0-9]+$/) {
    print iface, $2
  }
'

echo "== Default route =="
(/sbin/route -n get default 2>&1 | /usr/bin/awk '/gateway:|interface:/') || true

echo "== Internet Sharing state (read only) =="
/usr/bin/defaults read /Library/Preferences/SystemConfiguration/com.apple.nat NAT 2>&1 \
  | awk '/Enabled|PrimaryInterface|Device|AirPort/' || true

echo "== Power source and sleep status =="
/usr/bin/pmset -g batt || true
(/usr/bin/pmset -g 2>&1 | /usr/bin/awk '/SleepDisabled|sleep |displaysleep|standby|hibernatemode/') || true
echo "== Active power assertions =="
(/usr/bin/pmset -g assertions 2>&1 | /usr/bin/awk '/PreventUserIdle|PreventSystemSleep|Listed by owning process/') || true
echo "== Thermal summary =="
/usr/bin/pmset -g therm 2>&1 || true

echo "== Reminder =="
echo "This is inventory only. It does not prove Android reachability or closed-lid availability."
