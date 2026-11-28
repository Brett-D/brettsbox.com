import io
import json
import threading
import time
import unittest
from datetime import date
from unittest.mock import patch
from urllib.error import URLError
from zoneinfo import ZoneInfo

import golf_support  # adds the golf API import path
import weather


def by_url(responses, delay=0):
    """urlopen stand-in: a JSON body or an exception per feed URL, whatever order the threads call in."""
    def fake(request, timeout):
        time.sleep(delay)
        answer = responses[request.full_url]
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(json.dumps({"properties": answer}).encode())
    return fake


class NewportOutlookTests(unittest.TestCase):
    def test_daylight_is_on_selected_pacific_day_in_summer_and_winter(self):
        zone = ZoneInfo("America/Los_Angeles")
        for day, rise_hour, set_hour in [(date(2026, 6, 21), 5, 21), (date(2026, 12, 21), 7, 16)]:
            light = weather.daylight(day)
            rise, setting = (light[k].astimezone(zone) for k in ("rise", "set"))
            self.assertEqual((rise.date(), setting.date()), (day, day))
            self.assertEqual((rise.hour, setting.hour), (rise_hour, set_hour))
            self.assertEqual(light["minutes"], round((setting - rise).total_seconds() / 60))

    def test_missing_temperature_and_forecast_outage_are_independent_and_cached(self):
        observation = {"timestamp": "2026-11-28T07:35:00Z", "textDescription": "Clear", "temperature": {"value": None}}
        hour = {"startTime": "2026-11-28T09:00:00-08:00", "endTime": "2026-11-28T10:00:00-08:00",
                "shortForecast": "Partly Sunny", "temperature": 46, "isDaytime": True,
                "probabilityOfPrecipitation": {"value": 0}}
        with patch.dict(weather._cache, clear=True), patch.object(weather, "urlopen", side_effect=by_url({
                weather.OBSERVATION: observation, weather.FORECAST: URLError("unavailable"),
                weather.HOURLY: {"periods": [hour]}})) as fetch:
            with self.assertLogs(level="WARNING"):
                result = weather.outlook()
            self.assertEqual(result["observation"]["description"], "Clear")
            self.assertIsNone(result["observation"]["fahrenheit"])
            self.assertIsNone(result["observation"]["wind_mph"])
            self.assertIsNone(result["forecast"])
            self.assertEqual(result["hourly"], [{"start": hour["startTime"], "end": hour["endTime"], "summary": "Partly Sunny",
                                                 "temperature": 46, "daytime": True, "precip": 0}])
            self.assertIsInstance(result["is_day"], bool)
            self.assertLess(result["daylight"]["rise"], result["daylight"]["set"])
            self.assertEqual(weather.outlook()["observation"], result["observation"])
            self.assertEqual(fetch.call_count, 3)

    def test_cold_start_fetches_the_feeds_in_parallel(self):
        feeds = {weather.OBSERVATION: URLError("down"), weather.FORECAST: URLError("down"), weather.HOURLY: URLError("down")}
        with patch.dict(weather._cache, clear=True), patch.object(weather, "urlopen", side_effect=by_url(feeds, delay=0.5)):
            started = time.monotonic()
            with self.assertLogs(level="WARNING"):
                weather.outlook()
            self.assertLess(time.monotonic() - started, 1.2)  # one round trip, not three

    def test_expired_weather_is_served_at_once_and_kept_when_the_refresh_fails(self):
        release = threading.Event()

        def slow_failure(request, timeout):
            release.wait(5)
            raise URLError("weather service down")

        expired = weather.monotonic() - 1
        saved = {url: {"data": f"saved {url}", "good_at": weather.monotonic() - 3600, "expires": expired}
                 for url in (weather.OBSERVATION, weather.FORECAST, weather.HOURLY)}
        with patch.dict(weather._cache, saved, clear=True), patch.object(weather, "urlopen", side_effect=slow_failure) as fetch:
            with self.assertLogs(level="WARNING"):
                started = time.monotonic()
                result = weather.outlook()
                self.assertLess(time.monotonic() - started, 1)  # did not wait for the stuck refresh
                self.assertEqual(result["forecast"], f"saved {weather.FORECAST}")
                refreshing = list(weather._inflight.values())
                self.assertEqual(len(refreshing), 3)
                self.assertEqual(weather.outlook()["hourly"], f"saved {weather.HOURLY}")  # no second fetch started
                release.set()
                for future in refreshing:
                    future.result(5)
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(weather.outlook()["observation"], f"saved {weather.OBSERVATION}")  # kept, retried later
            weather._cache[weather.FORECAST]["good_at"] = weather.monotonic() - weather.STALE_LIMIT - 1
            weather._cache[weather.FORECAST]["expires"] = expired
            release.clear()
            fetch.side_effect = by_url({weather.FORECAST: URLError("still down")})
            with self.assertLogs(level="WARNING"):
                self.assertIsNone(weather.outlook()["forecast"])  # too old to show

    def test_connections_try_ipv4_before_ipv6(self):
        tried = []

        class FakeSocket:
            def __init__(self, family, kind, proto):
                self.family = family

            def settimeout(self, timeout):
                pass

            def connect(self, addr):
                tried.append(self.family)
                if self.family == weather.socket.AF_INET6:
                    raise TimeoutError("no IPv6 route")

            def close(self):
                pass

        infos = [(weather.socket.AF_INET6, weather.socket.SOCK_STREAM, 6, "", ("2600::1", 443, 0, 0)),
                 (weather.socket.AF_INET, weather.socket.SOCK_STREAM, 6, "", ("192.0.2.1", 443))]
        with patch.object(weather.socket, "getaddrinfo", return_value=infos), \
                patch.object(weather.socket, "socket", FakeSocket):
            weather._ipv4_first(("api.weather.gov", 443), timeout=3)
        self.assertEqual(tried, [weather.socket.AF_INET])
