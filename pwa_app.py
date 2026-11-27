"""
SkyPulse Weather - Zero-Flicker Mobile PWA Backend (Starlette + Uvicorn)
Reuses core Open-Meteo logic from weather.py with 10-minute in-memory caching.
"""

import os
import threading
import time
import anyio
from starlette.applications import Starlette
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route
import uvicorn

from weather import (
    NoInternetError,
    adjust_weather_day_night,
    detect_my_location,
    fetch_city_weather,
    fetch_multiple_cities,
    fetch_weather_by_coords,
    get_farmer_advisory,
    get_severe_alerts_detail,
    get_travel_packing_advice,
    get_umbrella_and_alerts,
    reverse_geocode,
    search_city_suggestions,
)

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
_MEM_CACHE = {}
_MEM_LOCK = threading.Lock()
CACHE_TTL = 600  # 10 minutes
_MAX_CACHE_ENTRIES = 500

# Concurrency limiter to protect upstream APIs from socket exhaustion during traffic bursts
_CONCURRENCY_SEMAPHORE = anyio.Semaphore(40)


def _cache_get(key):
    with _MEM_LOCK:
        entry = _MEM_CACHE.get(key)
        if entry and (time.time() - entry["ts"]) < CACHE_TTL:
            return entry["data"]
    return None


def _cache_set(key, data):
    with _MEM_LOCK:
        if len(_MEM_CACHE) >= _MAX_CACHE_ENTRIES:
            oldest = sorted(_MEM_CACHE.items(), key=lambda i: i[1]["ts"])[:50]
            for old_k, _ in oldest:
                _MEM_CACHE.pop(old_k, None)
        _MEM_CACHE[key] = {"ts": time.time(), "data": data}


def _enrich_weather(w, lang="en"):
    """Attach clean umbrella, packing, farming, and alert objects localized in requested language."""
    lang = (lang or "en").lower()
    umbrella_loc, alerts_loc = get_umbrella_and_alerts(w, color=False, lang=lang)
    umbrella_hi, alerts_hi = get_umbrella_and_alerts(w, color=False, lang="hi")
    
    enriched = adjust_weather_day_night(dict(w))
    enriched["umbrella"] = umbrella_loc
    enriched["alerts"] = alerts_loc
    enriched["travel_packing"] = get_travel_packing_advice(w, color=False, lang=lang)
    enriched["farmer_advisory"] = get_farmer_advisory(w, color=False, lang=lang)
    enriched["severe_alerts"] = get_severe_alerts_detail(w, color=False, lang=lang)

    # Maintain dual-lang backwards compatibility
    enriched["umbrella_hi"] = umbrella_hi
    enriched["alerts_hi"] = alerts_hi
    enriched["travel_packing_hi"] = get_travel_packing_advice(w, color=False, lang="hi")
    enriched["farmer_advisory_hi"] = get_farmer_advisory(w, color=False, lang="hi")
    enriched["severe_alerts_hi"] = get_severe_alerts_detail(w, color=False, lang="hi")
    return enriched


async def serve_index(request):
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


async def serve_manifest(request):
    return FileResponse(os.path.join(STATIC_DIR, "manifest.json"), media_type="application/manifest+json")


async def serve_sw(request):
    return FileResponse(os.path.join(STATIC_DIR, "sw.js"), media_type="application/javascript")


async def serve_icon(request):
    return FileResponse(os.path.join(STATIC_DIR, "icon.svg"), media_type="image/svg+xml")


