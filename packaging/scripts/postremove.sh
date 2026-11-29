#!/bin/sh
# Unload the msol-edge AppArmor profile when the package is removed or purged.
set -e
case "$1" in
  remove|purge)
    if command -v apparmor_parser >/dev/null 2>&1 && [ -d /sys/kernel/security/apparmor ]; then
      apparmor_parser -R /etc/apparmor.d/msol-edge 2>/dev/null || true
    fi ;;
  *) ;;   # upgrade, failed-upgrade and the rest: nothing to do
esac
exit 0
