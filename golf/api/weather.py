"""Public weather and approximate daylight times for Newport, Oregon.

The three National Weather Service feeds are cached per feed. A request never waits for a refresh
while recent data exists: expired data is served at once and refreshed in the background, and a
failed refresh keeps the last good data (for up to six hours). Only a cold start waits, with the
feeds fetched in parallel and the wait capped, so a slow weather service can't tie up API workers.
"""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from datetime import datetime, timedelta, timezone
from http.client import HTTPSConnection
from math import acos, cos, degrees, pi, radians, sin, tan
from threading import Lock
from time import monotonic
from urllib.error import URLError
from urllib.request import HTTPSHandler, Request, build_opener
from zoneinfo import ZoneInfo
import json
import logging
import socket
import ssl

LAT, LON = 44.6368, -124.0535
OBSERVATION = "https://api.weather.gov/stations/KONP/observations/latest"
FORECAST = "https://api.weather.gov/gridpoints/PQR/60,73/forecast"
HOURLY = "https://api.weather.gov/gridpoints/PQR/60,73/forecast/hourly"
FRESH, RETRY, STALE_LIMIT, COLD_WAIT = 900, 60, 6 * 3600, 8
_cache = {}      # url -> {"data": last good data, "good_at": monotonic time, "expires": monotonic time}
_inflight = {}   # url -> Future of the fetch in progress
_lock = Lock()
_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="nws")


def _ipv4_first(address, timeout=None, source_address=None, **_):
    """Like socket.create_connection, but try IPv4 addresses first. urllib tries addresses in DNS order
    and waits out each one, so a host without a working IPv6 route spent ~7 s per weather request."""
    host, port = address
    infos = sorted(socket.getaddrinfo(host, port, type=socket.SOCK_STREAM), key=lambda info: info[0] != socket.AF_INET)
    error = OSError(f"no addresses for {host}")
    for family, kind, proto, _canon, addr in infos:
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(addr)
            return sock
        except OSError as exc:
            error = exc
            sock.close()
    raise error


class _IPv4FirstConnection(HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _ipv4_first


class _IPv4FirstHandler(HTTPSHandler):
    _context = ssl.create_default_context()

    def https_open(self, req):
        return self.do_open(_IPv4FirstConnection, req, context=self._context)


urlopen = build_opener(_IPv4FirstHandler).open


def daylight(day):
    # NOAA fractional-year approximation; 90.833 degrees includes standard horizon refraction.
    angle = 2 * pi * (day.timetuple().tm_yday - 1) / 365
    eq = 229.18 * (0.000075 + 0.001868*cos(angle) - 0.032077*sin(angle)
                   - 0.014615*cos(2*angle) - 0.040849*sin(2*angle))
    dec = (0.006918 - 0.399912*cos(angle) + 0.070257*sin(angle) - 0.006758*cos(2*angle)
           + 0.000907*sin(2*angle) - 0.002697*cos(3*angle) + 0.00148*sin(3*angle))
    half = 4 * degrees(acos(cos(radians(90.833)) / (cos(radians(LAT))*cos(dec)) - tan(radians(LAT))*tan(dec)))
    noon = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + timedelta(minutes=720 - 4*LON - eq)
    return {"rise": noon - timedelta(minutes=half), "set": noon + timedelta(minutes=half), "minutes": round(2*half)}


def _fetch(url, extract):
    try:
        request = Request(url, headers={"User-Agent": "BrettsboxGolf/1.0 (https://brettsbox.com/golf/)",
                                        "Accept": "application/geo+json"})
        with urlopen(request, timeout=3) as response:
            return extract(json.load(response)["properties"])
    except (URLError, OSError, ValueError, KeyError, TypeError) as exc:
        logging.warning("Newport weather unavailable (%s): %s", url, exc)
        return None


def _usable(entry, now):
    return entry is not None and entry["good_at"] is not None and now - entry["good_at"] < STALE_LIMIT


def _refresh(url, extract):
    data = _fetch(url, extract)
    now = monotonic()
    with _lock:
        _inflight.pop(url, None)
        entry = _cache.setdefault(url, {"data": None, "good_at": None, "expires": 0})
        if data is not None:
            entry.update(data=data, good_at=now, expires=now + FRESH)
        else:
            entry["expires"] = now + RETRY
        return entry["data"] if _usable(entry, now) else None


def _start(url, extract):
    # Caller holds _lock. One fetch per feed at a time.
    if url not in _inflight:
        _inflight[url] = _pool.submit(_refresh, url, extract)
    return _inflight[url]


def _feeds(feeds):
    now = monotonic()
    results, cold = {}, {}
    with _lock:
        for key, (url, extract) in feeds.items():
            entry = _cache.get(url)
            if entry and now >= entry["expires"] and _usable(entry, now):
                _start(url, extract)
            if entry and (now < entry["expires"] or _usable(entry, now)):
                results[key] = entry["data"] if _usable(entry, now) else None
            else:
                cold[key] = _start(url, extract)
    deadline = monotonic() + COLD_WAIT
    for key, future in cold.items():
        try:
            results[key] = future.result(timeout=max(0, deadline - monotonic()))
        except FutureTimeout:
            logging.warning("Newport weather still loading (%s); answering without it", key)
            results[key] = None
    return results


def _observation(p):
    temp = p["temperature"]["value"]
    wind = (p.get("windSpeed") or {}).get("value")
    return {"at": p["timestamp"], "description": p["textDescription"],
            "fahrenheit": round(temp * 9/5 + 32) if temp is not None else None,
            "wind_mph": round(wind * 0.621371) if wind is not None else None}


def _forecast(p):
    return [{"start": row["startTime"], "end": row["endTime"], "name": row["name"],
             "summary": row["shortForecast"], "temperature": row["temperature"], "unit": row["temperatureUnit"],
             "daytime": row.get("isDaytime", True), "wind": row.get("windSpeed"),
             "precip": (row.get("probabilityOfPrecipitation") or {}).get("value")}
            for row in p["periods"][:7]]


def _hourly(p):
    return [{"start": row["startTime"], "end": row["endTime"], "summary": row["shortForecast"],
             "temperature": row["temperature"], "daytime": row.get("isDaytime", True),
             "precip": (row.get("probabilityOfPrecipitation") or {}).get("value")}
            for row in p["periods"][:30]]  # a few spare, so 24 upcoming hours remain after the current one


def outlook():
    data = _feeds({"observation": (OBSERVATION, _observation), "forecast": (FORECAST, _forecast),
                   "hourly": (HOURLY, _hourly)})
    light = daylight(datetime.now(ZoneInfo("America/Los_Angeles")).date())
    return {**data, "is_day": light["rise"] <= datetime.now(timezone.utc) < light["set"], "daylight": light}
