"""Copy to config_local.py and edit locally. Never commit the populated file."""
from pathlib import Path
WEATHER_API_KEY = ""
LOCATION = ""
EMAIL_ADDRESS = ""
EMAIL_PASSWORD = ""
SMTP_SERVER = ""
SMTP_PORT = 587
FORWARD_EMAIL_TO = ""
MESHTASTIC_CLI = Path.home() / ".local/bin/meshtastic"
MESHCORE_CLI = Path.home() / ".local/bin/meshcli"
MESHTASTIC_PORT = ""
MESHCORE_PORT = ""
CHANNEL = 1
CHANNEL_NAME = ""  # exact name configured on both radios
MESHTASTIC_TEST_CHANNELS = (1,)  # add 0 only if intentionally broadcasting there
NWS_STATES = ()  # e.g. ("CA",)
AREAS = {}  # map NWS UGC county/zone codes to readable labels
SAME_STATE_CODES = {}  # map two-digit FIPS state codes to postal abbreviations
TIMEZONE = "UTC"
NWS_USER_AGENT = ""  # identify your application and contact
BLOCK_NAMES = ()  # gateway radio short/long display names to exclude from chat
