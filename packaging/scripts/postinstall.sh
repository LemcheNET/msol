#!/bin/sh
# Load the AppArmor profile that lets msol's private Edge create its sandbox.
# Harmless where AppArmor (or its userns support) is absent.
set -e
if [ -f /etc/apparmor.d/msol-edge ] && command -v apparmor_parser >/dev/null 2>&1 \
   && [ -d /sys/kernel/security/apparmor ]; then
  apparmor_parser -r /etc/apparmor.d/msol-edge || true
fi
exit 0
