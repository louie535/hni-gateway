"""Shared pure formatting and state helpers, adapted from tested MeshCore v2.2."""
import hashlib, json, os, re, time
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import config

MAX_BYTES = 140

RETENTION = 30 * 86400

TZ = ZoneInfo(getattr(config, "TIMEZONE", "UTC"))

WEATHER_TIMES = ("08:00", "12:00", "18:00", "22:00")

AREAS = getattr(config, "AREAS", {})

def now():
    return datetime.now(TZ)

def clean(value):
    return " ".join(str(value or "").split())

def log(message):
    print(message, flush=True)

def atomic_json(path, data):
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    temp.replace(path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

def read_json(path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default

def packets(message, numbered=False):
    # Preserve every non-whitespace character; split at spaces when possible.
    # Explicit UTF-8 byte ceiling includes part labels; IDs stay internal.
    message = clean(message)
    if not message:
        return []
    single = f"[1/1] {message}" if numbered else message
    if len(single.encode("utf-8")) <= MAX_BYTES:
        return [single]
    limit = MAX_BYTES - 16
    if limit < 4:
        raise ValueError("Invalid packet budget")
    parts, current = [], ""
    for word in clean(message).split():
        if len(word.encode("utf-8")) > limit:
            if current:
                parts.append(current)
                current = ""
            for char in word:
                if len((current + char).encode("utf-8")) > limit:
                    parts.append(current)
                    current = ""
                current += char
            continue
        candidate = (current + " " + word).strip()
        if len(candidate.encode("utf-8")) > limit:
            parts.append(current)
            current = word
        else:
            current = candidate
    if current:
        parts.append(current)
    result = [f"[{i}/{len(parts)}] {part}"
              for i, part in enumerate(parts, 1)]
    if any(len(p.encode("utf-8")) > MAX_BYTES for p in result):
        raise ValueError("Packet exceeds byte limit")
    return result

def timestamp(value):
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()

def deadline(a):
    return timestamp(a.get("expires"))

def local_areas(a):
    geocode = a.get("geocode") or {}
    codes = set(geocode.get("UGC") or [])
    codes.update(str(u).rstrip("/").rsplit("/", 1)[-1]
                 for u in a.get("affectedZones") or [])
    # SAME codes are 6 digits: subdivision + state/county FIPS.
    for same in geocode.get("SAME") or []:
        same = str(same)
        if len(same) == 6 and same.isdigit():
            st = config.SAME_STATE_CODES.get(same[1:3])
            if st:
                county = st + "C" + same[3:]
                # Prefer precise zone codes when provided for that county.
                # SAME codes are used only if no UGC/affected zone was supplied.
                if not geocode.get("UGC") and not a.get("affectedZones"):
                    codes.add(county)
    return sorted({AREAS[c] for c in codes if c in AREAS})

def eligible(a):
    return (a.get("status") == "Actual"
            and a.get("messageType") in ("Alert", "Update")
            and (clean(a.get("response")).lower() in ("execute", "monitor", "shelter", "evacuate", "prepare", "avoid")
                 or "warning" in clean(a.get("event")).lower()
                 or "watch" in clean(a.get("event")).lower())
            and bool(local_areas(a))
            and (deadline(a) is None or deadline(a) > time.time()))

def summary(a, areas):
    """Short relay, not a substitute for the complete official NWS bulletin."""
    locations = ", ".join(sorted(set(areas)))
    event = clean(a.get("event")) or "Weather Alert"
    fields = [f"NWS {event}", locations]
    when = a.get("ends") or a.get("expires")
    if when:
        end = datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone(TZ)
        label = "Ends" if a.get("ends") else "Bulletin expires"
        fields.append(f"{label} {end:%b %d %I:%M %p %Z}")
    source = "Summary; full alert: weather.gov"
    # Match the actual packet splitter, including its part numbers.
    def fits(items, count):
        return len(packets(" | ".join(items + [source]), numbered=True)) <= count

    important = ("warning" in event.lower() or
                 a.get("severity") in ("Extreme", "Severe"))
    budget = 3 if important else 2

    # Prefer the official WHAT section, not the duplicated headline,
    # full affected-area list, long description, or END ALERT footer.
    desc = str(a.get("description") or "")
    match = re.search(r"(?:^|\n)\s*\*?\s*WHAT\s*\.\.\.\s*(.*?)(?=\n\s*\*?\s*(?:WHERE|WHEN|IMPACTS|ADDITIONAL DETAILS)\s*\.\.\.|\Z)",
                      desc, re.IGNORECASE | re.DOTALL)
    hazard = clean(match.group(1) if match else desc)
    # First complete sentence only. Do not truncate a sentence mid-instruction.
    def first_sentence(text):
        return re.split(r"(?<=[.!?])\s+", clean(text), maxsplit=1)[0]

    hazard = first_sentence(hazard)
    advice = first_sentence(a.get("instruction"))
    # Prefer useful hazard specifics to reprinting the headline. For serious
    # warnings give the official action priority if it fits.
    candidates = ([("Action", advice), ("What", hazard)] if important
                  else [("What", hazard), ("Action", advice)])
    for label, value in candidates:
        if value:
            item = f"{label}: {value}"
            if fits(fields + [item], budget):
                fields.append(item)
    return " | ".join(fields + [source])

def fingerprint(a, areas):
    # Include material content, location, issue/expiry times; never merge
    # different warning instructions just because their event names match.
    values = [areas] + [clean(a.get(k)) for k in
        ("event", "headline", "description", "instruction", "severity",
         "effective", "onset", "ends", "expires")]
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()

def priority(a):
    severity = {"Extreme": 0, "Severe": 1, "Moderate": 2, "Minor": 3}
    return (severity.get(a.get("severity"), 4),
            0 if "Warning" in a.get("event", "") else 1,
            0 if a.get("urgency") == "Immediate" else 1)

