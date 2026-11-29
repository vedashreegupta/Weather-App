"""
Radar API Client for SkyPulse Weather
Provides location search, address autocomplete, forward/reverse geocoding,
and IP geolocation powered by Radar.io.
Includes graceful fallback to Open-Meteo & BigDataCloud if RADAR_API_KEY is not set.
"""

import os
import urllib.request
import urllib.parse
import json

# Load .env if present
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

RADAR_API_KEY = os.getenv("RADAR_API_KEY", "").strip() or os.getenv("RADAR_SECRET_KEY", "").strip() or os.getenv("RADAR_PUBLISHABLE_KEY", "").strip()
RADAR_BASE_URL = "https://api.radar.io/v1"


def is_radar_configured():
    """Return True if a Radar API Key is present in the environment."""
    return bool(RADAR_API_KEY)


def _radar_request(endpoint, params=None):
    """Execute authenticated GET request to Radar API."""
    if not RADAR_API_KEY:
        return None
    url = f"{RADAR_BASE_URL}/{endpoint}"
    if params:
        url += f"?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": RADAR_API_KEY,
            "User-Agent": "SkyPulse-Weather/2.0"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        # Fall back silently on any network or auth error
        return None
    return None


def radar_autocomplete(query, limit=6):
    """
    Search places/addresses using Radar Autocomplete API.
    Returns normalized list of location dictionaries.
    """
    if not query or len(query.strip()) < 2:
        return []

    if is_radar_configured():
        data = _radar_request("search/autocomplete", {"query": query.strip(), "limit": int(limit)})
        if data and "addresses" in data and len(data["addresses"]) > 0:
            results = []
            for item in data["addresses"][:limit]:
                city = item.get("city") or item.get("locality") or item.get("county") or item.get("name")
                country = item.get("country") or item.get("countryCode") or ""
                country_code = (item.get("countryCode") or "").upper()
                state = item.get("state") or item.get("administrativeArea") or ""
                lat = item.get("latitude")
                lon = item.get("longitude")
                formatted = item.get("formattedAddress") or f"{city}, {country}".strip(", ")
                if city and lat is not None and lon is not None:
                    results.append({
                        "name": city,
                        "country": country,
                        "admin1": state,
                        "state": state,
                        "country_code": country_code,
                        "lat": round(float(lat), 4),
                        "lon": round(float(lon), 4),
                        "formatted": formatted,
                        "display": formatted,
                        "source": "Radar API"
                    })
            if results:
                return results

    # Fallback to Open-Meteo Geocoding
    try:
        url = f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(query.strip())}&count={limit}&language=en&format=json"
        req = urllib.request.Request(url, headers={"User-Agent": "SkyPulse/2.0"})
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            results = []
            for item in data.get("results", []):
                disp = ", ".join(p for p in (item.get("name", ""), item.get("admin1", ""), item.get("country", "")) if p)
                results.append({
                    "name": item.get("name", ""),
                    "country": item.get("country", ""),
                    "admin1": item.get("admin1", ""),
                    "state": item.get("admin1", ""),
                    "country_code": (item.get("country_code") or "").upper(),
                    "lat": round(float(item.get("latitude", 0.0)), 4),
                    "lon": round(float(item.get("longitude", 0.0)), 4),
                    "formatted": disp,
                    "display": disp,
                    "source": "Open-Meteo (Fallback)"
                })
            return results
    except Exception:
        return []


def radar_forward_geocode(query):
    """Convert an address or city string to coordinates."""
    if not query:
        return None

    if is_radar_configured():
        data = _radar_request("geocode/forward", {"query": query.strip()})
        if data and "addresses" in data and len(data["addresses"]) > 0:
            top = data["addresses"][0]
            return {
                "name": top.get("city") or top.get("locality") or query.strip(),
                "country": top.get("country", ""),
                "state": top.get("state", ""),
                "lat": round(float(top["latitude"]), 4),
                "lon": round(float(top["longitude"]), 4),
                "source": "Radar API"
            }

    # Fallback to Open-Meteo
    try:
        url = f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(query.strip())}&count=1&language=en&format=json"
        req = urllib.request.Request(url, headers={"User-Agent": "SkyPulse/2.0"})
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            res = data.get("results", [])
            if res:
                top = res[0]
                return {
                    "name": top.get("name", query.strip()),
                    "country": top.get("country", ""),
                    "state": top.get("admin1", ""),
                    "lat": round(float(top["latitude"]), 4),
                    "lon": round(float(top["longitude"]), 4),
                    "source": "Open-Meteo (Fallback)"
                }
    except Exception:
        return None
    return None


def radar_reverse_geocode(lat, lon):
    """Convert coordinates (lat, lon) to (city, country)."""
    if is_radar_configured():
        data = _radar_request("geocode/reverse", {"coordinates": f"{lat},{lon}"})
        if data and "addresses" in data and len(data["addresses"]) > 0:
            top = data["addresses"][0]
            city = top.get("city") or top.get("locality") or top.get("name")
            country = top.get("country") or top.get("countryCode") or ""
            if city:
                return city, country

    # Fallback to BigDataCloud
    try:
        url = f"https://api.bigdatacloud.net/data/reverse-geocode-client?latitude={lat}&longitude={lon}&localityLanguage=en"
        req = urllib.request.Request(url, headers={"User-Agent": "SkyPulse/2.0"})
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            city = data.get("city") or data.get("locality") or data.get("principalSubdivision")
            country = data.get("countryName", "")
            if city:
                return city, country
    except Exception:
        pass
    return f"{lat:.2f}, {lon:.2f}", "GPS"


def radar_ip_geocode(client_ip=None):
    """Detect current user's location via Radar IP Geocode API or free IP geolocation."""
    if is_radar_configured():
        params = {"ip": client_ip} if client_ip else None
        data = _radar_request("geocode/ip", params)
        if data and "address" in data:
            addr = data["address"]
            city = addr.get("city") or addr.get("locality")
            country = addr.get("country") or ""
            lat = addr.get("latitude")
            lon = addr.get("longitude")
            if city and lat is not None and lon is not None:
                return {
                    "name": city,
                    "country": country,
                    "lat": round(float(lat), 4),
                    "lon": round(float(lon), 4),
                    "source": "Radar API (IP)"
                }

    # Fallback to free ipwho.is / ipapi.co
    ip_seg = f"{urllib.parse.quote(client_ip)}" if client_ip else ""
    urls = (
        f"https://ipwho.is/{ip_seg}",
        f"https://ipapi.co/{ip_seg}/json/" if ip_seg else "https://ipapi.co/json/",
    )
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "SkyPulse/2.0"})
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                lat = data.get("latitude")
                lon = data.get("longitude")
                city = data.get("city")
                country = data.get("country") or data.get("country_name") or ""
                if lat is not None and lon is not None and city:
                    return {
                        "name": city,
                        "country": country,
                        "lat": round(float(lat), 4),
                        "lon": round(float(lon), 4),
                        "source": "IP Geolocation (Fallback)"
                    }
        except Exception:
            continue
    return None


def get_radar_status():
    """Return health/configuration status of Radar API."""
    return {
        "configured": is_radar_configured(),
        "provider": "Radar.io Geocoding API" if is_radar_configured() else "Open-Meteo Geocoding (Fallback)",
        "has_api_key": bool(RADAR_API_KEY),
        "supported_features": [
            "Place & Address Autocomplete",
            "Forward Geocoding",
            "Reverse Geocoding",
            "IP-based Geolocation"
        ]
    }
