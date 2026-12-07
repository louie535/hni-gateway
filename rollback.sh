#!/bin/bash
set -euo pipefail
[[ $EUID == 0 ]] || { echo "Run with sudo"; exit 1; }
cd /etc/hni_gateway
systemctl disable --now hni_weather.service hni_meshtastic.service hni_meshcore.service hni_pushover.service
user=$(cat service-user)
for account in root "$user"; do
  tmp=$(mktemp)
  if crontab -u "$account" -l > "$tmp" 2>/dev/null; then
    sed 's/^# HNI-V3-LEGACY: //' "$tmp" | crontab -u "$account" -
  fi
  rm -f "$tmp"
done
for unit in eas_alert.service meshcore_eas.service; do
  if [[ -f "data/${unit}.enabled" ]] && grep -qx enabled "data/${unit}.enabled"; then
    systemctl enable "$unit"
  fi
  if [[ -f "data/${unit}.active" ]] && grep -qx active "data/${unit}.active"; then
    systemctl start "$unit"
  fi
done
rm -f .cutover_done
echo "Restored original service state and cron lines; preserved v3 data."
