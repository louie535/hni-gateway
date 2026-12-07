#!/bin/bash
set -euo pipefail
[[ $EUID == 0 ]] || { echo "Run with sudo"; exit 1; }
cd /etc/hni_gateway
[[ -f config_local.py ]] || exit 1
# Mark original cron lines rather than deleting or touching unrelated jobs.
if [[ -e .cutover_done ]]; then
  echo "Cutover already done; use rollback.sh before running again."
  exit 1
fi
for unit in eas_alert.service meshcore_eas.service; do
  systemctl is-enabled "$unit" > "data/${unit}.enabled" 2>/dev/null || true
  systemctl is-active "$unit" > "data/${unit}.active" 2>/dev/null || true
done
trap 'echo "Cutover failed; attempting rollback"; /etc/hni_gateway/rollback.sh' ERR
systemctl stop eas_alert.service meshcore_eas.service
systemctl disable eas_alert.service meshcore_eas.service
user=$(cat service-user)
for account in root "$user"; do
  tmp=$(mktemp)
  if crontab -u "$account" -l > "$tmp" 2>/dev/null; then
    cp "$tmp" "data/legacy_crontab_${account}.bak"
    chmod 600 "data/legacy_crontab_${account}.bak"
    sed -E '/^[[:space:]]*#/! { /systemctl[[:space:]]+restart[[:space:]]+eas_alert\.service|rm[[:space:]]+-f[[:space:]]+\/etc\/eas_alert\/last_eas_id\.txt/ s/^/# HNI-V3-LEGACY: /; }' "$tmp" | crontab -u "$account" -
  fi
  rm -f "$tmp"
done
# Retain completed legacy alerts to prevent a repeat flood on cutover.
# A partial legacy alert is not marked complete.
sudo -u "$user" /usr/bin/python3 - <<'PY'
import json, time
from pathlib import Path
from shared_utils import atomic_json, read_json
import config
now = time.time()
def merge(kind, records):
    path=config.DATA/f"{kind}_history.json"
    current=read_json(path,{})
    for key, value in records.items():
        current.setdefault(key,value)
    atomic_json(path,current)
old=Path("/etc/eas_alert/last_eas_id.txt")
records={}
if old.exists():
    records={i.strip():{"updated":now,"completed":True} for i in old.read_text().splitlines() if i.strip()}
merge("meshtastic",records)
# Legacy email was coupled to Meshtastic alert processing.
merge("pushover",records)
old=Path("/etc/meshcore_eas/alert_history.json")
records={}
if old.exists():
    for k,v in json.loads(old.read_text()).items():
        if isinstance(v,(float,int)):
            records[k]={"updated":v,"completed":True}
        elif v.get("completed"):
            records[k]={"updated":v["updated"],"completed":True}
merge("meshcore",records)
# Preserve known MeshCore weather slot, and existing monthly dates when available.
old=Path("/etc/meshcore_eas/weather_schedule.json")
if old.exists() and not (config.DATA/"meshcore_weather_schedule.json").exists():
    atomic_json(config.DATA/"meshcore_weather_schedule.json",json.loads(old.read_text()))
for kind, file in (("meshtastic","/etc/eas_alert/last_eas_test.txt"),
                   ("pushover","/etc/eas_alert/last_eas_test.txt"),
                   ("meshcore","/etc/meshcore_eas/last_monthly_test.txt")):
    p=Path(file)
    dest=config.DATA/f"{kind}_monthly.json"
    if p.exists() and not dest.exists():
        month=p.read_text().strip()[:7]
        if len(month)==7 and month[4]=="-":
            atomic_json(dest,{"month":month,"sent":list(config.MESHTASTIC_TEST_CHANNELS) if kind=="meshtastic" else [config.CHANNEL]})
print("Legacy completed alert histories imported")
PY
touch .cutover_done
systemctl enable --now hni_weather.service hni_meshtastic.service hni_meshcore.service hni_pushover.service
for unit in hni_weather hni_meshtastic hni_meshcore hni_pushover; do
  systemctl is-active "$unit.service"
done
trap - ERR
