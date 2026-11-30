"""
SkyPlus Weather - Zero-Flicker Mobile PWA & Cloud Backend (Starlette + Uvicorn)
Integrated with Neon PostgreSQL for persistent history/cache and Radar API for geocoding.
"""

import os
import threading
import time
import json
import anyio
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

import db
import radar_client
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

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_STATIC_CANDIDATES = [
    os.path.join(_BASE_DIR, "public"),
    os.path.join(_BASE_DIR, "static"),
    _BASE_DIR,
]


def _get_static_path(filename):
    for candidate in _STATIC_CANDIDATES:
        p = os.path.join(candidate, filename)
        if os.path.isfile(p):
            return p
    return os.path.join(_BASE_DIR, "static", filename)


STATIC_DIR = os.path.join(_BASE_DIR, "static")
_MEM_CACHE = {}
_MEM_LOCK = threading.Lock()
CACHE_TTL = 600  # 10 minutes
_MAX_CACHE_ENTRIES = 500

# Concurrency limiter to protect upstream APIs from socket exhaustion during traffic bursts
_CONCURRENCY_SEMAPHORE = anyio.Semaphore(40)


def _cache_get(key):
    # 1. In-memory hot cache
    with _MEM_LOCK:
        entry = _MEM_CACHE.get(key)
        if entry and (time.time() - entry["ts"]) < CACHE_TTL:
            return entry["data"]
    # 2. Neon DB persistent cache
    try:
        db_cached = db.get_db_cache(key)
        if db_cached:
            with _MEM_LOCK:
                _MEM_CACHE[key] = {"ts": time.time(), "data": db_cached}
            return db_cached
    except Exception:
        pass
    return None


def _cache_set(key, data):
    with _MEM_LOCK:
        if len(_MEM_CACHE) >= _MAX_CACHE_ENTRIES:
            oldest = sorted(_MEM_CACHE.items(), key=lambda i: i[1]["ts"])[:50]
            for old_k, _ in oldest:
                _MEM_CACHE.pop(old_k, None)
        _MEM_CACHE[key] = {"ts": time.time(), "data": data}
    
    # Persist to Neon DB asynchronously or safely
    try:
        db.set_db_cache(key, data, ttl_seconds=CACHE_TTL)
    except Exception:
        pass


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
    return FileResponse(_get_static_path("index.html"))


async def serve_manifest(request):
    return FileResponse(_get_static_path("manifest.json"), media_type="application/manifest+json")


async def serve_sw(request):
    return FileResponse(_get_static_path("sw.js"), media_type="application/javascript")


async def serve_icon(request):
    return FileResponse(_get_static_path("icon.svg"), media_type="image/svg+xml")


async def serve_icon_png(request):
    return FileResponse(_get_static_path("icon-512.png"), media_type="image/png")


async def serve_og_image(request):
    return FileResponse(_get_static_path("og-image.png"), media_type="image/png")


