"""Site configuration is stored locally; see config_local.example.py."""
from pathlib import Path
from config_local import *
BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
NWS_INTERVAL = 120
WEATHER_INTERVAL = 600
WEATHER_MAX_AGE = 1200
SENDER_INTERVAL = 15
RF_DELAY = 10
