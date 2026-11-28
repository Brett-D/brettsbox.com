"""Public weather and approximate daylight times for Newport, Oregon."""
from datetime import datetime, timedelta, timezone
from math import acos, cos, degrees, pi, radians, sin, tan
from threading import Lock
from time import monotonic
from urllib.error import URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
import json
import logging

LAT, LON = 44.6368, -124.0535
OBSERVATION = "https://api.weather.gov/stations/KONP/observations/latest"
FORECAST = "https://api.weather.gov/gridpoints/PQR/60,73/forecast"
_cache = {}
_lock = Lock()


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


def _nws(url, extract):
    with _lock:
        cached = _cache.get(url)
        if cached and monotonic() < cached[0]:
            return cached[1]
        try:
            request = Request(url, headers={"User-Agent": "BrettsboxGolf/1.0 (https://brettsbox.com/golf/)",
                                            "Accept": "application/geo+json"})
            with urlopen(request, timeout=3) as response:
                data = extract(json.load(response)["properties"])
            ttl = 900
        except (URLError, OSError, ValueError, KeyError, TypeError) as exc:
            logging.warning("Newport weather unavailable (%s): %s", url, exc)
            data, ttl = None, 60
        _cache[url] = monotonic() + ttl, data
        return data


def outlook():
    def observation(p):
        temp = p["temperature"]["value"]
        wind = (p.get("windSpeed") or {}).get("value")
        return {"at": p["timestamp"], "description": p["textDescription"],
                "fahrenheit": round(temp * 9/5 + 32) if temp is not None else None,
                "wind_mph": round(wind * 0.621371) if wind is not None else None}

    def forecast(p):
        return [{"start": row["startTime"], "end": row["endTime"], "name": row["name"],
                 "summary": row["shortForecast"], "temperature": row["temperature"], "unit": row["temperatureUnit"],
                 "daytime": row.get("isDaytime", True), "wind": row.get("windSpeed"),
                 "precip": (row.get("probabilityOfPrecipitation") or {}).get("value")}
                for row in p["periods"][:7]]

    light = daylight(datetime.now(ZoneInfo("America/Los_Angeles")).date())
    return {"observation": _nws(OBSERVATION, observation), "forecast": _nws(FORECAST, forecast),
            "is_day": light["rise"] <= datetime.now(timezone.utc) < light["set"], "daylight": light}