async def api_weather(request):
    city = request.query_params.get("city", "").strip()
    country_param = request.query_params.get("country", "").strip()
    lat_str = request.query_params.get("lat")
    lon_str = request.query_params.get("lon")
    lang = request.query_params.get("lang", "en").strip().lower()

    try:
        if lat_str is not None and lon_str is not None:
            lat = round(float(lat_str), 4)
            lon = round(float(lon_str), 4)
            key = f"coords:{lat},{lon}:{lang}:{city.lower()}" if city else f"coords:{lat},{lon}:{lang}"
            cached = _cache_get(key)
            if cached:
                return JSONResponse(cached)

            async with _CONCURRENCY_SEMAPHORE:
                if city:
                    name, country = city, country_param
                else:
                    # Use Radar reverse geocoding when only coordinates are provided (e.g. GPS)
                    name, country = await anyio.to_thread.run_sync(radar_client.radar_reverse_geocode, lat, lon)
                w = await anyio.to_thread.run_sync(fetch_weather_by_coords, name, country, lat, lon)

            payload = _enrich_weather(w, lang=lang)
            _cache_set(key, payload)
            
            # Record in Neon DB
            try:
                db.record_search(
                    city_name=payload.get("name", name),
                    country=payload.get("country", country),
                    lat=payload.get("lat", lat),
                    lon=payload.get("lon", lon),
                    temp_c=payload.get("temp"),
                    condition=payload.get("condition"),
                    aqi=payload.get("aqi")
                )
            except Exception:
                pass

            return JSONResponse(payload)

        if not city:
            return JSONResponse({"error": "Please provide a city name."}, status_code=400)

        key = f"city:{city.lower()}:{lang}"
        cached = _cache_get(key)
        if cached:
            return JSONResponse(cached)

        async with _CONCURRENCY_SEMAPHORE:
            # Check Radar forward geocoding first only when Radar API key is configured
            if radar_client.is_radar_configured():
                radar_loc = await anyio.to_thread.run_sync(radar_client.radar_forward_geocode, city)
            else:
                radar_loc = None
            if radar_loc and "lat" in radar_loc and "lon" in radar_loc:
                w = await anyio.to_thread.run_sync(
                    fetch_weather_by_coords,
                    radar_loc.get("name", city),
                    radar_loc.get("country", ""),
                    radar_loc["lat"],
                    radar_loc["lon"]
                )
            else:
                w = await anyio.to_thread.run_sync(fetch_city_weather, city)

        if not w:
            return JSONResponse({"error": f"City '{city}' not found."}, status_code=404)

        payload = _enrich_weather(w, lang=lang)
        _cache_set(key, payload)

        # Record in Neon DB
        try:
            db.record_search(
                city_name=payload.get("name", city),
                country=payload.get("country", ""),
                lat=payload.get("lat"),
                lon=payload.get("lon"),
                temp_c=payload.get("temp"),
                condition=payload.get("condition"),
                aqi=payload.get("aqi")
            )
        except Exception:
            pass

        return JSONResponse(payload)

    except ValueError:
        return JSONResponse({"error": "Invalid coordinates."}, status_code=400)
    except NoInternetError:
        return JSONResponse({"error": "No internet connection and no offline cache available."}, status_code=503)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def api_auto_location(request):
    lang = request.query_params.get("lang", "en").strip().lower()
    fwd = request.headers.get("x-forwarded-for", "")
    client_ip = (fwd.split(",")[0].strip() if fwd else "") or request.headers.get("x-real-ip", "").strip()
    if client_ip in ("127.0.0.1", "::1", "localhost"):
        client_ip = ""
    try:
        async with _CONCURRENCY_SEMAPHORE:
            # Use Radar IP Geocode first with fallback
            loc = await anyio.to_thread.run_sync(radar_client.radar_ip_geocode, client_ip or None)
            if not loc:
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
        # Use local + Radar/Open-Meteo unified city suggestion engine
        suggestions = await anyio.to_thread.run_sync(search_city_suggestions, q)
        if not suggestions and radar_client.is_radar_configured():
            suggestions = await anyio.to_thread.run_sync(radar_client.radar_autocomplete, q, 6)
        return JSONResponse({"results": suggestions})
    except Exception as e:
        return JSONResponse({"results": [], "error": str(e)})


async def api_status(request):
    """Healthcheck endpoint reporting Neon DB, Radar API, and server metrics."""
    db_stat = db.get_db_status()
    radar_stat = radar_client.get_radar_status()
    return JSONResponse({
        "status": "healthy",
        "service": "SkyPlus Weather API",
        "timestamp": time.time(),
        "database": db_stat,
        "radar_api": radar_stat,
        "memory_cache_entries": len(_MEM_CACHE)
    })


async def api_history(request):
    """Return recent search history stored in Neon DB."""
    limit = int(request.query_params.get("limit", 8))
    history = db.get_recent_searches(limit=limit)
    return JSONResponse({"history": history})


async def api_favorites(request):
    """Get, add, or delete favorite cities in Neon DB."""
    if request.method == "GET":
        favorites = db.get_favorites()
        return JSONResponse({"favorites": favorites})
    
    if request.method == "POST":
        try:
            body = await request.json()
            city = body.get("city", "").strip()
            country = body.get("country", "")
            lat = body.get("lat")
            lon = body.get("lon")
            if not city:
                return JSONResponse({"error": "City name required"}, status_code=400)
            success = db.add_favorite(city, country, lat, lon)
            return JSONResponse({"success": success})
        except Exception as e:
            return JSONResponse({"error": str(e)}, status_code=400)

    if request.method == "DELETE":
        city = request.query_params.get("city", "").strip()
        if not city:
            return JSONResponse({"error": "City name required"}, status_code=400)
        success = db.remove_favorite(city)
        return JSONResponse({"success": success})

    return JSONResponse({"error": "Method not allowed"}, status_code=405)


class _ApiNoStoreMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store, max-age=0")
        return response


app = Starlette(
    middleware=[
        Middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
            allow_headers=["*"],
        ),
        Middleware(_ApiNoStoreMiddleware),
    ],
    routes=[
        Route("/", serve_index),
        Route("/manifest.json", serve_manifest),
        Route("/sw.js", serve_sw),
        Route("/icon.svg", serve_icon),
        Route("/icon-512.png", serve_icon_png),
        Route("/og-image.png", serve_og_image),
        Route("/api/weather", api_weather),
        Route("/api/auto-location", api_auto_location),
        Route("/api/compare", api_compare),
        Route("/api/city-search", api_city_search),
        Route("/api/status", api_status),
        Route("/api/history", api_history),
        Route("/api/favorites", api_favorites, methods=["GET", "POST", "DELETE"]),
    ],
)


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 8000))
    print(f"🚀 SkyPlus Cloud Server listening on port {port}")
    uvicorn.run(app, host="0.0.0.0", port=port)
