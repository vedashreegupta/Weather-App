"""
Automated Test Suite for Neon Database, Radar API, and Cloud Endpoints (Zero Extra Dependencies)
"""

import unittest
import json
import time
import asyncio
import db
import radar_client
from pwa_app import app


def run_async(coro):
    return asyncio.run(coro)


async def asgi_request(asgi_app, method="GET", path="/", query="", body=b"", headers=None):
    headers = headers or []
    req_scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": query.encode("utf-8"),
        "headers": [(k.lower().encode("utf-8"), v.encode("utf-8")) for k, v in headers],
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 12345),
    }
    response_body = []
    status_code = [200]
    response_headers = [{}]

    request_sent = False
    done_event = asyncio.Event()

    async def receive():
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        await done_event.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.start":
            status_code[0] = message["status"]
            response_headers[0] = {k.decode("latin1"): v.decode("latin1") for k, v in message.get("headers", [])}
        elif message["type"] == "http.response.body":
            response_body.append(message.get("body", b""))
            if not message.get("more_body", False):
                done_event.set()

    await asgi_app(req_scope, receive, send)
    return status_code[0], response_headers[0], b"".join(response_body)


class TestDatabaseLayer(unittest.TestCase):
    def setUp(self):
        db.init_db()

    def test_db_status(self):
        status = db.get_db_status()
        self.assertTrue(status["connected"])
        self.assertIn("provider", status)
        self.assertIn("stats", status)

    def test_record_and_get_search(self):
        unique_city = f"TestCity_{int(time.time()*1000)}"
        success = db.record_search(unique_city, "India", 18.52, 73.85, 25.0, "Sunny", 50)
        self.assertTrue(success)
        recent = db.get_recent_searches(limit=5)
        self.assertTrue(any(r["city"].lower() == unique_city.lower() for r in recent))

    def test_favorites_crud(self):
        fav_city = f"Fav_{int(time.time()*1000)}"
        add_ok = db.add_favorite(fav_city, "Testland", 12.34, 56.78)
        self.assertTrue(add_ok)

        favs = db.get_favorites()
        self.assertTrue(any(f["city"].lower() == fav_city.lower() for f in favs))

        del_ok = db.remove_favorite(fav_city)
        self.assertTrue(del_ok)
        favs_after = db.get_favorites()
        self.assertFalse(any(f["city"].lower() == fav_city.lower() for f in favs_after))

    def test_db_cache_ttl(self):
        test_k = f"cache_test_{int(time.time()*1000)}"
        data = {"temp": 28.5, "condition": "Clear"}
        db.set_db_cache(test_k, data, ttl_seconds=10)
        cached = db.get_db_cache(test_k)
        self.assertIsNotNone(cached)
        self.assertEqual(cached.get("temp"), 28.5)


class TestRadarIntegration(unittest.TestCase):
    def test_radar_status(self):
        st = radar_client.get_radar_status()
        self.assertIn("configured", st)
        self.assertIn("provider", st)
        self.assertIn("supported_features", st)

    def test_radar_autocomplete_structure(self):
        res = radar_client.radar_autocomplete("Pune", limit=3)
        self.assertIsInstance(res, list)

    def test_radar_reverse_geocode_structure(self):
        city, country = radar_client.radar_reverse_geocode(18.52, 73.85)
        self.assertIsInstance(city, str)
        self.assertIsInstance(country, str)


