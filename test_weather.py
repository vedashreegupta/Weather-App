"""Unit tests for SkyPlus Weather core logic and PWA helpers."""

import os
import tempfile
import unittest
from unittest.mock import patch

import pwa_app
import weather


class TestWeatherCore(unittest.TestCase):
    def test_c_to_f(self):
        self.assertEqual(weather.c_to_f(0), 32.0)
        self.assertEqual(weather.c_to_f(25), 77.0)
        self.assertEqual(weather.c_to_f(-10), 14.0)

    def test_aqi_badge_ranges(self):
        self.assertEqual(weather.aqi_badge(None)[0], "N/A")
        self.assertEqual(weather.aqi_badge(42)[0], "Good")
        self.assertEqual(weather.aqi_badge(85)[0], "Moderate")
        self.assertEqual(weather.aqi_badge(130)[0], "Sensitive")
        self.assertEqual(weather.aqi_badge(180)[0], "Unhealthy")
        self.assertEqual(weather.aqi_badge(250)[0], "Hazardous")

    def test_umbrella_and_alerts_plain_and_triggers(self):
        extreme = {
            "condition": "Thunderstorm",
            "rain_prob": 80,
            "temp": 37.5,
            "wind": 40.0,
            "humidity": 90,
            "aqi": 175,
            "uv": 9.2,
        }
        umbrella, alerts = weather.get_umbrella_and_alerts(extreme, color=False)
        self.assertIn("Carry an umbrella", umbrella)
        self.assertNotIn("\033", umbrella)
        self.assertEqual(len(alerts), 6)  # storm, heat, wind, humidity, aqi, uv
        self.assertTrue(all("\033" not in a for a in alerts))

    def test_umbrella_mild_and_clear(self):
        mild_rain = {
            "condition": "Overcast",
            "rain_prob": 30,
            "temp": 22.0,
            "wind": 8.0,
            "humidity": 55,
            "aqi": 40,
            "uv": 3.0,
        }
        umbrella, alerts = weather.get_umbrella_and_alerts(mild_rain, color=False)
        self.assertIn("small umbrella", umbrella)
        self.assertEqual(alerts, [])

        foggy_cold = {
            "condition": "Fog",
            "rain_prob": 0,
            "temp": 8.0,
            "wind": 5.0,
            "humidity": 70,
        }
        umb2, alerts2 = weather.get_umbrella_and_alerts(foggy_cold, color=False)
        self.assertIn("No umbrella needed", umb2)
        self.assertEqual(len(alerts2), 2)  # cold + fog

    def test_build_hourly_strip(self):
        payload = {
            "current": {"time": "2026-11-12T14:15"},
            "hourly": {
                "time": [f"2026-11-12T{h:02d}:00" for h in range(12, 24)]
                + [f"2026-11-13T{h:02d}:00" for h in range(0, 4)],
                "temperature_2m": [28 + (i % 5) for i in range(16)],
                "precipitation_probability": [None if i == 2 else i * 5 for i in range(16)],
                "weather_code": [0] * 16,
            },
        }
        strip = weather.build_hourly_strip(payload)
        self.assertEqual(len(strip), 6)
        self.assertEqual(strip[0]["time"], "2PM")
        self.assertEqual(strip[0]["rain"], 0)  # None coerced safely to 0

    def test_build_daily_forecast(self):
        payload = {
            "daily": {
                "time": ["2026-11-12", "2026-11-13", "2026-11-14", "2026-11-15", "2026-11-16", "2026-11-17", "2026-11-18"],
                "weather_code": [0, 2, 61, 3, 95, 0, 1],
                "temperature_2m_max": [30.1, 29.5, 26.0, 28.0, 27.4, 31.0, 30.5],
                "temperature_2m_min": [18.2, 17.9, 16.5, 17.0, 18.0, 19.0, 18.4],
                "precipitation_probability_max": [0, None, 75, 20, 85, 5, 10],
            }
        }
        cards = weather.build_daily_forecast(payload)
        self.assertEqual(len(cards), 7)
        self.assertEqual(cards[0]["day"], "Today")
        self.assertEqual(cards[1]["rain_prob"], 0)
        self.assertEqual(cards[2]["condition"], "Light rain")

    def test_fetch_multiple_cities_parallel_order(self):
        def fake_fetch(city):
            if city == "Atlantis":
                return None
            return {"name": city, "temp": 25.0}

        with patch.object(weather, "fetch_city_weather", side_effect=fake_fetch):
            results, missing = weather.fetch_multiple_cities(["Pune", "Atlantis", "Tokyo", "Delhi"])
        self.assertEqual([r["name"] for r in results], ["Pune", "Tokyo", "Delhi"])
        self.assertEqual(missing, ["Atlantis"])

    def test_offline_cache_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_cache = os.path.join(tmpdir, "cache.json")
            with patch.object(weather, "CACHE_FILE", tmp_cache):
                weather.save_cache("Pune", {"name": "Pune", "temp": 26.5})
                loaded = weather.load_cache("pune")
                self.assertIsNotNone(loaded)
                self.assertEqual(loaded["temp"], 26.5)
                self.assertIn("cached_at", loaded)


    def test_travel_packing_advice_scenarios(self):
        # 1. Rainy trip scenario
        rainy_w = {
            "name": "Cherrapunji",
            "condition": "Heavy rain",
            "temp": 21.0,
            "rain_prob": 90,
            "daily": [
                {"temp_max": 24, "temp_min": 18, "rain_prob": 85},
                {"temp_max": 23, "temp_min": 17, "rain_prob": 90},
            ],
            "uv": 4,
            "aqi": 30,
            "humidity": 95,
        }
        pack_rain = weather.get_travel_packing_advice(rainy_w, color=False)
        self.assertIn("Rainy Trip", pack_rain["verdict"])
        self.assertNotIn("\033", pack_rain["verdict"])
        rain_cat = next(c for c in pack_rain["categories"] if "Rain" in c["title"])
        self.assertTrue(any("waterproof" in itm.lower() or "umbrella" in itm.lower() for itm in rain_cat["items"]))

        # 2. Cold mountain trip scenario
        cold_w = {
            "name": "Manali",
            "condition": "Clear sky",
            "temp": 4.0,
            "rain_prob": 5,
            "daily": [
                {"temp_max": 9, "temp_min": -2, "rain_prob": 10},
                {"temp_max": 8, "temp_min": -3, "rain_prob": 5},
            ],
            "uv": 3,
            "aqi": 25,
            "humidity": 45,
        }
        pack_cold = weather.get_travel_packing_advice(cold_w, color=False)
        self.assertIn("Chilly", pack_cold["verdict"])
        cloth_cat = next(c for c in pack_cold["categories"] if "Clothing" in c["title"])
        self.assertTrue(any("winter jacket" in itm.lower() or "thermal" in itm.lower() for itm in cloth_cat["items"]))

        # 3. Hot sunny trip scenario
        hot_w = {
            "name": "Dubai",
            "condition": "Sunny",
            "temp": 39.0,
            "rain_prob": 0,
            "daily": [
                {"temp_max": 41, "temp_min": 28, "rain_prob": 0},
            ],
            "uv": 9.5,
            "aqi": 115,
            "humidity": 30,
        }
        pack_hot = weather.get_travel_packing_advice(hot_w, color=False)
        self.assertIn("Hot & Sunny", pack_hot["verdict"])
        health_cat = next(c for c in pack_hot["categories"] if "Sun" in c["title"])
        self.assertTrue(any("sunglasses" in itm.lower() or "sunscreen" in itm.lower() for itm in health_cat["items"]))

        # 4. Hindi localization check for travel packing
        pack_rain_hi = weather.get_travel_packing_advice(rainy_w, color=False, lang="hi")
        self.assertIn("बारिश का मौसम", pack_rain_hi["verdict"])
        self.assertTrue(any("वाटरप्रूफ" in itm or "छाता" in itm for c in pack_rain_hi["categories"] for itm in c["items"]))

        # Marathi & Spanish travel packing check
        pack_rain_mr = weather.get_travel_packing_advice(rainy_w, color=False, lang="mr")
        self.assertIn("पावसाळी हवामान", pack_rain_mr["verdict"])
        pack_rain_es = weather.get_travel_packing_advice(rainy_w, color=False, lang="es")
        self.assertIn("Lluvioso", pack_rain_es["verdict"])

    def test_farmer_advisory_logic(self):
        # Wet scenario -> Pause irrigation, delay spraying, postpone harvest
        wet_w = {
            "name": "Sitamarhi",
            "condition": "Moderate rain",
            "temp": 26.0,
            "humidity": 88,
            "wind": 12.0,
            "rain_prob": 70,
            "daily": [
                {"temp_max": 28, "temp_min": 22, "rain_prob": 75},
                {"temp_max": 27, "temp_min": 21, "rain_prob": 65},
            ],
        }
        farm_wet = weather.get_farmer_advisory(wet_w, color=False)
        self.assertEqual(farm_wet["irrig_status"], "PAUSE")
        self.assertEqual(farm_wet["spray_status"], "DELAY")
        self.assertIn("POSTPONE HARVESTING", farm_wet["harvesting"])
        self.assertTrue(any("Fungal Disease" in a for a in farm_wet["stress_alerts"]))
        self.assertNotIn("\033", farm_wet["irrigation"])

        # Calm and dry ideal scenario
        dry_w = {
            "name": "Pune",
            "condition": "Sunny",
            "temp": 28.0,
            "humidity": 50,
            "wind": 9.0,
            "rain_prob": 5,
            "daily": [
                {"temp_max": 30, "temp_min": 18, "rain_prob": 10},
                {"temp_max": 31, "temp_min": 17, "rain_prob": 5},
            ],
        }
        farm_dry = weather.get_farmer_advisory(dry_w, color=False)
        self.assertEqual(farm_dry["irrig_status"], "NORMAL")
        self.assertEqual(farm_dry["spray_status"], "IDEAL")
        self.assertIn("SAFE HARVESTING WINDOW", farm_dry["harvesting"])

        # High wind condition -> DO NOT SPRAY
        windy_w = dict(dry_w, wind=24.0)
        farm_windy = weather.get_farmer_advisory(windy_w, color=False)
        self.assertEqual(farm_windy["spray_status"], "NO")

        # Frost risk condition -> Light evening irrigation
        frost_w = dict(dry_w, temp=7.0, daily=[{"temp_max": 16, "temp_min": 4, "rain_prob": 0}])
        farm_frost = weather.get_farmer_advisory(frost_w, color=False)
        self.assertEqual(farm_frost["irrig_status"], "LIGHT")
        self.assertTrue(any("Frost Risk" in a for a in farm_frost["stress_alerts"]))

        # Hindi farmer advisory check
        farm_wet_hi = weather.get_farmer_advisory(wet_w, color=False, lang="hi")
        self.assertIn("सिंचाई रोकें", farm_wet_hi["irrigation"])
        self.assertIn("छिड़काव टालें", farm_wet_hi["spraying"])
        self.assertIn("कटाई स्थगित", farm_wet_hi["harvesting"])

        # Marathi farmer advisory check
        farm_wet_mr = weather.get_farmer_advisory(wet_w, color=False, lang="mr")
        self.assertIn("पाणी देणे थांबवा", farm_wet_mr["irrigation"])
        self.assertIn("फवारणी", farm_wet_mr["spraying"])

        # Spanish farmer advisory check
        farm_wet_es = weather.get_farmer_advisory(wet_w, color=False, lang="es")
        self.assertIn("PAUSAR RIEGO", farm_wet_es["irrigation"])

    def test_severe_alerts_detail_hazards(self):
        # Hazard active: thunderstorm, gale wind, extreme heat, severe AQI
        hazard_w = {
            "name": "Delhi",
            "condition": "Thunderstorm with rain",
            "temp": 41.5,
            "wind": 45.0,
            "rain_prob": 85,
            "aqi": 260,
            "uv": 8.5,
        }
        alerts_detail = weather.get_severe_alerts_detail(hazard_w, color=False)
        self.assertEqual(alerts_detail["status"], "HAZARD_ACTIVE")
        self.assertGreaterEqual(alerts_detail["count"], 4)
        h_types = [h["type"] for h in alerts_detail["hazards"]]
        self.assertTrue(any("Thunderstorm" in t for t in h_types))
        self.assertTrue(any("Heatwave" in t for t in h_types))
        self.assertTrue(any("Gale Wind" in t for t in h_types))
        self.assertTrue(any("Air Quality" in t for t in h_types))

        # All clear scenario
        calm_w = {
            "name": "Bangalore",
            "condition": "Partly cloudy",
            "temp": 24.0,
            "wind": 10.0,
            "rain_prob": 15,
            "aqi": 45,
            "uv": 5.0,
        }
        clear_detail = weather.get_severe_alerts_detail(calm_w, color=False)
        self.assertEqual(clear_detail["status"], "ALL_CLEAR")
        self.assertEqual(clear_detail["count"], 0)
        self.assertEqual(clear_detail["hazards"], [])

        # Hindi severe alerts hazard check
        hazard_hi = weather.get_severe_alerts_detail(hazard_w, color=False, lang="hi")
        self.assertEqual(hazard_hi["status"], "HAZARD_ACTIVE")
        self.assertTrue(any("आंधी-तूफान" in h["type"] for h in hazard_hi["hazards"]))
        self.assertTrue(any("भीषण लू" in h["type"] for h in hazard_hi["hazards"]))

    def test_concurrent_city_fetches_single_flight(self):
        """Verify that 20 simultaneous requests coalesce into 1 fetch and never crash."""
        import concurrent.futures
        import threading
        import time

        call_count = 0
        call_lock = threading.Lock()

        def fake_coords(name, country, lat, lon):
            nonlocal call_count
            with call_lock:
                call_count += 1
            time.sleep(0.04)
            return {"name": name, "temp": 28.0, "condition": "Sunny"}

        def fake_json(url, retries=2):
            return {"results": [{"name": "CoalesceCity", "country": "India", "latitude": 18.5, "longitude": 73.8}]}

        with patch.object(weather, "fetch_json", side_effect=fake_json), \
             patch.object(weather, "fetch_weather_by_coords", side_effect=fake_coords):
            with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
                futs = [executor.submit(weather.fetch_city_weather, "CoalesceCity") for _ in range(20)]
                results = [f.result() for f in futs]

        self.assertEqual(len(results), 20)
        self.assertTrue(all(r["name"] == "CoalesceCity" for r in results))
        self.assertEqual(call_count, 1)  # Request coalescing verified!

    def test_search_city_suggestions(self):
        # Empty query
        self.assertEqual(weather.search_city_suggestions(""), [])
        self.assertEqual(weather.search_city_suggestions("a"), [])

        # Mocked geocoding search
        fake_geo = {
            "results": [
                {"name": "Pune", "country": "India", "admin1": "Maharashtra", "country_code": "IN", "latitude": 18.52, "longitude": 73.85},
                {"name": "Punta Arenas", "country": "Chile", "admin1": "Magallanes", "country_code": "CL", "latitude": -53.15, "longitude": -70.91},
            ]
        }
        with patch.object(weather, "fetch_json", return_value=fake_geo):
            suggs = weather.search_city_suggestions("pun", count=5)
            self.assertGreaterEqual(len(suggs), 2)
            self.assertEqual(suggs[0]["name"], "Pune")
            self.assertEqual(suggs[0]["country"], "India")
            self.assertIn("Pune, Maharashtra, India", suggs[0]["display"])

        # Local instant search for 'pat' and 'patna'
        pat_suggs = weather.search_city_suggestions("pat")
        self.assertTrue(any(s["name"] == "Patna" for s in pat_suggs))
        patna_suggs = weather.search_city_suggestions("patna")
        self.assertEqual(patna_suggs[0]["name"], "Patna")
        self.assertEqual(patna_suggs[0]["admin1"], "Bihar")
        self.assertEqual(patna_suggs[0]["country"], "India")

    def test_city_weather_lat_lon_for_radar(self):
        # Verify that fetch_city_weather returns lat and lon coordinates for live radar centering
        pune = weather.fetch_city_weather("Pune")
        self.assertIsNotNone(pune)
        self.assertIn("lat", pune)
        self.assertIn("lon", pune)
        self.assertAlmostEqual(pune["lat"], 18.5204, places=2)
        self.assertAlmostEqual(pune["lon"], 73.8567, places=2)

    def test_fetch_city_weather_comma_fallback(self):
        calls = []

        def fake_json(url, retries=2):
            calls.append(url)
            if "Pune%2C%20India" in url:
                return {"results": []}
            return {"results": [{"name": "Pune", "country": "India", "latitude": 18.5204, "longitude": 73.8567}]}

        with weather._WEATHER_MEM_LOCK:
            weather._WEATHER_MEM_CACHE.pop("pune, india", None)
        with patch.object(weather, "fetch_json", side_effect=fake_json), \
             patch.object(weather, "fetch_weather_by_coords", return_value={"name": "Pune", "country": "India", "lat": 18.5204, "lon": 73.8567, "temp": 27.0}):
            res = weather.fetch_city_weather("Pune, India")
        self.assertIsNotNone(res)
        self.assertEqual(res["name"], "Pune")
        self.assertEqual(len(calls), 2)


