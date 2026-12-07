# HNI Gateway v3.0 — Linux / Raspberry Pi

## Fresh installation (Debian/Raspberry Pi OS with systemd)

Run the following as the non-root service account. Install the radio clients in
that account's pipx environments:

```bash
sudo apt update
sudo apt install python3 python3-requests pipx
pipx install meshtastic
pipx install meshcore-cli
sudo usermod -aG dialout "$USER"
ls -l /dev/serial/by-id/
```

Log out and back in after changing groups. Confirm the CLI executable names
(meshcli and meshtastic) and serial paths. Both radios need a matching configured
channel at the chosen index. Configure radio encryption on the devices, never in Git.

```bash
cp config_local.example.py config_local.py
chmod 600 config_local.py
nano config_local.py
sudo bash install.sh "$USER"
```

Set WeatherAPI location/key, NWS states, UGC zone/county mapping, SAME state
mapping, timezone, NWS User-Agent, channel name/index, radio paths and optional
SMTP credentials. Use your real zone codes from weather.gov. The installer
creates /etc/hni_gateway and four services without starting them. Do not run on
an existing installation without backing up code, configuration and state.

Preview (read-only with respect to the radios; retrieves actual data)
  cd /etc/hni_gateway
  sudo -u "$USER" python3 weather_data.py --once
  sudo -u "$USER" python3 meshtastic_sender.py --preview
  sudo -u "$USER" python3 meshcore_sender.py --preview
  sudo -u "$USER" python3 pushover_sender.py --preview

## Start a fresh installation
```bash
sudo systemctl enable --now hni_weather
sudo systemctl enable --now hni_meshtastic hni_meshcore
# Optional: only if SMTP/email-to-Pushover is configured
sudo systemctl enable --now hni_pushover
```

## Legacy cutover (only for the original eas_alert and meshcore_eas installations)
  sudo /etc/hni_gateway/cutover.sh
The cutover records old service state, disables the legacy services,
comments only the legacy restart and history-clearing cron jobs for root and the configured service account,
imports completed alert histories (including the old Meshtastic IDs into Pushover),
and starts the four new services. It retains the original code and config.
Any uncompleted legacy alert might be delivered again in compact format.

Check
  systemctl status hni_weather hni_meshtastic hni_meshcore hni_pushover
  sudo journalctl -u hni_weather -u hni_meshtastic -u hni_meshcore -u hni_pushover -f

Rollback
  sudo /etc/hni_gateway/rollback.sh
Restores prior legacy service enabled/active states and uncommented legacy cron
entries, and stops/disables v3. It does not delete v3 or legacy histories.
Alerts sent only through v3 may be resent by the legacy services after rollback.

Manual sender preview can be run while the service is running. To send manual
weather, stop the corresponding sender service, use --weather, start it again.
The collector and other sender services can remain active.

Data:
  data/nws_alerts.json: individual state snapshots, retained on failed requests
  data/weather.json: newest observation, fresh within 20 minutes
  data/<sender>_history.json: per-sender alert ID / content / packet progress
  data/<sender>_weather_schedule.json: latest successful weather slot
  data/<sender>_monthly.json: monthly test status
Pushover is the pre-existing email-to-Pushover route, not a new native API token.
Pushover email includes the full source text; the downstream service may truncate it.
140 UTF-8 bytes per RF packet; target 1–2 advisory packets, 1–3 warning packets.
A very long area/event header can exceed the target. Weather targets one packet.
Weather and alert jobs are serial per sender, but failed alert jobs do not
discard due weather. Cross-radio lock reduces local overlapping transmissions;
radio command acceptance is not confirmation of over-the-air delivery.
This is a supplementary notification service, not an official EAS receiver.
