"""Independent delivery workers; reads snapshots, does not fetch external weather."""
import argparse
import fcntl
import sys
import subprocess
import time
from datetime import datetime
import config
from shared_utils import (atomic_json, read_json, eligible, local_areas, fingerprint,
                          summary, packets, priority, now, log, RETENTION, WEATHER_TIMES, MAX_BYTES, TZ)

def load_alerts():
    found = {}
    for state in read_json(config.DATA / "nws_alerts.json", {}).values():
        for ident, a in state.get("alerts", {}).items():
            if eligible(a):
                found[ident] = a
    return found

def weather_text(data):
    c = data["current"]
    # Compact, one packet under normal conditions; remove optional fields first.
    observed = datetime.fromtimestamp(data["fetched"], TZ)
    prefix = f"HNI WX {data['location']} {observed:%m/%d %I:%M %p %Z}: "
    core = (f"{c['condition']['text']}; {c['temp_f']}°F, feels {c['feelslike_f']}°F; "
            f"humidity {c['humidity']}%; wind {c['wind_dir']} {c['wind_mph']} mph")
    options = [f", gust {c.get('gust_mph', 0)} mph", f"; vis {c.get('vis_miles', 'n/a')} mi"]
    for suffix in options:
        if len((prefix + core + suffix).encode()) <= MAX_BYTES:
            core += suffix
    message = prefix + core
    if len(message.encode()) > MAX_BYTES:
        message = (f"HNI WX {data['location']}: {c['temp_f']}°F; humidity {c['humidity']}%; "
                   f"wind {c['wind_dir']} {c['wind_mph']} mph; gust {c.get('gust_mph', 0)} mph")
    return message

def full_weather(data):
    c = data["current"]
    return ("Weather Conditions: " + data["location"] + "\n"
            + f"{datetime.fromtimestamp(data['fetched'], TZ):%Y-%m-%d %H:%M %Z}\n"
            + f"Condition: {c['condition']['text']}; Temp: {c['temp_f']}°F; "
            + f"Feels like: {c['feelslike_f']}°F; Wind chill: {c.get('windchill_f', 'N/A')}°F; "
            + f"Humidity: {c['humidity']}%; Wind: {c['wind_dir']} {c['wind_mph']} mph; "
            + f"Gust: {c.get('gust_mph', 'N/A')} mph; Visibility: {c.get('vis_miles', 'N/A')} mi")

def full_alert(a):
    return "\n\n".join(str(a.get(k) or "") for k in
                         ("event", "areaDesc", "headline", "description", "instruction", "ends", "expires"))

def email_send(subject, body):
    # SMTP is implemented only in the independent Pushover sender module.
    from pushover_sender import email_send as send
    return send(subject, body)