async def api_weather(request):
    city = request.query_params.get("city", "").strip()
    lat_str = request.query_params.get("lat")
    lon_str = request.query_params.get("lon")
    lang = request.query_params.get("lang", "en").strip().lower()

    try:
        if lat_str is not None and lon_str is not None:
            lat = round(float(lat_str), 4)
            lon = round(float(lon_str), 4)
            key = f"coords:{lat},{lon}:{lang}"
            cached = _cache_get(key)
            if cached:
                return JSONResponse(cached)

            async with _CONCURRENCY_SEMAPHORE:
                name, country = await anyio.to_thread.run_sync(reverse_geocode, lat, lon)
                w = await anyio.to_thread.run_sync(fetch_weather_by_coords, name, country, lat, lon)

            payload = _enrich_weather(w, lang=lang)
            _cache_set(key, payload)
            return JSONResponse(payload)

        if not city:
            return JSONResponse({"error": "Please provide a city name."}, status_code=400)

        key = f"city:{city.lower()}:{lang}"
        cached = _cache_get(key)
        if cached:
            return JSONResponse(cached)

        async with _CONCURRENCY_SEMAPHORE:
            w = await anyio.to_thread.run_sync(fetch_city_weather, city)

        if not w:
            return JSONResponse({"error": f"City '{city}' not found."}, status_code=404)

        payload = _enrich_weather(w, lang=lang)
        _cache_set(key, payload)
        return JSONResponse(payload)

    except ValueError:
        return JSONResponse({"error": "Invalid coordinates."}, status_code=400)
    except NoInternetError:
        return JSONResponse({"error": "No internet connection and no offline cache available."}, status_code=503)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def api_auto_location(request):
    lang = request.query_params.get("lang", "en").strip().lower()
    try:
        async with _CONCURRENCY_SEMAPHORE:
            loc = await anyio.to_thread.run_sync(detect_my_location)
            if not loc:
                return JSONResponse({"error": "Could not auto-detect location."}, status_code=404)
            w = await anyio.to_thread.run_sync(fetch_weather_by_coords, loc["name"], loc["country"], loc["lat"], loc["lon"])
        return JSONResponse(_enrich_weather(w, lang=lang))
    except NoInternetError:
        return JSONResponse({"error": "No internet connection."}, status_code=503)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def api_compare(request):
    raw = request.query_params.get("cities", "")
    lang = request.query_params.get("lang", "en").strip().lower()
    cities = [c.strip() for c in raw.split(",") if c.strip()][:5]
    if not cities:
        return JSONResponse({"error": "Provide 1 to 5 cities separated by commas."}, status_code=400)

    key = "cmp:" + ",".join(c.lower() for c in cities) + f":{lang}"
    cached = _cache_get(key)
    if cached:
        return JSONResponse(cached)

    try:
        async with _CONCURRENCY_SEMAPHORE:
            results, missing = await anyio.to_thread.run_sync(fetch_multiple_cities, cities)
        payload = {
            "results": [_enrich_weather(w, lang=lang) for w in results],
            "missing": missing,
        }
        _cache_set(key, payload)
        return JSONResponse(payload)
    except NoInternetError:
        return JSONResponse({"error": "No internet connection."}, status_code=503)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def api_city_search(request):
    q = request.query_params.get("q", "").strip()
    if not q or len(q) < 2:
        return JSONResponse({"results": []})
    try:
        suggestions = await anyio.to_thread.run_sync(search_city_suggestions, q)
        return JSONResponse({"results": suggestions})
    except Exception as e:
        return JSONResponse({"results": [], "error": str(e)})


app = Starlette(
    routes=[
        Route("/", serve_index),
        Route("/manifest.json", serve_manifest),
        Route("/sw.js", serve_sw),
        Route("/icon.svg", serve_icon),
        Route("/api/weather", api_weather),
        Route("/api/auto-location", api_auto_location),
        Route("/api/compare", api_compare),
        Route("/api/city-search", api_city_search),
    ]
)

if __name__ == "__main__":
    import sys
    port = int(os.environ.get("PORT", 8000))
    for idx, arg in enumerate(sys.argv):
        if arg == "--port" and idx + 1 < len(sys.argv):
            port = int(sys.argv[idx + 1])
    print(f"🚀 Starting SkyPulse Mobile PWA at http://localhost:{port}")
    uvicorn.run(app, host="0.0.0.0", port=port)
