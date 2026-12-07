#!/usr/bin/env python3
"""Only this process retrieves NWS and WeatherAPI data."""
import argparse
import time
import requests
import config
from shared_utils import atomic_json, read_json, eligible, log

def fetch_state(state):
    url = "https://api.weather.gov/alerts/active"
    params = {"area": state}
    result = {}
    seen = set()
    while url:
        if url in seen or not url.startswith("https://api.weather.gov/"):
            raise ValueError("invalid NWS pagination")
        seen.add(url)
        r = requests.get(url, params=params, headers={
            "User-Agent": config.NWS_USER_AGENT,
            "Accept": "application/geo+json"}, timeout=20)
        r.raise_for_status()
        body = r.json()
        for feature in body["features"]:
            a = feature.get("properties") or {}
            ident = a.get("id") or feature.get("id")
            if ident and eligible(a):
                result[ident] = a
        url = (body.get("pagination") or {}).get("next")
        params = None
    return result

def collect_alerts():
    path = config.DATA / "nws_alerts.json"
    data = read_json(path, {})
    for state in config.NWS_STATES:
        try:
            data[state] = {"fetched": time.time(), "alerts": fetch_state(state)}
            atomic_json(path, data)
            log(f"NWS {state}: {len(data[state]['alerts'])} qualifying alerts")
        except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
            # Retain the last successful state snapshot when a request fails.
            log(f"NWS {state} failed ({type(exc).__name__}); retaining cache")

def collect_weather():
    try:
        r = requests.get("https://api.weatherapi.com/v1/current.json",
                         params={"key": config.WEATHER_API_KEY, "q": config.LOCATION}, timeout=15)
        r.raise_for_status()
        c = r.json()["current"]
        for field in ("condition", "temp_f", "feelslike_f", "humidity", "wind_dir", "wind_mph"):
            if field not in c:
                raise ValueError("missing weather field")
        atomic_json(config.DATA / "weather.json", {"fetched": time.time(), "location": config.LOCATION, "current": c})
        log("Weather observation updated")
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        log(f"Weather request/data failed ({type(exc).__name__}); retaining cache")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--once", action="store_true")
    args = p.parse_args()
    config.DATA.mkdir(exist_ok=True)
    next_nws = next_wx = 0
    while True:
        t = time.monotonic()
        if t >= next_nws:
            collect_alerts()
            next_nws = time.monotonic() + config.NWS_INTERVAL
        if t >= next_wx:
            collect_weather()
            next_wx = time.monotonic() + config.WEATHER_INTERVAL
        if args.once:
            return
        time.sleep(1)

if __name__ == "__main__":
    main()