def radio_send(kind, part, channel=None):
    if channel is None:
        channel = config.CHANNEL
    if len(part.encode()) > MAX_BYTES:
        raise ValueError("RF packet over limit")
    # Share a lock across the two radios to avoid local transmit overlap.
    # Hold it for a short guard interval after the device accepts the packet.
    with (config.DATA / "rf.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            if kind == "meshtastic":
                cmd = [str(config.MESHTASTIC_CLI), "--port", config.MESHTASTIC_PORT,
                       "--sendtext", part, "--ch-index", str(channel)]
            else:
                interpreter = config.MESHCORE_CLI.resolve().parent / "python"
                cmd = [str(interpreter), str(config.BASE / "meshcore_sender.py"), "--radio-send", part]
            log(f"{kind} TX ({len(part.encode())} bytes): {part}")
            subprocess.run(cmd, check=True, timeout=45)
            log(f"{kind} radio command accepted (not RF delivery confirmation)")
            return True
        except (OSError, subprocess.SubprocessError) as exc:
            log(f"{kind} send failed: {type(exc).__name__}")
            return False
        finally:
            time.sleep(config.RF_DELAY)

def deliver(kind, subject, message, channel=None):
    if kind == "pushover":
        return email_send(subject, message)
    for part in packets(message):
        if not radio_send(kind, part, channel):
            return False
    return True

def load_history(kind):
    path = config.DATA / f"{kind}_history.json"
    data = read_json(path, {})
    if not isinstance(data, dict):
        raise ValueError("invalid history")
    return path, {k:v for k,v in data.items() if time.time()-v["updated"] < RETENTION}

def check_alerts(kind, preview=False):
    path, history = load_history(kind)
    groups = {}
    for ident,a in sorted(load_alerts().items(), key=lambda x:priority(x[1])):
        areas = local_areas(a)
        groups.setdefault(fingerprint(a,areas), []).append((ident,a,areas))
    for digest, group in groups.items():
        ident,a,areas = group[0]
        ids = [x[0] for x in group]
        key = "content:" + digest
        record = history.get(key)
        if (record and record.get("completed")) or any(history.get(i,{}).get("completed") for i in ids):
            if not preview:
                for i in ids:
                    history[i] = {"updated":time.time(),"completed":True}
                atomic_json(path,history)
            continue
        parts = [full_alert(a)] if kind == "pushover" else packets(summary(a,areas),numbered=True)
        if preview:
            log(f"{kind}: " + "\n".join(parts))
            continue
        if not record:
            record = {"updated":time.time(),"completed":False,"next":0,"parts":parts}
            history[key] = record
            atomic_json(path,history)
        for index in range(record["next"],len(record["parts"])):
            if not eligible(a):
                break
            part = record["parts"][index]
            ok = email_send("EAS Alert: " + a["event"],part) if kind == "pushover" else radio_send(kind,part)
            if not ok:
                log(f"{kind}: pending alert saved; will retry")
                return False
            record["next"] = index+1
            record["updated"] = time.time()
            atomic_json(path,history)
        if record["next"] == len(record["parts"]):
            record.update(completed=True,updated=time.time())
            record.pop("parts",None)
            for i in ids:
                history[i] = {"updated":time.time(),"completed":True}
            atomic_json(path,history)
            log(f"{kind}: alert submitted {ident}")
    return True

def scheduled_weather(kind, force=False, preview=False):
    date = now()
    due = [slot for slot in WEATHER_TIMES if slot <= date.strftime("%H:%M")]
    path = config.DATA / f"{kind}_weather_schedule.json"
    slot = date.strftime("%Y-%m-%d") + " " + due[-1] if due else None
    if not force and (not slot or read_json(path,{}).get("slot")==slot):
        return
    data = read_json(config.DATA / "weather.json", {})
    if not data or time.time()-data["fetched"] > config.WEATHER_MAX_AGE:
        log(f"{kind}: no fresh weather yet; retry on next cycle")
        return
    body = full_weather(data) if kind == "pushover" else weather_text(data)
    if preview:
        log(f"{kind} weather preview: {body}")
    elif deliver(kind,"Weather Update",body) and slot:
        atomic_json(path,{"slot":slot})

def monthly(kind):
    date = now()
    if date.day != 1 or date.strftime("%H:%M") < "12:00":
        return
    path = config.DATA / f"{kind}_monthly.json"
    month = date.strftime("%Y-%m")
    state = read_json(path,{})
    if state.get("month")!=month:
        state = {"month":month,"sent":[]}
    channels = config.MESHTASTIC_TEST_CHANNELS if kind=="meshtastic" else (config.CHANNEL,)
    message = f"HNI EAS Gateway: MONTHLY GATEWAY TEST ONLY. {date:%Y-%m-%d %H:%M %Z}"
    for channel in channels:
        if channel not in state["sent"]:
            if not deliver(kind,"Monthly EAS Gateway Test",message,channel):
                return
            state["sent"].append(channel)
            atomic_json(path,state)

def run_safe(fn,*args,**kwargs):
    try:
        return fn(*args,**kwargs)
    except Exception as exc:
        log(f"{fn.__name__} failed: {type(exc).__name__}")
        return False

def main(kind):
    p = argparse.ArgumentParser()
    action = p.add_mutually_exclusive_group()
    action.add_argument("--preview",action="store_true")
    action.add_argument("--weather",action="store_true")
    action.add_argument("--alerts",action="store_true")
    args = p.parse_args()
    if args.preview:
        check_alerts(kind,True)
        scheduled_weather(kind,force=True,preview=True)
        return
    with (config.DATA / f"{kind}.lock").open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("Sender already running; stop its service before manual transmission")
        if args.weather:
            scheduled_weather(kind,True)
            return
        if args.alerts:
            check_alerts(kind)
            return
        log(f"HNI {kind} sender v3.0")
        announced = False
        while True:
            run_safe(check_alerts,kind)
            if not announced:
                announced = run_safe(deliver,kind,"Startup Announcement",
                    f"HNI {kind} gateway activated {now():%Y-%m-%d %H:%M %Z}")
            # Retry weather independently even when an alert transmission fails.
            run_safe(scheduled_weather,kind)
            run_safe(monthly,kind)
            time.sleep(config.SENDER_INTERVAL)
