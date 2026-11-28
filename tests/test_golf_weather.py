import io
import json
import unittest
from datetime import date
from unittest.mock import patch
from urllib.error import URLError
from zoneinfo import ZoneInfo

import golf_support  # adds the golf API import path
import weather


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
        with patch.dict(weather._cache, clear=True), patch.object(weather, "urlopen", side_effect=[
                io.BytesIO(json.dumps({"properties": observation}).encode()), URLError("unavailable")]) as fetch:
            with self.assertLogs(level="WARNING"):
                result = weather.outlook()
            self.assertEqual(result["observation"]["description"], "Clear")
            self.assertIsNone(result["observation"]["fahrenheit"])
            self.assertIsNone(result["observation"]["wind_mph"])
            self.assertIsNone(result["forecast"])
            self.assertIsInstance(result["is_day"], bool)
            self.assertLess(result["daylight"]["rise"], result["daylight"]["set"])
            self.assertEqual(weather.outlook()["observation"], result["observation"])
            self.assertEqual(fetch.call_count, 2)
