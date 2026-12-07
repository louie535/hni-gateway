#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID == 0 ]] || { echo "Run with sudo"; exit 1; }
target=/etc/hni_gateway
user=${1:-${SUDO_USER:-}}
[[ -n "$user" && "$user" != root ]] || { echo "Supply a non-root service account"; exit 1; }
group=$(id -gn "$user")
id "$user" >/dev/null
[[ -f config_local.py ]] || { echo "Copy config_local.example.py to config_local.py and edit it first."; exit 1; }
/usr/bin/python3 -c 'import requests'
# Refuse to overwrite installed gateway code or change an existing account.
[[ ! -e "$target/config.py" ]] || { echo "Gateway already installed; back up and migrate manually."; exit 1; }
install -d -o root -g "$group" -m 750 "$target"
install -d -o "$user" -g "$group" -m 750 "$target/data"
for f in config.py shared_utils.py weather_data.py sender.py meshtastic_sender.py meshcore_sender.py pushover_sender.py; do
  install -o root -g "$group" -m 640 "$f" "$target/$f"
done
for f in cutover.sh rollback.sh; do
  install -o root -g "$group" -m 750 "$f" "$target/$f"
done
# Never overwrite a deployed configuration.
if [[ ! -e "$target/config_local.py" ]]; then
  install -o root -g "$group" -m 640 config_local.py "$target/config_local.py"
fi
printf '%s\n' "$user" > "$target/service-user"
chmod 644 "$target/service-user"
for name in weather meshtastic meshcore pushover; do
  module="${name}_sender.py"
  [[ $name != weather ]] || module=weather_data.py
  cat > "/etc/systemd/system/hni_${name}.service" <<EOF
[Unit]
Description=HNI Gateway v3.0 - $name
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
User=$user
Group=$group
WorkingDirectory=$target
ExecStart=/usr/bin/python3 -u $target/$module
Environment=PYTHONUNBUFFERED=1
Environment=PYTHONDONTWRITEBYTECODE=1
UMask=0027
Restart=always
RestartSec=15

[Install]
WantedBy=multi-user.target
EOF
done
/usr/bin/python3 -m compileall -q "$target"
systemctl daemon-reload
echo "Installed v3.0 without starting or modifying legacy services."
echo "Preview: sudo -u $user /usr/bin/python3 $target/weather_data.py --once"
echo "For a fresh install, enable desired units after verifying previews. Legacy migration: see README."
