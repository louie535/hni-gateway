"""No real radio, network, or email calls; tests use temporary data."""
import sys
import tempfile
import time
import types
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

local = types.ModuleType("config_local")
for k in ("WEATHER_API_KEY","LOCATION","EMAIL_ADDRESS","EMAIL_PASSWORD","SMTP_SERVER","SMTP_PORT","FORWARD_EMAIL_TO"):
    setattr(local,k,"test")
local.CHANNEL=1
local.CHANNEL_NAME="ExampleChannel"
local.TIMEZONE="UTC"
local.NWS_STATES=("CA",)
local.AREAS={"CAZ001":"North", "CAZ002":"South", "CAZ003":"Central"}
local.SAME_STATE_CODES={"06":"CA"}
local.NWS_USER_AGENT="test"
sys.modules["config_local"] = local
import config
import sender
try:
    import requests
except ImportError:
    requests = types.ModuleType("requests")
    requests.RequestException = type("RequestException", (Exception,), {})
    sys.modules["requests"] = requests
import weather_data
from shared_utils import atomic_json, now, packets, summary, local_areas, read_json

class TestGateway(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old = config.DATA
        config.DATA = Path(self.temp.name)
        self.a = {"id":"sample-1","status":"Actual","messageType":"Alert","response":"Monitor",
                  "event":"Wind Advisory","severity":"Moderate","description":"* WHAT...West winds 20 to 30 mph with gusts up to 50 mph expected.\n* WHERE...Several counties.",
                  "instruction":"Secure outdoor objects.","expires":(now()+timedelta(hours=3)).isoformat(),
                  "geocode":{"UGC":["CAZ001","CAZ002","CAZ003","CAZ999"]}}
        atomic_json(config.DATA/"nws_alerts.json",{"CA":{"alerts":{"sample-1":self.a}}})
        self.wx={"fetched":time.time(),"location":"Example City","current":{"condition":{"text":"Cloudy"},
            "temp_f":67.1,"feelslike_f":67.1,"humidity":78,"wind_dir":"W","wind_mph":15.7,"gust_mph":34,"vis_miles":10}}
        atomic_json(config.DATA/"weather.json",self.wx)
    def tearDown(self):
        config.DATA=self.old
        self.temp.cleanup()
    def test_packets_and_geography(self):
        self.assertEqual(local_areas(self.a),["Central","North","South"])
        out=packets(summary(self.a,local_areas(self.a)),numbered=True)
        self.assertLessEqual(len(out),2)
        self.assertTrue(all(len(p.encode())<=140 for p in out))
        self.assertTrue(out[0].startswith("[1/"))
        self.assertLessEqual(len(sender.weather_text(self.wx).encode()),140)
    def test_independent_histories_and_resume(self):
        with patch.object(sender,"radio_send",side_effect=[True,False]) as tx:
            self.assertFalse(sender.check_alerts("meshtastic"))
        with patch.object(sender,"radio_send",return_value=True) as tx:
            self.assertTrue(sender.check_alerts("meshtastic"))
            self.assertEqual(tx.call_count,1)
            self.assertTrue(sender.check_alerts("meshtastic"))
            self.assertEqual(tx.call_count,1)
            self.assertTrue(sender.check_alerts("meshcore"))
            self.assertEqual(tx.call_count,3)
        with patch.object(sender,"email_send",return_value=True) as email:
            self.assertTrue(sender.check_alerts("pushover"))
            self.assertTrue(sender.check_alerts("pushover"))
            self.assertEqual(email.call_count,1)
            self.assertIn(self.a["description"],email.call_args.args[1])
    def test_independent_weather_retry(self):
        with patch.object(sender,"deliver",return_value=False):
            sender.scheduled_weather("meshcore",force=True)
        self.assertFalse((config.DATA/"meshcore_weather_schedule.json").exists())
        with patch.object(sender,"deliver",return_value=True) as tx:
            sender.scheduled_weather("meshcore",force=True)
            self.assertEqual(tx.call_count,1)
    def test_fetch_failure_retains_previous_state(self):
        previous=read_json(config.DATA/"nws_alerts.json",{})
        with patch.object(weather_data,"fetch_state",side_effect=ValueError("test")):
            weather_data.collect_alerts()
        self.assertEqual(previous,read_json(config.DATA/"nws_alerts.json",{}))

if __name__=="__main__":
    unittest.main()
