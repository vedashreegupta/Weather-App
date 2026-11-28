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

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        if message["type"] == "http.response.start":
            status_code[0] = message["status"]
            response_headers[0] = {k.decode("latin1"): v.decode("latin1") for k, v in message.get("headers", [])}
        elif message["type"] == "http.response.body":
            response_body.append(message.get("body", b""))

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
        status, _, raw = run_async(asgi_request(app, "GET", "/api/status"))
        self.assertEqual(status, 200)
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
        self.assertIn("results", json.loads(raw.decode("utf-8")))


if __name__ == "__main__":
    unittest.main()