class TestCloudApiRoutes(unittest.TestCase):
    def test_api_status_endpoint(self):
        status, headers, raw = run_async(asgi_request(app, "GET", "/api/status"))
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("cache-control"), "no-store, max-age=0")
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(data.get("status"), "healthy")
        self.assertIn("database", data)
        self.assertIn("radar_api", data)

    def test_api_history_endpoint(self):
        status, _, raw = run_async(asgi_request(app, "GET", "/api/history"))
        self.assertEqual(status, 200)
        data = json.loads(raw.decode("utf-8"))
        self.assertIn("history", data)

    def test_api_favorites_endpoint(self):
        # GET
        status, _, raw = run_async(asgi_request(app, "GET", "/api/favorites"))
        self.assertEqual(status, 200)
        self.assertIn("favorites", json.loads(raw.decode("utf-8")))

        # POST
        body = json.dumps({"city": "Bengaluru", "country": "India"}).encode("utf-8")
        status, _, raw = run_async(asgi_request(app, "POST", "/api/favorites", body=body, headers=[("content-type", "application/json")]))
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(raw.decode("utf-8")).get("success"))

        # DELETE
        status, _, raw = run_async(asgi_request(app, "DELETE", "/api/favorites", query="city=Bengaluru"))
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(raw.decode("utf-8")).get("success"))

    def test_api_city_search(self):
        status, _, raw = run_async(asgi_request(app, "GET", "/api/city-search", query="q=Pu"))
        self.assertEqual(status, 200)
        payload = json.loads(raw.decode("utf-8"))
        self.assertIn("results", payload)
        self.assertGreaterEqual(len(payload["results"]), 1)
        first = payload["results"][0]
        self.assertEqual(first.get("name"), "Pune")
        self.assertIn("country", first)

    def test_mobile_city_search_and_original_features_in_html(self):
        status, _, raw = run_async(asgi_request(app, "GET", "/"))
        self.assertEqual(status, 200)
        html = raw.decode("utf-8")
        self.assertIn('id="citySearchForm"', html)
        self.assertIn('id="compareSearchForm"', html)
        self.assertIn('id="clearSearchBtn"', html)
        self.assertIn('id="mobileBottomNav"', html)
        self.assertIn('enterkeyhint="search"', html)
        self.assertIn('id="topNotifBtn"', html)
        self.assertIn('aria-expanded="false"', html)
        self.assertIn('SkyPlus', html)
        self.assertNotIn('SkyPulse', html)
        self.assertIn('WA_SHARE_ICON', html)
        self.assertNotIn('🔊 Listen Weather', html)
        self.assertNotIn('<span>📲</span>', html)
        self.assertNotIn('data-lang="es"', html)
        self.assertIn('chooseSuggestion(', html)
        self.assertIn('fetchOpenMeteoDirectWeather', html)
        self.assertIn('setActiveSuggestion(', html)
        self.assertNotIn('id="topInstallBtn"', html)
        self.assertNotIn('triggerPwaInstall', html)

    def test_api_weather_coords_with_explicit_city(self):
        from unittest.mock import patch
        import pwa_app
        sample = {
            "name": "London", "country": "Canada", "lat": 42.9849, "lon": -81.2453,
            "temp": 12.0, "feels_like": 10.0, "humidity": 65, "wind": 12.0,
            "wind_dir": 210, "wind_cardinal": "SSW", "condition": "Clear sky",
            "icon": "☀️", "art_key": "sun", "is_day": 1, "rain_prob": 10,
            "aqi": 35, "uv": 3.0, "sunrise": "07:15 AM", "sunset": "05:30 PM",
            "hourly": [], "daily": [],
        }
        with patch.object(pwa_app, "fetch_weather_by_coords", return_value=sample) as mock_fetch, \
             patch.object(pwa_app.radar_client, "radar_reverse_geocode") as mock_rev:
            status, _, raw = run_async(asgi_request(
                app, "GET", "/api/weather",
                query="lat=42.9849&lon=-81.2453&city=London&country=Canada&lang=en"
            ))
        self.assertEqual(status, 200)
        mock_rev.assert_not_called()
        mock_fetch.assert_called_once_with("London", "Canada", 42.9849, -81.2453)
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(data.get("name"), "London")
        self.assertEqual(data.get("country"), "Canada")

    def test_social_and_pwa_metadata(self):
        status, _, raw = run_async(asgi_request(app, "GET", "/"))
        self.assertEqual(status, 200)
        html = raw.decode("utf-8")
        for needle in (
            '<meta property="og:site_name" content="SkyPlus"',
            '<meta property="og:title" content="SkyPlus',
            '<meta property="og:description"',
            '<meta property="og:image" content="https://skyplus-forecast.vercel.app/og-image.png"',
            '<meta name="twitter:card" content="summary_large_image"',
            '<meta name="twitter:title" content="SkyPlus',
            '<meta name="application-name" content="SkyPlus"',
        ):
            self.assertIn(needle, html)
        self.assertNotIn("SkyPulse", html)
        self.assertNotIn("skypulse", html.lower())

        status, _, mraw = run_async(asgi_request(app, "GET", "/manifest.json"))
        self.assertEqual(status, 200)
        mjson = json.loads(mraw.decode("utf-8"))
        self.assertEqual(mjson.get("name"), "SkyPlus Weather")
        self.assertEqual(mjson.get("short_name"), "SkyPlus")
        self.assertNotIn("SkyPulse", mraw.decode("utf-8"))
        self.assertNotIn("skypulse", mraw.decode("utf-8").lower())

        for img_path in ("/og-image.png", "/icon-512.png"):
            st, _, body = run_async(asgi_request(app, "GET", img_path))
            self.assertEqual(st, 200, img_path)
            self.assertTrue(body.startswith(b"\x89PNG\r\n\x1a\n"), img_path)


if __name__ == "__main__":
    unittest.main()