class TestPWAApp(unittest.TestCase):
    def test_static_assets_exist(self):
        for fname in ("index.html", "manifest.json", "sw.js", "icon.svg"):
            self.assertTrue(os.path.exists(os.path.join(pwa_app.STATIC_DIR, fname)), fname)

    def test_enrich_weather_and_mem_cache(self):
        sample = {
            "name": "Pune",
            "condition": "Clear sky",
            "rain_prob": 0,
            "temp": 26.0,
            "wind": 6.0,
            "humidity": 40,
        }
        enriched = pwa_app._enrich_weather(sample)
        self.assertIn("No umbrella needed", enriched["umbrella"])
        self.assertEqual(enriched["alerts"], [])
        self.assertIn("travel_packing", enriched)
        self.assertIn("farmer_advisory", enriched)
        self.assertIn("severe_alerts", enriched)
        self.assertIn("umbrella_hi", enriched)
        self.assertIn("alerts_hi", enriched)
        self.assertIn("travel_packing_hi", enriched)
        self.assertIn("farmer_advisory_hi", enriched)
        self.assertIn("severe_alerts_hi", enriched)

        pwa_app._cache_set("test:pune", enriched)
        self.assertEqual(pwa_app._cache_get("test:pune")["name"], "Pune")

    def test_pwa_routes_and_static_files(self):
        routes = {r.path: r for r in pwa_app.app.routes}
        for expected in ("/", "/manifest.json", "/sw.js", "/icon.svg", "/api/weather", "/api/auto-location", "/api/compare", "/api/city-search"):
            self.assertIn(expected, routes)

        for fname in ("index.html", "manifest.json", "sw.js", "icon.svg"):
            fpath = os.path.join(pwa_app.STATIC_DIR, fname)
            self.assertTrue(os.path.exists(fpath))
            self.assertGreater(os.path.getsize(fpath), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
