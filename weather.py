from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import os
import re
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

try:
    import radar_client
except ImportError:
    radar_client = None

try:
    import db
except ImportError:
    db = None

CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".weather_cache.json")

# ANSI Colors for a vibrant terminal UI
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
CYAN = "\033[96m"
BLUE = "\033[94m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
MAGENTA = "\033[95m"
WHITE = "\033[97m"

# Weather codes: code -> (label, emoji, art_key)
WEATHER_CODES = {
    0: ("Clear sky", "☀️", "sun"),
    1: ("Mainly clear", "🌤️", "sun"),
    2: ("Partly cloudy", "⛅", "partly"),
    3: ("Overcast", "☁️", "cloud"),
    45: ("Fog", "🌫️", "fog"),
    48: ("Haze", "🌫️", "fog"),
    51: ("Light drizzle", "🌦️", "rain"),
    53: ("Moderate drizzle", "🌦️", "rain"),
    55: ("Dense drizzle", "🌧️", "rain"),
    61: ("Light rain", "🌧️", "rain"),
    63: ("Moderate rain", "🌧️", "rain"),
    65: ("Heavy rain", "🌧️", "rain"),
    71: ("Light snow", "❄️", "snow"),
    73: ("Moderate snow", "❄️", "snow"),
    75: ("Heavy snow", "❄️", "snow"),
    80: ("Rain showers", "🌦️", "rain"),
    81: ("Moderate showers", "🌧️", "rain"),
    82: ("Heavy showers", "⛈️", "storm"),
    95: ("Thunderstorm", "⛈️", "storm"),
    96: ("Thunderstorm + hail", "⛈️", "storm"),
    99: ("Severe thunderstorm", "⛈️", "storm"),
}

WEATHER_ART = {
    "sun": [
        f"{YELLOW}    \\   /    {RESET}",
        f"{YELLOW}     .-.     {RESET}",
        f"{YELLOW}  ― (   ) ―  {RESET}",
        f"{YELLOW}     `-'     {RESET}",
        f"{YELLOW}    /   \\    {RESET}",
    ],
    "partly": [
        f"{YELLOW}   \\  /      {RESET}",
        f"{YELLOW} _ /\"\"{WHITE}.-.    {RESET}",
        f"{YELLOW}   \\_{WHITE}(   ).  {RESET}",
        f"{WHITE}   /(___(__) {RESET}",
        "             ",
    ],
    "cloud": [
        "             ",
        f"{WHITE}     .--.    {RESET}",
        f"{WHITE}  .-(    ).  {RESET}",
        f"{WHITE} (___.__)__) {RESET}",
        "             ",
    ],
    "rain": [
        f"{WHITE}     .--.    {RESET}",
        f"{WHITE}  .-(    ).  {RESET}",
        f"{WHITE} (___.__)__) {RESET}",
        f"{CYAN}  ʻ‚ʻ‚ʻ‚ʻ‚   {RESET}",
        "             ",
    ],
    "storm": [
        f"{WHITE}     .--.    {RESET}",
        f"{WHITE}  .-(    ).  {RESET}",
        f"{WHITE} (___.__)__) {RESET}",
        f"{YELLOW}   ⚡{CYAN}ʻ‚{YELLOW}⚡{CYAN}‚    {RESET}",
        "             ",
    ],
    "fog": [
        "             ",
        f"{DIM} _ - _ - _ - {RESET}",
        f"{DIM}  _ - _ - _  {RESET}",
        f"{DIM} _ - _ - _ - {RESET}",
        "             ",
    ],
    "snow": [
        f"{WHITE}     .--.    {RESET}",
        f"{WHITE}  .-(    ).  {RESET}",
        f"{WHITE} (___.__)__) {RESET}",
        f"{CYAN}  *  *  *  * {RESET}",
        "             ",
    ],
    "moon": [
        "             ",
        f"{YELLOW}        .--.  {RESET}",
        f"{YELLOW}       / _.-' {RESET}",
        f"{YELLOW}       \\  '-. {RESET}",
        f"{YELLOW}        '--'  {RESET}",
        "             ",
    ],
    "moon_cloud": [
        f"{YELLOW}      .-.     {RESET}",
        f"{WHITE}     .-( {YELLOW}'{WHITE} ).  {RESET}",
        f"{WHITE}    (___.__)__) {RESET}",
        "             ",
        "             ",
    ],
}


class NoInternetError(Exception):
    """Raised when network/internet connection is unavailable."""


def fetch_json(url, retries=2, timeout=8):
    """Fetch JSON data from an API URL with simple retry logic."""
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "SmartWeatherCLI/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return json.loads(response.read().decode())
        except (urllib.error.URLError, TimeoutError) as err:
            last_err = err
            if attempt < retries:
                time.sleep(0.5)
    raise NoInternetError(f"Network unreachable ({last_err})")


CACHE_LOCK = threading.Lock()

# High-Concurrency In-Memory LRU Cache with TTL (prevents repeat API calls)
_WEATHER_MEM_CACHE = {}
_WEATHER_MEM_LOCK = threading.Lock()
_WEATHER_MEM_TTL = 600  # 10 minutes cache
_MAX_MEM_CACHE_ENTRIES = 500

# Single-Flight Request Coalescing (Thundering Herd protection for 100+ concurrent users)
_IN_FLIGHT_CALLS = {}
_IN_FLIGHT_LOCK = threading.Lock()


class _InFlightCall:
    def __init__(self):
        self.event = threading.Event()
        self.result = None
        self.exc = None


def get_mem_weather(key):
    """Retrieve weather from in-memory cache if fresh (sub-millisecond return)."""
    k = key.strip().lower()
    with _WEATHER_MEM_LOCK:
        entry = _WEATHER_MEM_CACHE.get(k)
        if entry:
            ts, data = entry
            if (time.time() - ts) < _WEATHER_MEM_TTL:
                return dict(data)
    return None


def set_mem_weather(key, data):
    """Store weather into in-memory cache with bounded LRU eviction."""
    k = key.strip().lower()
    with _WEATHER_MEM_LOCK:
        if len(_WEATHER_MEM_CACHE) >= _MAX_MEM_CACHE_ENTRIES:
            oldest = sorted(_WEATHER_MEM_CACHE.items(), key=lambda item: item[1][0])[:50]
            for old_k, _ in oldest:
                _WEATHER_MEM_CACHE.pop(old_k, None)
        _WEATHER_MEM_CACHE[k] = (time.time(), dict(data))


def save_cache(key, weather_obj):
    """Save last successful weather report locally for offline fallback."""
    try:
        with CACHE_LOCK:
            target = CACHE_FILE
            parent = os.path.dirname(os.path.abspath(target)) or "."
            if os.environ.get("VERCEL") or not os.access(parent, os.W_OK):
                target = os.path.join(tempfile.gettempdir(), ".weather_cache.json")
            cache = {}
            if os.path.exists(target):
                with open(target, "r", encoding="utf-8") as f:
                    cache = json.load(f)
            elif target != CACHE_FILE and os.path.exists(CACHE_FILE):
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
                    cache = json.load(f)
            weather_copy = dict(weather_obj)
            weather_copy["cached_at"] = datetime.now().strftime("%d %b, %I:%M %p")
            cache[key.lower()] = weather_copy
            with open(target, "w", encoding="utf-8") as f:
                json.dump(cache, f, indent=2)
    except Exception:
        pass


def is_night_time_now(w):
    """Check if the current wall-clock time represents nighttime for weather object w."""
    if not isinstance(w, dict):
        return False
    sunrise_str = w.get("sunrise")
    sunset_str = w.get("sunset")
    if sunrise_str and sunset_str and sunrise_str != "N/A" and sunset_str != "N/A":
        try:
            now = datetime.now()
            s_rise = datetime.strptime(sunrise_str.strip(), "%I:%M %p").time()
            s_set = datetime.strptime(sunset_str.strip(), "%I:%M %p").time()
            now_t = now.time()
            if s_rise <= now_t < s_set:
                return False
            return True
        except Exception:
            pass
    if "is_day" in w and w["is_day"] is not None:
        return int(w["is_day"]) == 0
    h = datetime.now().hour
    return h < 6 or h >= 18


def adjust_weather_day_night(w):
    """Dynamically adjust weather object's art_key, icon, and is_day based on real-time sunrise/sunset."""
    if not isinstance(w, dict):
        return w
    is_night = is_night_time_now(w)
    w["is_day"] = 0 if is_night else 1
    if is_night:
        if w.get("art_key") == "sun":
            w["art_key"] = "moon"
            w["icon"] = "🌙"
        elif w.get("art_key") == "partly":
            w["art_key"] = "moon_cloud"
            w["icon"] = "☁️"
    else:
        if w.get("art_key") == "moon":
            w["art_key"] = "sun"
            w["icon"] = "☀️"
        elif w.get("art_key") == "moon_cloud":
            w["art_key"] = "partly"
            w["icon"] = "⛅"
    for h in w.get("hourly", []):
        t_str = str(h.get("time", "")).upper()
        if "PM" in t_str or "AM" in t_str:
            try:
                num = int("".join(c for c in t_str if c.isdigit()))
                h24 = num
                if "PM" in t_str and num < 12:
                    h24 += 12
                elif "AM" in t_str and num == 12:
                    h24 = 0
                if h24 < 6 or h24 >= 18:
                    if h.get("icon") in ("☀️", "🌤️"):
                        h["icon"] = "🌙"
                    elif h.get("icon") == "⛅":
                        h["icon"] = "☁️"
            except Exception:
                pass
    return w


def load_cache(key):
    """Load cached weather if offline."""
    try:
        with CACHE_LOCK:
            tmp_cache = os.path.join(tempfile.gettempdir(), ".weather_cache.json")
            for candidate in (tmp_cache, CACHE_FILE):
                if os.path.exists(candidate):
                    with open(candidate, "r", encoding="utf-8") as f:
                        cache = json.load(f)
                    val = cache.get(key.lower())
                    if val:
                        return adjust_weather_day_night(val)
            return None
    except Exception:
        pass
    return None


def detect_my_location():
    """Auto-detect approximate GPS coordinates & city via Radar IP Geocode with fallback."""
    if radar_client and radar_client.is_radar_configured():
        try:
            loc = radar_client.radar_ip_geocode()
            if loc:
                return loc
        except Exception:
            pass
    for url in ("https://ipwho.is/", "https://ipapi.co/json/"):
        try:
            data = fetch_json(url, retries=1)
            lat = data.get("latitude")
            lon = data.get("longitude")
            city = data.get("city")
            country = data.get("country") or data.get("country_name") or ""
            if lat is not None and lon is not None and city:
                return {"name": city, "country": country, "lat": lat, "lon": lon}
        except Exception:
            continue
    return None


def format_time(iso_str):
    """Convert '2026-11-12T06:42' to '06:42 AM'."""
    if not iso_str:
        return "N/A"
    return datetime.fromisoformat(iso_str).strftime("%I:%M %p")


def temp_color(temp):
    """Pick an ANSI color based on temperature."""
    if temp >= 35:
        return RED
    if temp >= 25:
        return YELLOW
    if temp >= 15:
        return GREEN
    return CYAN


def aqi_badge(aqi):
    """Return (label, color) for US AQI value."""
    if aqi is None:
        return "N/A", DIM
    if aqi <= 50:
        return "Good", GREEN
    if aqi <= 100:
        return "Moderate", YELLOW
    if aqi <= 150:
        return "Sensitive", YELLOW
    if aqi <= 200:
        return "Unhealthy", RED
    return "Hazardous", MAGENTA


def make_bar(percent, width=8, fill_color=CYAN):
    """Create a visual progress bar like '████░░░░'."""
    clamped = max(0, min(100, int(percent)))
    filled = round((clamped / 100) * width)
    return f"{fill_color}{'█' * filled}{DIM}{'░' * (width - filled)}{RESET}"


def visible_len(text):
    """Display column width of text (ignoring ANSI codes and handling wide emojis)."""
    clean = re.sub(r"\033\[[0-9;]*m", "", text)
    width = 0
    prev_narrow = False
    for ch in clean:
        if ch == "\ufe0f":
            if prev_narrow:
                width += 1
                prev_narrow = False
            continue
        if unicodedata.combining(ch):
            continue
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            width += 2
            prev_narrow = False
        else:
            width += 1
            prev_narrow = True
    return width


def pad_ansi(text, width):
    """Pad colored text to a fixed visible column width."""
    padding = max(0, width - visible_len(text))
    return text + (" " * padding)


def build_hourly_strip(data):
    """Extract next 6 upcoming 2-hour forecast slots starting from current hour."""
    hourly = data.get("hourly", {})
    times = hourly.get("time", [])
    temps = hourly.get("temperature_2m", [])
    probs = hourly.get("precipitation_probability", [])
    codes = hourly.get("weather_code", [])
    is_days = hourly.get("is_day", [])
    curr_time = data.get("current", {}).get("time", "")[:13]

    start_idx = 0
    for idx, t in enumerate(times):
        if t[:13] >= curr_time:
            start_idx = idx
            break

    strip = []
    for idx in range(start_idx, min(len(times), start_idx + 12), 2):
        dt = datetime.fromisoformat(times[idx])
        label = dt.strftime("%I%p").lstrip("0")
        hour_val = dt.hour
        is_day_slot = is_days[idx] if idx < len(is_days) and is_days[idx] is not None else (1 if 6 <= hour_val < 18 else 0)
        _, emoji, art_key = WEATHER_CODES.get(codes[idx], ("Unknown", "❓", "cloud"))
        if not is_day_slot:
            if art_key == "sun":
                emoji = "🌙"
            elif art_key == "partly":
                emoji = "☁️"
        rain = probs[idx] if probs[idx] is not None else 0
        strip.append({
            "time": label,
            "temp": round(temps[idx]),
            "rain": rain,
            "icon": emoji,
        })
    return strip


def c_to_f(temp_c):
    """Convert Celsius temperature to Fahrenheit (1 decimal)."""
    return round((temp_c * 9 / 5) + 32, 1)


def build_daily_forecast(data, max_days=7):
    """Extract up to 7-day daily forecast cards from Open-Meteo daily payload."""
    daily = data.get("daily", {})
    dates = daily.get("time", [])
    codes = daily.get("weather_code", [])
    maxs = daily.get("temperature_2m_max", [])
    mins = daily.get("temperature_2m_min", [])
    probs = daily.get("precipitation_probability_max", [])

    cards = []
    for idx in range(min(max_days, len(dates))):
        dt = datetime.fromisoformat(dates[idx])
        day_label = "Today" if idx == 0 else dt.strftime("%a")
        code = codes[idx] if idx < len(codes) else 0
        cond, icon, _ = WEATHER_CODES.get(code, ("Unknown", "❓", "cloud"))
        rain = probs[idx] if idx < len(probs) and probs[idx] is not None else 0
        cards.append({
            "date": dt.strftime("%d %b"),
            "day": day_label,
            "condition": cond,
            "icon": icon,
            "temp_max": round(maxs[idx], 1) if idx < len(maxs) else 0,
            "temp_min": round(mins[idx], 1) if idx < len(mins) else 0,
            "rain_prob": rain,
        })
    return cards


def reverse_geocode(lat, lon):
    """Convert GPS coordinates into (city_name, country) using Radar API with fallback."""
    if radar_client and radar_client.is_radar_configured():
        try:
            city, country = radar_client.radar_reverse_geocode(lat, lon)
            if city and country != "GPS":
                return city, country
        except Exception:
            pass
    try:
        url = (
            f"https://api.bigdatacloud.net/data/reverse-geocode-client"
            f"?latitude={lat}&longitude={lon}&localityLanguage=en"
        )
        data = fetch_json(url, retries=1)
        city = data.get("city") or data.get("locality") or data.get("principalSubdivision")
        country = data.get("countryName", "")
        if city:
            return city, country
    except Exception:
        pass
    return f"{lat:.2f}, {lon:.2f}", "GPS"


def degrees_to_cardinal(deg):
    """Convert meteorological wind direction in degrees to 16-point cardinal compass text."""
    if deg is None:
        return "SW"
    dirs = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    ix = round(float(deg) / (360 / len(dirs))) % len(dirs)
    return dirs[ix]


def fetch_weather_by_coords(name, country, lat, lon):
    """Fetch weather, hourly strip, 5-day forecast, sunrise/sunset, AQI, and UV concurrently."""
    weather_url = (
        f"https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        f"&current=temperature_2m,relative_humidity_2m,apparent_temperature,is_day,weather_code,wind_speed_10m,wind_direction_10m"
        f"&hourly=temperature_2m,precipitation_probability,weather_code,is_day"
        f"&daily=weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,precipitation_probability_max,uv_index_max"
        f"&timezone=auto&forecast_days=7"
    )
    aq_url = (
        f"https://air-quality-api.open-meteo.com/v1/air-quality"
        f"?latitude={lat}&longitude={lon}&current=us_aqi,uv_index"
    )

    def fetch_aq():
        try:
            return fetch_json(aq_url, retries=1)
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_weather = pool.submit(fetch_json, weather_url)
        fut_aq = pool.submit(fetch_aq)
        data = fut_weather.result()
        aq_data = fut_aq.result()

    current = data["current"]
    daily = data["daily"]

    aqi = None
    uv_now = daily.get("uv_index_max", [None])[0]
    if aq_data:
        aqi = aq_data.get("current", {}).get("us_aqi")
        if aq_data.get("current", {}).get("uv_index") is not None:
            uv_now = aq_data["current"]["uv_index"]

    rain_prob = daily["precipitation_probability_max"][0]
    if rain_prob is None:
        rain_prob = 0

    is_day = current.get("is_day")
    if is_day is None:
        sunrises = daily.get("sunrise", [])
        sunsets = daily.get("sunset", [])
        curr_time_str = current.get("time", "")
        if curr_time_str and sunrises and sunsets:
            is_day = 1 if sunrises[0] <= curr_time_str < sunsets[0] else 0
        else:
            now_h = datetime.now().hour
            is_day = 1 if 6 <= now_h < 18 else 0
    else:
        is_day = int(is_day)

    label, icon, art_key = WEATHER_CODES.get(current["weather_code"], ("Unknown", "❓", "cloud"))
    if not is_day:
        if art_key == "sun":
            icon = "🌙"
            art_key = "moon"
        elif art_key == "partly":
            icon = "☁️"
            art_key = "moon_cloud"

    result = {
        "name": name,
        "country": country,
        "lat": lat,
        "lon": lon,
        "temp": current["temperature_2m"],
        "feels_like": current.get("apparent_temperature", current["temperature_2m"]),
        "humidity": current["relative_humidity_2m"],
        "wind": current["wind_speed_10m"],
        "wind_dir": current.get("wind_direction_10m", 240),
        "wind_cardinal": degrees_to_cardinal(current.get("wind_direction_10m", 240)),
        "condition": label,
        "icon": icon,
        "art_key": art_key,
        "is_day": is_day,
        "rain_prob": rain_prob,
        "aqi": aqi,
        "uv": round(uv_now, 1) if uv_now is not None else None,
        "sunrise": format_time(daily["sunrise"][0]),
        "sunset": format_time(daily["sunset"][0]),
        "hourly": build_hourly_strip(data),
        "daily": build_daily_forecast(data),
    }
    result = adjust_weather_day_night(result)
    save_cache(name, result)
    if db:
        try:
            db.record_search(
                city_name=name,
                country=country,
                lat=lat,
                lon=lon,
                temp_c=result.get("temp"),
                condition=result.get("condition"),
                aqi=result.get("aqi")
            )
        except Exception:
            pass
    return result


_GEO_SEARCH_CACHE = {}
_GEO_SEARCH_LOCK = threading.Lock()


POPULAR_CITIES = [
    {"name": "Patna", "country": "India", "admin1": "Bihar", "country_code": "IN", "lat": 25.5941, "lon": 85.1376},
    {"name": "Patiala", "country": "India", "admin1": "Punjab", "country_code": "IN", "lat": 30.3398, "lon": 76.3869},
    {"name": "Pathankot", "country": "India", "admin1": "Punjab", "country_code": "IN", "lat": 32.2689, "lon": 75.6496},
    {"name": "Patan", "country": "India", "admin1": "Gujarat", "country_code": "IN", "lat": 23.8493, "lon": 72.1266},
    {"name": "Sitamarhi", "country": "India", "admin1": "Bihar", "country_code": "IN", "lat": 26.5942, "lon": 85.4893},
    {"name": "Muzaffarpur", "country": "India", "admin1": "Bihar", "country_code": "IN", "lat": 26.1209, "lon": 85.3647},
    {"name": "Gaya", "country": "India", "admin1": "Bihar", "country_code": "IN", "lat": 24.7955, "lon": 85.0002},
    {"name": "Bhagalpur", "country": "India", "admin1": "Bihar", "country_code": "IN", "lat": 25.2425, "lon": 86.9842},
    {"name": "Darbhanga", "country": "India", "admin1": "Bihar", "country_code": "IN", "lat": 26.1542, "lon": 85.8918},
    {"name": "Pune", "country": "India", "admin1": "Maharashtra", "country_code": "IN", "lat": 18.5204, "lon": 73.8567},
    {"name": "Mumbai", "country": "India", "admin1": "Maharashtra", "country_code": "IN", "lat": 19.0760, "lon": 72.8777},
    {"name": "Nagpur", "country": "India", "admin1": "Maharashtra", "country_code": "IN", "lat": 21.1458, "lon": 79.0882},
    {"name": "Nashik", "country": "India", "admin1": "Maharashtra", "country_code": "IN", "lat": 19.9975, "lon": 73.7898},
    {"name": "Delhi", "country": "India", "admin1": "Delhi", "country_code": "IN", "lat": 28.6139, "lon": 77.2090},
    {"name": "New Delhi", "country": "India", "admin1": "Delhi", "country_code": "IN", "lat": 28.6139, "lon": 77.2090},
    {"name": "Bengaluru", "country": "India", "admin1": "Karnataka", "country_code": "IN", "lat": 12.9716, "lon": 77.5946},
    {"name": "Kolkata", "country": "India", "admin1": "West Bengal", "country_code": "IN", "lat": 22.5726, "lon": 88.3639},
    {"name": "Chennai", "country": "India", "admin1": "Tamil Nadu", "country_code": "IN", "lat": 13.0827, "lon": 80.2707},
    {"name": "Hyderabad", "country": "India", "admin1": "Telangana", "country_code": "IN", "lat": 17.3850, "lon": 78.4867},
    {"name": "Ahmedabad", "country": "India", "admin1": "Gujarat", "country_code": "IN", "lat": 23.0225, "lon": 72.5714},
    {"name": "Surat", "country": "India", "admin1": "Gujarat", "country_code": "IN", "lat": 21.1702, "lon": 72.8311},
    {"name": "Jaipur", "country": "India", "admin1": "Rajasthan", "country_code": "IN", "lat": 26.9124, "lon": 75.7873},
    {"name": "Lucknow", "country": "India", "admin1": "Uttar Pradesh", "country_code": "IN", "lat": 26.8467, "lon": 80.9462},
    {"name": "Kanpur", "country": "India", "admin1": "Uttar Pradesh", "country_code": "IN", "lat": 26.4499, "lon": 80.3319},
    {"name": "Varanasi", "country": "India", "admin1": "Uttar Pradesh", "country_code": "IN", "lat": 25.3176, "lon": 82.9739},
    {"name": "Agra", "country": "India", "admin1": "Uttar Pradesh", "country_code": "IN", "lat": 27.1767, "lon": 78.0081},
    {"name": "Bhopal", "country": "India", "admin1": "Madhya Pradesh", "country_code": "IN", "lat": 23.2599, "lon": 77.4126},
    {"name": "Indore", "country": "India", "admin1": "Madhya Pradesh", "country_code": "IN", "lat": 22.7196, "lon": 75.8577},
    {"name": "Chandigarh", "country": "India", "admin1": "Chandigarh", "country_code": "IN", "lat": 30.7333, "lon": 76.7794},
    {"name": "Ranchi", "country": "India", "admin1": "Jharkhand", "country_code": "IN", "lat": 23.3441, "lon": 85.3096},
    {"name": "Raipur", "country": "India", "admin1": "Chhattisgarh", "country_code": "IN", "lat": 21.2514, "lon": 81.6296},
    {"name": "Bhubaneswar", "country": "India", "admin1": "Odisha", "country_code": "IN", "lat": 20.2961, "lon": 85.8245},
    {"name": "Dehradun", "country": "India", "admin1": "Uttarakhand", "country_code": "IN", "lat": 30.3165, "lon": 78.0322},
    {"name": "Shimla", "country": "India", "admin1": "Himachal Pradesh", "country_code": "IN", "lat": 31.1048, "lon": 77.1734},
    {"name": "Srinagar", "country": "India", "admin1": "Jammu & Kashmir", "country_code": "IN", "lat": 34.0837, "lon": 74.7973},
    {"name": "Guwahati", "country": "India", "admin1": "Assam", "country_code": "IN", "lat": 26.1445, "lon": 91.7362},
    {"name": "London", "country": "United Kingdom", "admin1": "England", "country_code": "GB", "lat": 51.5074, "lon": -0.1278},
    {"name": "Tokyo", "country": "Japan", "admin1": "Tokyo", "country_code": "JP", "lat": 35.6762, "lon": 139.6503},
    {"name": "New York", "country": "United States", "admin1": "New York", "country_code": "US", "lat": 40.7128, "lon": -74.0060},
    {"name": "Dubai", "country": "United Arab Emirates", "admin1": "Dubai", "country_code": "AE", "lat": 25.2048, "lon": 55.2708},
    {"name": "Paris", "country": "France", "admin1": "Île-de-France", "country_code": "FR", "lat": 48.8566, "lon": 2.3522},
    {"name": "Singapore", "country": "Singapore", "admin1": "Central", "country_code": "SG", "lat": 1.3521, "lon": 103.8198},
]


def search_city_suggestions(query, count=6):
    """Search matching cities for auto-complete suggestions with Radar API & fast local dictionary."""
    if not query or len(query.strip()) < 2:
        return []
    if radar_client and radar_client.is_radar_configured():
        try:
            r_suggestions = radar_client.radar_autocomplete(query, count)
            if r_suggestions:
                return r_suggestions
        except Exception:
            pass
    q = query.strip().lower()
    with _GEO_SEARCH_LOCK:
        if q in _GEO_SEARCH_CACHE:
            return list(_GEO_SEARCH_CACHE[q])

    results_map = {}
    starts_matches = []
    contains_matches = []

    # 1. Search POPULAR_CITIES + disk cache (.weather_cache.json)
    disk_cities = []
    try:
        with CACHE_LOCK:
            if os.path.exists(CACHE_FILE):
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
                    cdata = json.load(f)
                    for _, val in cdata.items():
                        if isinstance(val, dict) and "name" in val:
                            disk_cities.append({
                                "name": val["name"],
                                "country": val.get("country", "India"),
                                "admin1": val.get("admin1", ""),
                                "country_code": val.get("country_code", "IN"),
                                "lat": val.get("lat", 0.0),
                                "lon": val.get("lon", 0.0),
                            })
    except Exception:
        pass

    for c in POPULAR_CITIES + disk_cities:
        c_name = c["name"].lower()
        if c_name not in results_map:
            admin1 = c.get("admin1", "")
            country_name = c.get("country", "")
            parts = [c["name"]]
            if admin1:
                parts.append(admin1)
            if country_name:
                parts.append(country_name)
            item = {
                "name": c["name"],
                "country": country_name,
                "admin1": admin1,
                "country_code": c.get("country_code", "IN").upper(),
                "lat": round(c.get("lat", 0.0), 4),
                "lon": round(c.get("lon", 0.0), 4),
                "display": ", ".join(parts),
            }
            if c_name.startswith(q):
                starts_matches.append(item)
                results_map[c_name] = item
            elif q in c_name or q in country_name.lower() or (admin1 and q in admin1.lower()):
                contains_matches.append(item)
                results_map[c_name] = item

    local_results = starts_matches + contains_matches

    # 2. Query Open-Meteo Geocoding if network is reachable and merge (short timeout so autocomplete stays snappy)
    online_results = []
    try:
        encoded = urllib.parse.quote(query.strip())
        url = f"https://geocoding-api.open-meteo.com/v1/search?name={encoded}&count={count}&language=en&format=json"
        data = fetch_json(url, retries=0, timeout=2.0)
        results = data.get("results", [])
        for r in results:
            r_name = r.get("name", "")
            if r_name.lower() not in results_map:
                admin1 = r.get("admin1", "")
                country_name = r.get("country", "")
                parts = [r_name]
                if admin1:
                    parts.append(admin1)
                if country_name:
                    parts.append(country_name)
                item = {
                    "name": r_name,
                    "country": country_name,
                    "admin1": admin1,
                    "country_code": r.get("country_code", "").upper(),
                    "lat": round(r.get("latitude", 0.0), 4),
                    "lon": round(r.get("longitude", 0.0), 4),
                    "display": ", ".join(parts),
                }
                online_results.append(item)
                results_map[r_name.lower()] = item
    except Exception:
        pass

    final_suggestions = (local_results + online_results)[:count]

    with _GEO_SEARCH_LOCK:
        if len(_GEO_SEARCH_CACHE) > 300:
            _GEO_SEARCH_CACHE.clear()
        _GEO_SEARCH_CACHE[q] = final_suggestions
    return final_suggestions


def fetch_city_weather(city):
    """Geocode city name and fetch weather with single-flight request coalescing, in-memory cache & offline fallback."""
    if not city or not city.strip():
        return None
    k = city.strip().lower()

    # 1. Fast in-memory cache hit (serves in <0.05ms)
    mem_hit = get_mem_weather(k)
    if mem_hit:
        return mem_hit

    # 2. Request coalescing: If multiple concurrent users request the same city at once,
    # only one thread initiates the network call; all others wait on the single flight event.
    flight = None
    is_leader = False
    with _IN_FLIGHT_LOCK:
        if k in _IN_FLIGHT_CALLS:
            flight = _IN_FLIGHT_CALLS[k]
        else:
            flight = _InFlightCall()
            _IN_FLIGHT_CALLS[k] = flight
            is_leader = True

    if not is_leader:
        flight.event.wait(timeout=15)
        if flight.exc:
            cached = load_cache(city)
            if cached:
                cached["from_cache"] = True
                return cached
            raise flight.exc
        return dict(flight.result) if flight.result else None

    # Leader thread performs the geocoding and forecast fetch
    try:
        clean_query = city.strip()
        encoded_city = urllib.parse.quote(clean_query)
        geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={encoded_city}&count=1"
        geo_data = fetch_json(geo_url)
        if not geo_data.get("results") and "," in clean_query:
            primary_city = clean_query.split(",")[0].strip()
            if primary_city:
                geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(primary_city)}&count=1"
                geo_data = fetch_json(geo_url)
        if not geo_data.get("results"):
            flight.result = None
            return None
        place = geo_data["results"][0]
        res = fetch_weather_by_coords(
            place["name"], place.get("country", ""), place["latitude"], place["longitude"]
        )
        set_mem_weather(k, res)
        save_cache(city, res)
        flight.result = res
        return res
    except Exception as exc:
        flight.exc = exc
        cached = load_cache(city)
        if cached:
            cached["from_cache"] = True
            # Backfill lat/lon if cached from an older version
            if "lat" not in cached or "lon" not in cached:
                fb_coords = {
                    "pune": (18.5204, 73.8567),
                    "mumbai": (19.0760, 72.8777),
                    "delhi": (28.6139, 77.2090),
                    "london": (51.5074, -0.1278),
                    "tokyo": (35.6762, 139.6503),
                }
                c_lat, c_lon = fb_coords.get(k, (18.5204, 73.8567))
                cached.setdefault("lat", c_lat)
                cached.setdefault("lon", c_lon)
            cached.setdefault("wind_dir", 240)
            cached.setdefault("wind_cardinal", "WSW")
            flight.result = cached
            return cached
        raise
    finally:
        with _IN_FLIGHT_LOCK:
            flight.event.set()
            _IN_FLIGHT_CALLS.pop(k, None)


def fetch_multiple_cities(city_names):
    """Fetch weather for multiple cities in parallel, preserving order."""
    results = []
    missing = []

    def safe_fetch(name):
        try:
            return name, fetch_city_weather(name), None
        except NoInternetError as err:
            return name, None, err

    with ThreadPoolExecutor(max_workers=min(5, max(1, len(city_names)))) as pool:
        outcomes = list(pool.map(safe_fetch, city_names))

    for name, info, err in outcomes:
        if err is not None:
            raise err
        if info is None:
            missing.append(name)
        else:
            results.append(info)
    return results, missing


def get_umbrella_and_alerts(w, color=True, lang="en"):
    """Return umbrella suggestion and weather alerts with symbols in 6 languages."""
    lang = (lang or "en").lower()
    cond_lower = w["condition"].lower()
    is_rainy = any(word in cond_lower for word in ("rain", "drizzle", "shower", "thunderstorm"))

    def wrap(ansi, text):
        return f"{ansi}{text}{RESET}" if color else text

    t_map = {
        "hi": {
            "rain": f"☔ छाता अवश्य साथ रखें! ({w['condition']}, {w['rain_prob']}% बारिश)",
            "chance": f"🌂 छोटा छाता पास रखें ({w['rain_prob']}% बारिश की संभावना)",
            "none": "😎 आज छाते की जरूरत नहीं है",
            "storm": f"⛈️  तूफान अलर्ट: {w['condition']} — घर के अंदर सुरक्षित रहें",
            "heat": f"🔥 भीषण गर्मी: {w['temp']}°C — खूब पानी पिएं और धूप से बचें",
            "cold": f"❄️  शीतलहर: {w['temp']}°C — गर्म कपड़े और जैकेट पहनें",
            "wind": f"💨 तेज हवा अलर्ट: हवा की रफ्तार ({w['wind']} km/h)",
            "humidity": f"💧 उमस अलर्ट: अत्यधिक नमी ({w['humidity']}%)",
            "fog": "🌫️  कोहरा अलर्ट: कम दृश्यता — वाहन सावधानी से चलाएं",
            "aqi": f"😷 वायु प्रदूषण: खराब हवा ({w.get('aqi')}) — बाहर N95 मास्क पहनें",
            "uv": f"🕶️  तेज UV अलर्ट: अत्यधिक पराबैंगनी ({w.get('uv')}) — सनस्क्रीन लगाएं",
        },
        "mr": {
            "rain": f"☔ छत्री नक्की सोबत ठेवा! ({w['condition']}, {w['rain_prob']}% पाऊस)",
            "chance": f"🌂 लहान छत्री जवळ ठेवा ({w['rain_prob']}% पावसाची शक्यता)",
            "none": "😎 आज छत्रीची गरज नाही",
            "storm": f"⛈️  वादळ अलर्ट: {w['condition']} — घरातच सुरक्षित राहा",
            "heat": f"🔥 उष्णतेची लाट: {w['temp']}°C — भरपूर पाणी प्या आणि उन्हापासून सावध राहा",
            "cold": f"❄️  थंडीची लाट: {w['temp']}°C — उबदार कपडे वापरा",
            "wind": f"💨 वेगवान वारे अलर्ट: वाऱ्याचा वेग ({w['wind']} km/h)",
            "humidity": f"💧 दमट हवामान अलर्ट: जास्त आर्द्रता ({w['humidity']}%)",
            "fog": "🌫️  धुके अलर्ट: कमी दृश्यमानता — वाहने सावकाश चालवा",
            "aqi": f"😷 हवा प्रदूषण: अस्वच्छ हवा ({w.get('aqi')}) — मास्क वापरा",
            "uv": f"🕶️  तीव्र UV किरणे: ({w.get('uv')}) — सनस्क्रीन वापरा",
        },
        "es": {
            "rain": f"☔ ¡Lleva un paraguas! ({w['condition']}, {w['rain_prob']}% de lluvia)",
            "chance": f"🌂 Ten a mano un paraguas pequeño ({w['rain_prob']}% prob. lluvia)",
            "none": "😎 No necesitas paraguas hoy",
            "storm": f"⛈️  ALERTA DE TORMENTA: {w['condition']} — quédate a resguardo",
            "heat": f"🔥 ALERTA DE CALOR: {w['temp']}°C — mantente hidratado y evita el sol directo",
            "cold": f"❄️  ALERTA DE FRÍO: {w['temp']}°C — viste ropa de abrigo",
            "wind": f"💨 ALERTA DE VIENTO: Vientos fuertes ({w['wind']} km/h)",
            "humidity": f"💧 ALERTA DE HUMEDAD: Alta humedad ({w['humidity']}%)",
            "fog": "🌫️  ALERTA DE NIEBLA: Poca visibilidad — conduce con precaución",
            "aqi": f"😷 ALERTA DE AIRE: Aire no saludable ({w.get('aqi')}) — usa mascarilla",
            "uv": f"🕶️  ALERTA UV: Radiación UV alta ({w.get('uv')}) — usa protector solar",
        },
        "bn": {
            "rain": f"☔ ছাতা সাথে রাখুন! ({w['condition']}, {w['rain_prob']}% বৃষ্টি)",
            "chance": f"🌂 ছোট ছাতা সাথে রাখুন ({w['rain_prob']}% বৃষ্টির সম্ভাবনা)",
            "none": "😎 আজ ছাতার প্রয়োজন নেই",
            "storm": f"⛈️  ঝড় সতর্কতা: {w['condition']} — ঘরে নিরাপদে থাকুন",
            "heat": f"🔥 তীব্র গরম: {w['temp']}°C — প্রচুর জল পান করুন",
            "cold": f"❄️  শীত সতর্কতা: {w['temp']}°C — গরম পোশাক পরুন",
            "wind": f"💨 তীব্র বাতাস: বাতাসের গতিবেগ ({w['wind']} km/h)",
            "humidity": f"💧 উচ্চ আর্দ্রতা: আর্দ্রতা ({w['humidity']}%)",
            "fog": "🌫️  কুয়াশা সতর্কতা: ধীর গতিতে সাবধানে গাড়ি চালান",
            "aqi": f"😷 বায়ু দূষণ: অস্বাস্থ্যকর বাতাস ({w.get('aqi')}) — মাস্ক পরুন",
            "uv": f"🕶️  তীব্র UV সূচক: ({w.get('uv')}) — সানস্ক্রিন ব্যবহার করুন",
        },
        "gu": {
            "rain": f"☔ છત્રી સાથે રાખો! ({w['condition']}, {w['rain_prob']}% વરસાદ)",
            "chance": f"🌂 નાની છત્રી સાથે રાખવી સારી ({w['rain_prob']}% વરસાદની શક્યતા)",
            "none": "😎 આજે છત્રીની જરૂર નથી",
            "storm": f"⛈️  વાવાઝોડું એલર્ટ: {w['condition']} — ઘરમાં સુરક્ષિત રહો",
            "heat": f"🔥 ભારે ગરમી: {w['temp']}°C — પુષ્કળ પાણી પીવો",
            "cold": f"❄️  ઠંડીનું મોજું: {w['temp']}°C — ગરમ કપડાં પહેરો",
            "wind": f"💨 તેજ પવન એલર્ટ: પવનની ઝડપ ({w['wind']} km/h)",
            "humidity": f"💧 વધુ પડતો ભેજ: ભેજ ({w['humidity']}%)",
            "fog": "🌫️  ધુમ્મસ એલર્ટ: વાહન સાવચેતીથી ચલાવો",
            "aqi": f"😷 વાયુ પ્રદૂષણ: ખરાબ હવા ({w.get('aqi')}) — માસ્ક પહેરો",
            "uv": f"🕶️  તીવ્ર UV કિરણો: ({w.get('uv')}) — સનસ્ક્રીન વાપરો",
        },
    }

    t = t_map.get(lang, {
        "rain": f"☔ Carry an umbrella! ({w['condition']}, {w['rain_prob']}% rain)",
        "chance": f"🌂 Keep a small umbrella handy ({w['rain_prob']}% rain)",
        "none": "😎 No umbrella needed today",
        "storm": f"⛈️  STORM ALERT: {w['condition']} — stay safe indoors",
        "heat": f"🔥 HEAT ALERT: {w['temp']}°C — stay hydrated & avoid direct sun",
        "cold": f"❄️  COLD ALERT: {w['temp']}°C — wear warm layers",
        "wind": f"💨 WIND ALERT: Strong winds ({w['wind']} km/h)",
        "humidity": f"💧 HUMIDITY ALERT: High humidity ({w['humidity']}%)",
        "fog": "🌫️  VISIBILITY ALERT: Foggy — drive carefully",
        "aqi": f"😷 AQI ALERT: Unhealthy air ({w.get('aqi')}) — wear a mask outdoors",
        "uv": f"🕶️  UV ALERT: High UV ({w.get('uv')}) — use sunscreen/hat",
    })

    if is_rainy or w["rain_prob"] >= 50:
        umbrella = wrap(BLUE, t["rain"])
    elif w["rain_prob"] >= 25:
        umbrella = wrap(CYAN, t["chance"])
    else:
        umbrella = wrap(GREEN, t["none"])

    alerts = []
    if "thunderstorm" in cond_lower or "heavy" in cond_lower:
        alerts.append(wrap(RED, t["storm"]))
    if w["temp"] >= 35:
        alerts.append(wrap(RED, t["heat"]))
    elif w["temp"] <= 10:
        alerts.append(wrap(CYAN, t["cold"]))
    if w["wind"] >= 35:
        alerts.append(wrap(YELLOW, t["wind"]))
    if w["humidity"] >= 85:
        alerts.append(wrap(BLUE, t["humidity"]))
    if "fog" in cond_lower:
        alerts.append(wrap(YELLOW, t["fog"]))
    if w.get("aqi") is not None and w["aqi"] > 150:
        alerts.append(wrap(RED, t["aqi"]))
    if w.get("uv") is not None and w["uv"] >= 8:
        alerts.append(wrap(YELLOW, t["uv"]))

    return umbrella, alerts


def get_travel_packing_advice(w, color=True, lang="en"):
    """Generate smart travel packing checklist in 6 languages based on current & 5-day forecast."""
    lang = (lang or "en").lower()
    def wrap(ansi, text):
        return f"{ansi}{text}{RESET}" if color else text

    daily = w.get("daily", [])
    if daily:
        max_temp = max(d.get("temp_max", w["temp"]) for d in daily)
        min_temp = min(d.get("temp_min", w["temp"]) for d in daily)
        max_rain = max(d.get("rain_prob", w["rain_prob"]) for d in daily)
    else:
        max_temp = w.get("temp", 25)
        min_temp = w.get("temp", 25)
        max_rain = w.get("rain_prob", 0)

    cond_lower = w.get("condition", "").lower()
    is_rainy = max_rain >= 50 or any(word in cond_lower for word in ("rain", "drizzle", "shower", "thunderstorm"))

    # Localized verdicts
    if lang == "hi":
        if is_rainy:
            verdict = wrap(BLUE, f"🌧️ बारिश का मौसम (बारिश की संभावना {max_rain}% तक) — वाटरप्रूफ सामान और छाता साथ रखें!")
        elif min_temp <= 12:
            verdict = wrap(CYAN, f"❄️ ठंड का मौसम ({min_temp}°C से {max_temp}°C) — गर्म कपड़े, जैकेट और थर्मल इनर पैक करें!")
        elif max_temp >= 33:
            verdict = wrap(YELLOW, f"☀️ गर्म व धूप वाला मौसम ({max_temp}°C तक) — हल्के सूती कपड़े और सनग्लास पैक करें!")
        else:
            verdict = wrap(GREEN, f"✨ सुहावना मौसम ({min_temp}°C से {max_temp}°C) — सामान्य आरामदायक कपड़े उत्तम रहेंगे!")
    elif lang == "mr":
        if is_rainy:
            verdict = wrap(BLUE, f"🌧️ पावसाळी हवामान (पावसाची शक्यता {max_rain}% पर्यंत) — वॉटरप्रूफ बॅग आणि छत्री सोबत ठेवा!")
        elif min_temp <= 12:
            verdict = wrap(CYAN, f"❄️ थंड हवामान ({min_temp}°C ते {max_temp}°C) — उबदार जॅकेट आणि थर्मल कपडे पॅक करा!")
        elif max_temp >= 33:
            verdict = wrap(YELLOW, f"☀️ उष्ण व कोरडे हवामान ({max_temp}°C पर्यंत) — हलके सुती कपडे आणि सनस्क्रीन ठेवा!")
        else:
            verdict = wrap(GREEN, f"✨ आल्हाददायक हवामान ({min_temp}°C ते {max_temp}°C) — प्रवास अतिशय सोयीस्कर राहील!")
    elif lang == "es":
        if is_rainy:
            verdict = wrap(BLUE, f"🌧️ Viaje Lluvioso (Riesgo de lluvia hasta {max_rain}%) — ¡Empaca impermeable y paraguas!")
        elif min_temp <= 12:
            verdict = wrap(CYAN, f"❄️ Viaje Frío ({min_temp}°C a {max_temp}°C) — ¡Empaca abrigo térmico y capas cálidas!")
        elif max_temp >= 33:
            verdict = wrap(YELLOW, f"☀️ Clima Cálido y Soleado (Hasta {max_temp}°C) — ¡Ropa ligera de algodón y protección solar!")
        else:
            verdict = wrap(GREEN, f"✨ Clima Agradable ({min_temp}°C a {max_temp}°C) — ¡Condiciones ideales para viajar!")
    elif lang == "bn":
        if is_rainy:
            verdict = wrap(BLUE, f"🌧️ বৃষ্টির আবহাওয়া (বৃষ্টির সম্ভাবনা {max_rain}% পর্যন্ত) — ওয়াটারপ্রুফ পোশাক ও ছাতা সাথে রাখুন!")
        elif min_temp <= 12:
            verdict = wrap(CYAN, f"❄️ শীতকালীন গন্তব্য ({min_temp}°C থেকে {max_temp}°C) — গরম পোশাক ও জ্যাকেট প্যাক করুন!")
        elif max_temp >= 33:
            verdict = wrap(YELLOW, f"☀️ গরম ও রৌদ্রোজ্জ্বল আবহাওয়া ({max_temp}°C পর্যন্ত) — সুতির পোশাক ও সানগ্লাস নিন!")
        else:
            verdict = wrap(GREEN, f"✨ মনোরম আবহাওয়া ({min_temp}°C থেকে {max_temp}°C) — সাধারণ পোশাকেই ভ্রমণ উপভোগ্য হবে!")
    elif lang == "gu":
        if is_rainy:
            verdict = wrap(BLUE, f"🌧️ વરસાદી વાતાવરણ (વરસાદની શક્યતા {max_rain}% સુધી) — વોટરપ્રૂફ સામાન અને છત્રી સાથે રાખો!")
        elif min_temp <= 12:
            verdict = wrap(CYAN, f"❄️ ઠંડું વાતાવરણ ({min_temp}°C થી {max_temp}°C) — ગરમ જેકેટ અને થર્મલ ઇનર પેક કરો!")
        elif max_temp >= 33:
            verdict = wrap(YELLOW, f"☀️ ગરમ અને તડકાવાળું હવામાન ({max_temp}°C સુધી) — સુતરાઉ કપડાં અને સનગ્લાસ રાખો!")
        else:
            verdict = wrap(GREEN, f"✨ ખુશનુમા વાતાવરણ ({min_temp}°C થી {max_temp}°C) — સામાન્ય આરામદાયક કપડાં શ્રેષ્ઠ રહેશે!")
    else:
        if is_rainy:
            verdict = wrap(BLUE, f"🌧️ Rainy Trip Ahead (Rain chance up to {max_rain}%) — Pack waterproof gear!")
        elif min_temp <= 12:
            verdict = wrap(CYAN, f"❄️ Chilly Destination ({min_temp}°C to {max_temp}°C) — Pack warm layers & jackets!")
        elif max_temp >= 33:
            verdict = wrap(YELLOW, f"☀️ Hot & Sunny Destination (Up to {max_temp}°C) — Pack light cottons & sun protection!")
        else:
            verdict = wrap(GREEN, f"✨ Pleasant Weather Destination ({min_temp}°C to {max_temp}°C) — Standard packing is great!")

    categories = []

    # Category titles
    c_titles = {
        "hi": ("☔ बारिश व मौसम सुरक्षा", "👕 कपड़े व लेयरिंग", "🕶️ धूप, त्वचा व स्वास्थ्य", "👟 फुटवियर व जरूरी सामान"),
        "mr": ("☔ पाऊस व हवामान संरक्षण", "👕 कपडे व लेअरिंग", "🕶️ ऊन, त्वचा व आरोग्य", "👟 पादत्राणे व आवश्यक वस्तू"),
        "es": ("☔ Protección contra la Lluvia", "👕 Ropa y Capas", "🕶️ Protección Solar y Salud", "👟 Calzado y Esenciales"),
        "bn": ("☔ বৃষ্টি ও আবহাওয়া সুরক্ষা", "👕 পোশাক ও লেয়ারিং", "🕶️ রোদ, ত্বক ও স্বাস্থ্য", "👟 জুতো ও প্রয়োজনীয় সরঞ্জাম"),
        "gu": ("☔ વરસાદ અને હવામાન સુરક્ષા", "👕 કપડાં અને લેયરિંગ", "🕶️ તડકો, ત્વચા અને આરોગ્ય", "👟 પગરખાં અને જરૂરી સામાન"),
        "en": ("☔ Rain & Weather Gear", "👕 Clothing & Layering", "🕶️ Sun, Skin & Health Care", "👟 Footwear & Essentials"),
    }
    t_rain, t_cloth, t_health, t_foot = c_titles.get(lang, c_titles["en"])

    # 1. Rain Items
    rain_items = []
    if max_rain >= 60 or is_rainy:
        if lang == "hi":
            rain_items = ["मजबूत कॉम्पैक्ट छाता (हवा प्रतिरोधी)", "हल्का वाटरप्रूफ रेनकोट या पोंचो", "बैग और लगेज के लिए वाटरप्रूफ कवर", "वाटरप्रूफ जूते या जल्दी सूखने वाले सैंडल"]
        elif lang == "mr":
            rain_items = ["मजबूत लहान छत्री (वाऱ्याला तोंड देणारी)", "हलका वॉटरप्रूफ रेनकोट किंवा पॉन्चो", "बॅग व सामानासाठी वॉटरप्रूफ कव्हर", "वॉटरप्रूफ बूट किंवा सँडल"]
        elif lang == "es":
            rain_items = ["Paraguas compacto y resistente al viento", "Chubasquero o poncho impermeable ligero", "Funda impermeable para mochila o maleta", "Calzado impermeable o de secado rápido"]
        elif lang == "bn":
            rain_items = ["শক্ত কমপ্যাক্ট ছাতা (বাতাস প্রতিরোধী)", "হালকা ওয়াটারপ্রুফ রেইনকোট বা পনচো", "ব্যাগের ওয়াটারপ্রুফ রেইন কভার", "ওয়াটারপ্রুফ জুতো বা স্যান্ডেল"]
        elif lang == "gu":
            rain_items = ["મજબૂત કોમ્પેક્ટ છત્રી (પવન પ્રતિરોધી)", "હળવો વોટરપ્રૂફ રેઈનકોટ કે પોંચો", "બેગ અને સામાન માટે વોટરપ્રૂફ કવર", "વોટરપ્રૂફ બૂટ કે સેન્ડલ"]
        else:
            rain_items = ["Sturdy compact umbrella (wind-resistant)", "Lightweight waterproof rain jacket or poncho", "Waterproof rain cover for backpack & luggage", "Water-resistant shoes or quick-dry footwear"]
    elif max_rain >= 30:
        if lang == "hi":
            rain_items = ["छोटा फोल्डेबल छाता", "फोन और जरूरी कागजात के लिए वाटरप्रूफ पाउच"]
        elif lang == "mr":
            rain_items = ["लहान फोल्डिंग छत्री", "मोबाईल व कागदपत्रांसाठी वॉटरप्रूफ पाऊच"]
        elif lang == "es":
            rain_items = ["Paraguas plegable de bolsillo", "Bolsa impermeable para móvil y documentos"]
        elif lang == "bn":
            rain_items = ["ছোট ভাঁজযোগ্য ছাতা", "ফোন ও নথিপত্রের জন্য ওয়াটারপ্রুফ জিপ পাউচ"]
        elif lang == "gu":
            rain_items = ["નાની ફોલ્ડિંગ છત્રી", "મોબાઈલ અને દસ્તાવેજો માટે વોટરપ્રૂફ પાઉચ"]
        else:
            rain_items = ["Pocket umbrella / small foldable umbrella", "Waterproof pouch / zip-lock for phone and passport"]
    else:
        if lang == "hi":
            rain_items = ["बारिश की संभावना कम है (<30%) — छाता रखना वैकल्पिक है"]
        elif lang == "mr":
            rain_items = ["पावसाची शक्यता कमी आहे (<30%) — छत्री सोबत ठेवणे ऐच्छिक आहे"]
        elif lang == "es":
            rain_items = ["Baja probabilidad de lluvia (<30%) — paraguas opcional"]
        elif lang == "bn":
            rain_items = ["বৃষ্টির সম্ভাবনা কম (<30%) — ছাতা রাখা ঐচ্ছিক"]
        elif lang == "gu":
            rain_items = ["વરસાદની શક્યતા ઓછી છે (<30%) — છત્રી રાખવી વૈકલ્પિક છે"]
        else:
            rain_items = ["Rain chance is low (<30%) — rain gear is optional"]
    categories.append({"title": t_rain, "items": rain_items})

    # 2. Clothing Items
    cloth_items = []
    if max_temp >= 30:
        if lang == "hi":
            cloth_items = ["हल्की सूती टी-शर्ट और कुर्ते", "आरामदायक कॉटन पैंट / शॉर्ट्स"]
        elif lang == "mr":
            cloth_items = ["हलके सुती टी-शर्ट आणि कुर्ते", "आरामदायी कॉटन पँट्स / शॉर्ट्स"]
        elif lang == "es":
            cloth_items = ["Camisetas y camisas ligeras de algodón o lino", "Pantalones cortos o holgados transpirables"]
        elif lang == "bn":
            cloth_items = ["হালকা সুতির টি-শার্ট ও কুর্তা", "আরামদায়ক সুতির প্যান্ট / শর্টস"]
        elif lang == "gu":
            cloth_items = ["હળવા સુતરાઉ ટી-શર્ટ અને કુર્તા", "આરામદાયક કોટન પેન્ટ / શોર્ટ્સ"]
        else:
            cloth_items = ["Light, breathable cotton or linen t-shirts & shirts", "Comfortable shorts / loose-fit pants"]
    elif max_temp >= 20:
        cloth_items = ["Casual t-shirts, jeans & trousers"] if lang == "en" else ["सामान्य कैजुअल कपड़े (जींस, टी-शर्ट)"]

    if min_temp <= 8:
        if lang == "hi":
            cloth_items.extend(["भारी विंटर जैकेट / डाउन कोट और थर्मल इनर", "ऊनी टोपी (बीनी), मफलर और गर्म दस्ताने", "मोटे ऊनी मोज़े"])
        elif lang == "mr":
            cloth_items.extend(["उबदार विंटर जॅकेट आणि थर्मल इनर", "लोकरीची टोपी, मफलर आणि हातमोजे", "जाड लोकरीचे मोजे"])
        elif lang == "es":
            cloth_items.extend(["Abrigo grueso de invierno y ropa interior térmica", "Gorro de lana, bufanda y guantes térmicos", "Calcetines gruesos de lana"])
        elif lang == "bn":
            cloth_items.extend(["ভারী উইন্টার জ্যাকেট ও থার্মাল ইনার", "উলের টুপি, মাফলার ও গরম দস্তানা", "ভারী উলের মোজা"])
        elif lang == "gu":
            cloth_items.extend(["ભારે વિન્ટર જેકેટ અને થર્મલ ઇનર", "ઊનની ટોપી, મફલર અને ગરમ મોજાં", "જાડા ઊનના મોજાં"])
        else:
            cloth_items.extend(["Heavy winter jacket / down coat & thermal inners", "Woolen cap (beanie), scarf & warm gloves", "Thick woolen socks"])
    elif min_temp <= 16:
        if lang == "hi":
            cloth_items.append("मीडियम फ्लीस जैकेट, हुडी या स्वेटर (सुबह-शाम के लिए)")
        elif lang == "mr":
            cloth_items.append("मध्यम जॅकेट, हुडी किंवा स्वेटर (सकाळ-संध्याकाळसाठी)")
        elif lang == "es":
            cloth_items.append("Chaqueta polar media, sudadera o jersey para mañanas/noches frescas")
        elif lang == "bn":
            cloth_items.append("মাঝারি ফ্লিস জ্যাকেট, হুডি বা সোয়েটার (সকাল ও সন্ধ্যার জন্য)")
        elif lang == "gu":
            cloth_items.append("મધ્યમ જેકેટ, હૂડી કે સ્વેટર (સવાર-સાંજ માટે)")
        else:
            cloth_items.append("Medium fleece jacket, hoodie, or pullover for cool mornings/nights")
    categories.append({"title": t_cloth, "items": cloth_items})

    # 3. Health & Sun Items
    health_items = []
    uv = w.get("uv")
    if uv is not None and uv >= 5:
        if lang == "hi":
            health_items.extend([f"UV400 धूप का चश्मा (UV इंडेक्स: {uv})", "सनस्क्रीन लोशन (SPF 50+)", "धूप की टोपी / कैप"])
        elif lang == "mr":
            health_items.extend([f"UV400 गॉगल (UV निर्देशांक: {uv})", "सनस्क्रीन लोशन (SPF 50+)", "उन्हापासून बचावासाठी टोपी"])
        elif lang == "es":
            health_items.extend([f"Gafas de sol UV400 (Índice UV: {uv})", "Protector solar amplio espectro (SPF 50+)", "Sombrero para el sol"])
        elif lang == "bn":
            health_items.extend([f"UV400 সানগ্লাস (UV সূচক: {uv})", "সানস্ক্রিন লোশন (SPF 50+)", "রোদ টুপি / ক্যাপ"])
        elif lang == "gu":
            health_items.extend([f"UV400 સનગ્લાસ (UV ઇન્ડેક્સ: {uv})", "સનસ્ક્રીન લોશન (SPF 50+)", "તડકાની ટોપી"])
        else:
            health_items.extend([f"UV400 protective sunglasses (UV Index: {uv})", "Broad-spectrum sunscreen (SPF 50+)", "Sun hat / wide-brim cap"])
    else:
        health_items.append("Sunglasses & daily sunscreen (SPF 30)" if lang == "en" else "धूप का चश्मा व सनस्क्रीन")

    aqi = w.get("aqi")
    if aqi is not None and aqi > 100:
        health_items.append(f"N95 pollution masks (AQI: {aqi})" if lang == "en" else f"N95 मास्क (AQI: {aqi})")
    categories.append({"title": t_health, "items": health_items})

    # 4. Footwear Items
    foot_items = []
    if is_rainy:
        foot_items.extend(["Waterproof footwear & extra socks"] if lang == "en" else ["वाटरप्रूफ ग्रिप वाले जूते व अतिरिक्त मोज़े"])
    else:
        foot_items.extend(["Comfortable walking sneakers"] if lang == "en" else ["आरामदायक वॉकिंग शूज व स्लिप-ऑन"])
    foot_items.append("Power bank & universal adapter" if lang == "en" else "पावर बैंक व फोन चार्जर")
    categories.append({"title": t_foot, "items": foot_items})

    return {
        "verdict": verdict,
        "max_temp": max_temp,
        "min_temp": min_temp,
        "max_rain": max_rain,
        "categories": categories,
    }


def get_farmer_advisory(w, color=True, lang="en"):
    """Generate agricultural & crop advisory (Kisan Salah) in 6 languages."""
    lang = (lang or "en").lower()
    def wrap(ansi, text):
        return f"{ansi}{text}{RESET}" if color else text

    daily = w.get("daily", [])
    if daily:
        max_temp = max(d.get("temp_max", w["temp"]) for d in daily)
        min_temp = min(d.get("temp_min", w["temp"]) for d in daily)
        max_rain = max(d.get("rain_prob", w["rain_prob"]) for d in daily)
        rainy_days = sum(1 for d in daily if d.get("rain_prob", 0) >= 40)
    else:
        max_temp = w.get("temp", 25)
        min_temp = w.get("temp", 25)
        max_rain = w.get("rain_prob", 0)
        rainy_days = 1 if max_rain >= 40 else 0

    temp = w.get("temp", 25)
    humidity = w.get("humidity", 50)
    wind = w.get("wind", 10)

    # 1. Irrigation Advice
    if max_rain >= 55 or rainy_days >= 2:
        irrig_status = "PAUSE"
        if lang == "hi":
            msg = f"⛔ सिंचाई रोकें: आने वाले दिनों में बारिश ({max_rain}%) की संभावना है। खेतों में जलभराव से जड़ सड़न हो सकती है।"
        elif lang == "mr":
            msg = f"⛔ पाणी देणे थांबवा: पुढील दिवसांत पाऊस ({max_rain}%) अपेक्षित आहे. शेतात पाणी साचल्यास मूळ कुजण्याचा धोका असतो."
        elif lang == "es":
            msg = f"⛔ PAUSAR RIEGO: Lluvias pronosticadas ({max_rain}%). Evite encharcamiento para prevenir la pudrición de raíces."
        elif lang == "bn":
            msg = f"⛔ সেচ বন্ধ রাখুন: আগামী দিনগুলোতে বৃষ্টির ({max_rain}%) সম্ভাবনা রয়েছে। জল জমে শিকড় পচা রোগ হতে পারে।"
        elif lang == "gu":
            msg = f"⛔ પિયત અટકાવો: આગામી દિવસોમાં વરસાદ ({max_rain}%) થવાની શક્યતા છે. ખેતરમાં પાણી ભરાવાથી મૂળ સડવાનો ભય રહે છે."
        else:
            msg = f"⛔ PAUSE IRRIGATION: Rain expected ({max_rain}% chance over upcoming days). Avoid waterlogging in fields to prevent root rot."
        irrigation = wrap(BLUE, msg)
    elif max_temp >= 32 and humidity <= 50:
        irrig_status = "IRRIGATE"
        if lang == "hi":
            msg = f"💧 खेतों की सिंचाई करें: {max_temp}°C तापमान और {humidity}% नमी के कारण वाष्पीकरण अधिक है। सुबह या देर शाम हल्की सिंचाई करें।"
        elif lang == "mr":
            msg = f"💧 पिकांना पाणी द्या: {max_temp}°C तापमान व {humidity}% आर्द्रतेमुळे बाष्पीभवन वेगवान आहे. सकाळी किंवा संध्याकाळी पाणी द्या."
        elif lang == "es":
            msg = f"💧 REGAR CAMPOS: Alta evaporación con {max_temp}°C de calor y {humidity}% de humedad. Riegue temprano o al atardecer."
        elif lang == "bn":
            msg = f"💧 জমিতে সেচ দিন: {max_temp}°C তাপমাত্রা এবং {humidity}% আর্দ্রতায় বাষ্পীভবন বাড়ছে। সকালে বা বিকেলে সেচ দিন।"
        elif lang == "gu":
            msg = f"💧 પિયત આપો: {max_temp}°C તાપમાન અને {humidity}% ભેજને લીધે બાષ્પીભવન વધુ છે. સવારે અથવા સાંજે હળવું પિયત આપો."
        else:
            msg = f"💧 IRRIGATE FIELDS: High evaporation rates with {max_temp}°C heat and {humidity}% humidity. Provide light irrigation in morning or late evening."
        irrigation = wrap(YELLOW, msg)
    elif min_temp <= 8:
        irrig_status = "LIGHT"
        if lang == "hi":
            msg = f"💧 शाम को हल्की सिंचाई करें: ठंड का दौर ({min_temp}°C)। शाम की हल्की सिंचाई से जमीन का तापमान बना रहता है और फसल पाले (Frost) से बचती है।"
        elif lang == "mr":
            msg = f"💧 संध्याकाळी हलके पाणी द्या: थंडीचा काळ ({min_temp}°C). संध्याकाळी हलके पाणी दिल्याने जमिनीचे तापमान टिकून राहते व पाला रोखता येतो."
        elif lang == "es":
            msg = f"💧 RIEGO LIGERO VESPERTINO: Período frío ({min_temp}°C). El riego al atardecer mantiene la temperatura del suelo contra heladas."
        elif lang == "bn":
            msg = f"💧 সন্ধ্যায় হালকা সেচ দিন: তীব্র ঠান্ডা ({min_temp}°C)। সন্ধ্যায় হালকা সেচ দিলে মাটির তাপমাত্রা বজায় থাকে এবং কুয়াশা থেকে রক্ষা পায়।"
        elif lang == "gu":
            msg = f"💧 સાંજે હળવું પિયત આપો: ઠંડીનો સમય ({min_temp}°C). સાંજે હળવું પિયત આપવાથી જમીનનું તાપમાન જળવાઈ રહે છે અને પાક હિમથી બચે છે."
        else:
            msg = f"💧 LIGHT EVENING IRRIGATION: Cold spell detected ({min_temp}°C). Light evening watering helps maintain soil warmth and protects from frost (पाला)."
        irrigation = wrap(CYAN, msg)
    else:
        irrig_status = "NORMAL"
        if lang == "hi":
            msg = f"✅ सामान्य सिंचाई जारी रखें: मौसम अनुकूल ({temp}°C) है। फसल की अवस्था के अनुसार सामान्य सिंचाई करते रहें।"
        elif lang == "mr":
            msg = f"✅ नियमित पाणी द्या: हवामान अनुकूल ({temp}°C) आहे. पिकांच्या आवश्यकतेनुसार नियमित सिंचन चालू ठेवा."
        elif lang == "es":
            msg = f"✅ RIEGO REGULAR: Clima moderado ({temp}°C). Mantenga el programa habitual según la fase del cultivo."
        elif lang == "bn":
            msg = f"✅ স্বাভাবিক সেচ বজায় রাখুন: আবহাওয়া অনুকূল ({temp}°C)। ফসলের পর্যায় অনুযায়ী সেচ দিন।"
        elif lang == "gu":
            msg = f"✅ નિયમિત પિયત ચાલુ રાખો: વાતાવરણ અનુકૂળ ({temp}°C) છે. પાકની જરૂરિયાત મુજબ નિયમિત પિયત આપો."
        else:
            msg = f"✅ NORMAL IRRIGATION: Moderate weather ({temp}°C). Continue standard irrigation schedule according to crop stage."
        irrigation = wrap(GREEN, msg)

    # 2. Pesticide / Chemical Spraying
    if wind >= 20:
        spray_status = "NO"
        if lang == "hi":
            msg = f"⛔ कीटनाशक छिड़काव न करें: तेज हवा ({wind} km/h) के कारण दवा हवा में उड़ जाएगी और नुकसान होगा।"
        elif lang == "mr":
            msg = f"⛔ फवारणी करू नका: वेगाने वाहणाऱ्या वाऱ्यामुळे ({wind} km/h) औषध उडून जाईल व नुकसान होईल."
        elif lang == "es":
            msg = f"⛔ NO FUMIGAR: Viento fuerte ({wind} km/h); provocará dispersión involuntaria y pérdida química."
        elif lang == "bn":
            msg = f"⛔ কীটনাশক স্প্রে করবেন না: বাতাসের গতি বেশি ({wind} km/h) থাকায় ওষুধ নষ্ট হবে।"
        elif lang == "gu":
            msg = f"⛔ દવાનો છંટકાવ ન કરવો: તેજ પવન ({wind} km/h) હોવાથી દવા ઊડી જશે અને નુકસાન થશે."
        else:
            msg = f"⛔ DO NOT SPRAY: Strong winds ({wind} km/h) will cause spray drift, uneven application, and chemical loss."
        spraying = wrap(RED, msg)
    elif max_rain >= 50:
        spray_status = "DELAY"
        if lang == "hi":
            msg = f"⛔ छिड़काव टालें: बारिश की संभावना ({max_rain}%) अधिक है। बारिश से दवा धुल जाएगी।"
        elif lang == "mr":
            msg = f"⛔ फवारणी पुढे ढकला: पावसाची शक्यता ({max_rain}%) जास्त आहे. पावसामुळे औषध धुतले जाईल."
        elif lang == "es":
            msg = f"⛔ RETRASAR FUMIGACIÓN: Alta probabilidad de lluvia ({max_rain}%). La lluvia lavará los productos aplicados."
        elif lang == "bn":
            msg = f"⛔ স্প্রে স্থগিত রাখুন: বৃষ্টির সম্ভাবনা ({max_rain}%) রয়েছে। ওষুধ ধুয়ে যাওয়ার ঝুঁকি আছে।"
        elif lang == "gu":
            msg = f"⛔ છંટકાવ મોકૂફ રાખો: વરસાદની સંભાવના ({max_rain}%) છે. વરસાદથી દવા ધોવાઈ જશે."
        else:
            msg = f"⛔ DELAY SPRAYING: Rain probability is high ({max_rain}%). Spraying now will wash off chemicals within hours."
        spraying = wrap(YELLOW, msg)
    elif wind <= 14 and max_rain <= 30:
        spray_status = "IDEAL"
        if lang == "hi":
            msg = f"✅ छिड़काव के लिए उत्तम समय: हवा शांत ({wind} km/h) और आसमान साफ है। कीटनाशक व टॉनिक छिड़काव के लिए आदर्श समय।"
        elif lang == "mr":
            msg = f"✅ फवारणीसाठी उत्तम वेळ: वारा शांत ({wind} km/h) आणि आकाश निरभ्र आहे. खते व कीटकनाशकांसाठी योग्य वेळ."
        elif lang == "es":
            msg = f"✅ VENTANA IDEAL DE APLICACIÓN: Viento en calma ({wind} km/h) y sin lluvia. Momento idóneo para tratamientos foliares."
        elif lang == "bn":
            msg = f"✅ স্প্রে করার উপযুক্ত সময়: বাতাস শান্ত ({wind} km/h) এবং আকাশ পরিষ্কার। সার ও কীটনাশক ব্যবহারের সেরা সময়।"
        elif lang == "gu":
            msg = f"✅ છંટકાવ માટે ઉત્તમ સમય: પવન શાંત ({wind} km/h) અને આકાશ સ્વચ્છ છે. દવાનો છંટકાવ કરવા માટે અનુકૂળ સમય."
        else:
            msg = f"✅ EXCELLENT SPRAYING WINDOW: Calm wind ({wind} km/h) & dry skies. Ideal time for foliar fertilizers, pesticides, and weedicides."
        spraying = wrap(GREEN, msg)
    else:
        spray_status = "CAUTION"
        if lang == "hi":
            msg = f"⚠️ सावधानी से छिड़काव करें: मध्यम हवा ({wind} km/h)। केवल सुबह के समय जब हवा शांत हो तभी छिड़काव करें।"
        elif lang == "mr":
            msg = f"⚠️ सावधगिरीने फवारणी करा: मध्यम वारे ({wind} km/h). केवळ पहाटे किंवा संध्याकाळी वारा शांत असतानाच फवारा."
        elif lang == "es":
            msg = f"⚠️ PRECAUCIÓN AL FUMIGAR: Viento moderado ({wind} km/h). Aplique a primera hora de la mañana."
        elif lang == "bn":
            msg = f"⚠️ সতর্কতার সাথে স্প্রে করুন: মাঝারি বাতাস ({wind} km/h)। কেবল সকালের শান্ত সময়ে স্প্রে করুন।"
        elif lang == "gu":
            msg = f"⚠️ સાવચેતીથી છંટકાવ કરવો: મધ્યમ પવન ({wind} km/h). માત્ર સવારે પવન શાંત હોય ત્યારે જ છંટકાવ કરો."
        else:
            msg = f"⚠️ CAUTION ON SPRAYING: Moderate wind ({wind} km/h). Spray early morning when wind is lowest."
        spraying = wrap(YELLOW, msg)

    # 3. Harvest & Post-Harvest
    if rainy_days == 0 and max_rain <= 25:
        if lang == "hi":
            msg = "🌾 फसल कटाई का सुरक्षित समय: अगले 5 दिनों तक मौसम शुष्क रहेगा। पकी फसल की कटाई और खुले में अनाज सुखाने के लिए सही समय।"
        elif lang == "mr":
            msg = "🌾 पीक कापणीसाठी सुरक्षित वेळ: पुढील ५ दिवस हवामान कोरडे राहील. धान्य सुकवणे व साठवणुकीसाठी अनुकूल परिस्थिती."
        elif lang == "es":
            msg = "🌾 VENTANA SEGURA DE COSECHA: Período seco durante los próximos 5 días. Seguro para cosechar y secar granos al aire libre."
        elif lang == "bn":
            msg = "🌾 ফসল কাটার নিরাপদ সময়: আগামী ৫ দিন আবহাওয়া শুষ্ক থাকবে। পাকা ফসল তোলা ও খোলা জায়গায় শুকানোর জন্য আদর্শ।"
        elif lang == "gu":
            msg = "🌾 પાક લણણી માટે સુરક્ષિત સમય: આગામી 5 દિવસ હવામાન સૂકું રહેશે. લણણી કરવા અને અનાજ સૂકવવા માટે શ્રેષ્ઠ તક."
        else:
            msg = "🌾 SAFE HARVESTING WINDOW: Clear & dry spell for the next 5 days. Safe time to harvest ripe crops and dry grains/fodder in open fields."
        harvesting = wrap(GREEN, msg)
    else:
        if lang == "hi":
            msg = f"⚠️ फसल कटाई स्थगित रखें: आगे {rainy_days} दिन बारिश का जोखिम है। कटी फसल को तिरपाल से ढक कर सुरक्षित रखें।"
        elif lang == "mr":
            msg = f"⚠️ पीक कापणी पुढे ढकला: पुढील {rainy_days} दिवस पावसाचा धोका आहे. कापलेले धान्य ताडपत्रीने झाकून ठेवा."
        elif lang == "es":
            msg = f"⚠️ POSPONER COSECHA: Riesgo de lluvia en los próximos {rainy_days} días. Mantenga el grano cosechado cubierto con lonas."
        elif lang == "bn":
            msg = f"⚠️ ফসল কাটা স্থগিত রাখুন: আগামী {rainy_days} দিন বৃষ্টির ঝুঁকি রয়েছে। কাটা ফসল ত্রিপল দিয়ে ঢেকে রাখুন।"
        elif lang == "gu":
            msg = f"⚠️ લણણી મોકૂફ રાખો: આગામી {rainy_days} દિવસ વરસાદનો ખતરો છે. લણેલા પાકને તાડપત્રીથી ઢાંકીને સુરક્ષિત રાખો."
        else:
            msg = f"⚠️ POSTPONE HARVESTING: {rainy_days} day(s) with rain risk ahead. Keep harvested produce covered with tarpaulins (tirpal)."
        harvesting = wrap(YELLOW, msg)

    # 4. Crop & Thermal Stress
    stress_alerts = []
    if max_temp >= 36:
        if lang == "hi":
            msg = f"🔥 लू/गर्मी का तनाव ({max_temp}°C): सब्जियों और दलहनी फसलों को नियमित हल्की सिंचाई व मल्चिंग से बचाएं।"
        elif lang == "mr":
            msg = f"🔥 उष्णतेचा ताण ({max_temp}°C): भाजीपाला व डाळी पिकांना नियमित हलके पाणी व पालापाचोळ्याचे आच्छादन (Mulching) द्या."
        elif lang == "es":
            msg = f"🔥 Estrés por Calor ({max_temp}°C): Proteja hortalizas y legumbres con riegos ligeros frecuentes o acolchado."
        elif lang == "bn":
            msg = f"🔥 তাপমাত্রার চাপ ({max_temp}°C): সবজি ও ডালজাতীয় ফসলে নিয়মিত হালকা সেচ দিন।"
        elif lang == "gu":
            msg = f"🔥 ગરમીનો તણાવ ({max_temp}°C): શાકભાજી અને કઠોળના પાકને નિયમિત હળવું પિયત આપો."
        else:
            msg = f"🔥 Heat Stress ({max_temp}°C): Protect flowering vegetables & pulses with frequent light watering or mulching."
        stress_alerts.append(wrap(RED, msg))

    if min_temp <= 7:
        if lang == "hi":
            msg = f"❄️ पाला जोखिम ({min_temp}°C): आलू, सरसों, टमाटर और नए पौधों पर पाले का अधिक खतरा।"
        elif lang == "mr":
            msg = f"❄️ थंडी/पांढरा पाला धोका ({min_temp}°C): बटाटा, मोहरी, टोमॅटो व लहान रोपांना थंडीचा मोठा धोका."
        elif lang == "es":
            msg = f"❄️ Riesgo de Heladas ({min_temp}°C): Alto riesgo de daños por frío en patatas, tomates y plántulas tiernas."
        elif lang == "bn":
            msg = f"❄️ কুয়াশা ও ঠান্ডার ঝুঁকি ({min_temp}°C): আলু, সরিষা, টমেটো ফসলে সতর্ক নজর রাখুন।"
        elif lang == "gu":
            msg = f"❄️ હિમ પડવાનો ખતરો ({min_temp}°C): બટાટા, રાયડો અને ટામેટાના પાક પર ઠંડીથી નુકસાન થવાની સંભાવના."
        else:
            msg = f"❄️ Frost Risk (पाला) ({min_temp}°C): High risk of cold injury to potato, mustard, tomato, and young seedlings."
        stress_alerts.append(wrap(CYAN, msg))

    if humidity >= 80 and temp >= 22:
        if lang == "hi":
            msg = f"🍄 फफूंद रोग जोखिम ({humidity}% नमी): गर्म व नम हवा से झुलसा, पाउडरी मिल्ड्यू और पत्ती धब्बा रोग बढ़ सकता है।"
        elif lang == "mr":
            msg = f"🍄 बुरशीजन्य रोगांचा धोका ({humidity}% आर्द्रता): दमट हवेमुळे करपा, भुरी आणि पानांवरील डाग वाढण्याची शक्यता."
        elif lang == "es":
            msg = f"🍄 Alerta de Hongos ({humidity}% Humedad): El aire cálido y húmedo favorece el mildiu, tizón y manchas foliares."
        elif lang == "bn":
            msg = f"🍄 ছত্রাকজনিত রোগের ঝুঁকি ({humidity}% আর্দ্রতা): গরম ও ভেজা বাতাসে ফসলে ব্লাইট রোগ হতে পারে।"
        elif lang == "gu":
            msg = f"🍄 ફૂગજન્ય રોગનો ખતરો ({humidity}% ભેજ): ગરમ અને ભેજવાળા હવામાનથી પાન ટપકાં અને ગેરુ રોગ થઈ શકે છે."
        else:
            msg = f"🍄 Fungal Disease Alert ({humidity}% Humidity): Warm moist air promotes powdery mildew, blight, and leaf spot. Monitor closely."
        stress_alerts.append(wrap(MAGENTA, msg))

    if not stress_alerts:
        if lang == "hi":
            msg = "✅ फसलों के लिए मौसम अनुकूल है, कोई गंभीर तापमान या रोग जोखिम नहीं है।"
        elif lang == "mr":
            msg = "✅ पिकांसाठी हवामान अतिशय उत्तम आहे, कोणताही गंभीर हवामान ताण नाही."
        elif lang == "es":
            msg = "✅ Condiciones óptimas para los cultivos; no se detecta estrés térmico o fúngico severo."
        elif lang == "bn":
            msg = "✅ ফসলের জন্য আবহাওয়া অনুকূল রয়েছে, বড় কোনো ঝুঁকি নেই।"
        elif lang == "gu":
            msg = "✅ પાક માટે હવામાન અનુકૂળ છે, કોઈ ગંભીર રોગ કે તણાવનો ખતરો નથી."
        else:
            msg = "✅ No extreme temperature or disease stress detected for standing crops."
        stress_alerts.append(wrap(GREEN, msg))

    return {
        "irrigation": irrigation,
        "irrig_status": irrig_status,
        "spraying": spraying,
        "spray_status": spray_status,
        "harvesting": harvesting,
        "stress_alerts": stress_alerts,
        "rainy_days": rainy_days,
        "max_rain": max_rain,
        "temp_range": f"{min_temp}°C - {max_temp}°C",
    }


def get_severe_alerts_detail(w, color=True, lang="en"):
    """Categorized severe weather and emergency alerts in 6 languages."""
    lang = (lang or "en").lower()
    cond_lower = w.get("condition", "").lower()
    temp = w.get("temp", 20)
    wind = w.get("wind", 5)
    rain_prob = w.get("rain_prob", 0)
    aqi = w.get("aqi")
    uv = w.get("uv")

    hazards = []

    # 1. Storm & Cyclone
    if "thunderstorm" in cond_lower or "violent" in cond_lower:
        t_type = {"hi": "आंधी-तूफान व बिजली चेतावनी", "mr": "वादळी वारे व विजांचा कडकडाट इशारा", "es": "Alerta de Tormenta Eléctrica", "bn": "বজ্রবিদ্যুৎসহ ঝড় সতর্কতা", "gu": "વાવાઝોડું અને વીજળી એલર્ટ"}.get(lang, "Thunderstorm & Lightning Warning")
        t_head = {"hi": f"तीव्र आंधी-तूफान सक्रिय ({w.get('condition')})", "mr": f"तीव्र वादळ सक्रिय ({w.get('condition')})", "es": f"Tormenta severa activa ({w.get('condition')})", "bn": f"তীব্র ঝড় সক্রিয় ({w.get('condition')})", "gu": f"ભારે વાવાઝોડું સક્રિય ({w.get('condition')})"}.get(lang, f"Severe Thunderstorm Active ({w.get('condition')})")
        t_act = {"hi": "खिड़कियों, बड़े पेड़ों और बिजली के खंभों से दूर घर के अंदर रहें। खुले मैदानों में न जाएं।", "mr": "घरातच सुरक्षित राहा. झाडे आणि विजेच्या खांबांपासून दूर राहा.", "es": "Permanezca en interiores, lejos de ventanas, árboles altos y postes eléctricos.", "bn": "ঘরের ভেতরে নিরাপদে থাকুন। বড় গাছ ও বিদ্যুতের খুঁটি এড়িয়ে চলুন।", "gu": "ઘરમાં સુરક્ષિત રહો. બારીઓ, વૃક્ષો અને વીજળીના થાંભલાથી દૂર રહો."}.get(lang, "Stay indoors away from windows, tall trees, and electrical poles. Avoid open grounds.")
        hazards.append({"type": t_type, "severity": "CRITICAL", "icon": "⛈️", "headline": t_head, "action": t_act})
    elif rain_prob >= 75 or "heavy rain" in cond_lower:
        t_type = {"hi": "भारी बारिश व जलभराव चेतावनी", "mr": "मुसळधार पाऊस व पूर इशारा", "es": "Aviso de Lluvia Intensa e Inundaciones", "bn": "ভারী বৃষ্টি ও জলবদ্ধতা সতর্কতা", "gu": "ભારે વરસાદ અને પાણી ભરાવાની ચેતવણી"}.get(lang, "Heavy Rain & Waterlogging Watch")
        t_head = {"hi": f"भारी वर्षा का जोखिम ({rain_prob}% बारिश संभावना)", "mr": f"मुसळधार पावसाचा धोका ({rain_prob}%)", "es": f"Riesgo de precipitaciones intensas ({rain_prob}%)", "bn": f"ভারী বৃষ্টির আশঙ্কা ({rain_prob}%)", "gu": f"ભારે વરસાદનો ખતરો ({rain_prob}%)"}.get(lang, f"Heavy Precipitation Risk ({rain_prob}% rain probability)")
        t_act = {"hi": "वाहन धीमी गति और लो-बीम लाइट में चलाएं। जलभराव वाले रास्तों से बचें।", "mr": "वाहने हळू चालवा व सखल भागात जाणे टाळा.", "es": "Conduzca con precaución y luces bajas. Evite zonas anegadas.", "bn": "গাড়ি সাবধানে চালান ও জলমগ্ন রাস্তা এড়িয়ে চলুন।", "gu": "વાહન ધીમી ગતિએ ચલાવો અને પાણી ભરાયેલા રસ્તાઓ ટાળો."}.get(lang, "Drive cautiously with low beams. Watch for submerged roads. Keep emergency lighting ready.")
        hazards.append({"type": t_type, "severity": "HIGH", "icon": "🌧️", "headline": t_head, "action": t_act})

    # 2. Extreme Heat
    if temp >= 40:
        t_type = {"hi": "भीषण लू (Heatwave) का खतरा", "mr": "तीव्र उष्णतेची लाट (Heatwave)", "es": "Peligro de Ola de Calor Extremo", "bn": "তীব্র তাপদাহ সতর্কতা", "gu": "ભારે હીટવેવનો ખતરો"}.get(lang, "Extreme Heatwave Danger")
        t_head = {"hi": f"खतरनाक तापमान ({temp}°C)", "mr": f"धोकादायक तापमान ({temp}°C)", "es": f"Temperatura peligrosa ({temp}°C)", "bn": f"বিপজ্জনক তাপমাত্রা ({temp}°C)", "gu": f"જોખમી તાપમાન ({temp}°C)"}.get(lang, f"Dangerous Temperature ({temp}°C)")
        t_act = {"hi": "दोपहर 11 से 4 बजे तक सीधी धूप से बचें। ओआरएस, नींबू पानी या छाछ पीते रहें।", "mr": "दुपारी उन्हात जाणे टाळा व पुरेसे पाणी, ताक प्या.", "es": "Evite el sol directo entre 11 y 16 h. Beba agua o suero frecuentemente.", "bn": "দুপুরে রোদে বের হওয়া এড়িয়ে চলুন ও পর্যাপ্ত জল পান করুন।", "gu": "બપોરે તડકામાં જવાનું ટાળો અને પુષ્કળ પ્રવાહી પીવો."}.get(lang, "Severe risk of heat stroke. Avoid direct sun from 11 AM to 4 PM. Drink ORS or coconut water.")
        hazards.append({"type": t_type, "severity": "CRITICAL", "icon": "🔥", "headline": t_head, "action": t_act})
    elif temp >= 35:
        t_type = {"hi": "उच्च तापमान चेतावनी", "mr": "जास्त तापमान इशारा", "es": "Aviso de Calor Elevado", "bn": "উচ্চ তাপমাত্রা সতর্কতা", "gu": "ઊંચા તાપમાનની ચેતવણી"}.get(lang, "High Heat Advisory")
        t_head = {"hi": f"अत्यधिक गर्मी ({temp}°C)", "mr": f"जास्त उष्णता ({temp}°C)", "es": f"Temperatura elevada ({temp}°C)", "bn": f"অতিরিক্ত গরম ({temp}°C)", "gu": f"વધુ પડતી ગરમી ({temp}°C)"}.get(lang, f"Elevated Temperature ({temp}°C)")
        t_act = {"hi": "पर्याप्त पानी पिएं, ढीले सूती कपड़े पहनें और धूप से बचें।", "mr": "भरपूर पाणी प्या व सुती कपडे वापरा.", "es": "Manténgase hidratado y use ropa ligera de algodón.", "bn": "প্রচুর জল পান করুন এবং হালকা সুতির পোশাক পরুন।", "gu": "પૂરતું પાણી પીવો અને સુતરાઉ કપડાં પહેરો."}.get(lang, "Stay hydrated, wear loose cotton clothes, and protect infants and elders from overheating.")
        hazards.append({"type": t_type, "severity": "HIGH", "icon": "☀️", "headline": t_head, "action": t_act})

    # 3. Extreme Cold
    if temp <= 5:
        t_type = {"hi": "तीव्र शीतलहर व पाला अलर्ट", "mr": "तीव्र थंडीची लाट अलर्ट", "es": "Alerta de Ola de Frío Extremo", "bn": "তীব্র শৈত্যপ্রবাহ সতর্কতা", "gu": "તીવ્ર ઠંડીનું મોજું એલર્ટ"}.get(lang, "Severe Coldwave & Frost Alert")
        t_head = {"hi": f"कड़ाके की ठंड ({temp}°C)", "mr": f"कडाक्याची थंडी ({temp}°C)", "es": f"Temperaturas gélidas ({temp}°C)", "bn": f"কনকনে ঠান্ডা ({temp}°C)", "gu": f"હાડ થીજવતી ઠંડી ({temp}°C)"}.get(lang, f"Freezing Conditions ({temp}°C)")
        t_act = {"hi": "सिर, कान और पैरों को गर्म कपड़ों से ढक कर रखें। पर्याप्त हीटिंग का प्रबंध करें।", "mr": "डोके, कान व पाय उबदार कपड्यांनी झाका.", "es": "Riesgo de hipotermia. Abríguese en capas y mantenga calefacción segura.", "bn": "মাথা, কান ও পা গরম কাপড়ে ঢেকে রাখুন।", "gu": "માથું અને કાન ગરમ કપડાંથી ઢાંકીને રાખો."}.get(lang, "Extreme risk of hypothermia. Ensure warm blankets, keep head and chest covered.")
        hazards.append({"type": t_type, "severity": "CRITICAL", "icon": "❄️", "headline": t_head, "action": t_act})

    # 4. Gale Wind
    if wind >= 40:
        t_type = {"hi": "तेज आंधी / हवा की चेतावनी", "mr": "वादळी वाऱ्यांचा इशारा", "es": "Alerta de Vientos Fuertes", "bn": "ঝড়ো বাতাসের সতর্কতা", "gu": "તેજ પવનની ચેતવણી"}.get(lang, "High Gale Wind Warning")
        t_head = {"hi": f"तेज हवा के झोंके ({wind} km/h)", "mr": f"वाऱ्याचा वेग जास्त ({wind} km/h)", "es": f"Rachas fuertes de viento ({wind} km/h)", "bn": f"তীব্র দমকা বাতাস ({wind} km/h)", "gu": f"પવનના તેજ ઝાપટાં ({wind} km/h)"}.get(lang, f"Strong Wind Gusts ({wind} km/h)")
        t_act = {"hi": "टीन शेड, होर्डिंग और बालकनी का सामान सुरक्षित बांधें। कमजोर शाखाओं से दूर रहें।", "mr": "पत्रे व बाल्कनीतील वस्तू सुरक्षित ठेवा.", "es": "Asegure objetos exteriores y vigile ramas o cables caídos.", "bn": "ব্যালকনির জিনিসপত্র সুরক্ষিত রাখুন।", "gu": "ધાબા અને બાલ્કનીની વસ્તુઓ બાંધીને સુરક્ષિત કરો."}.get(lang, "Secure balcony furniture, tin sheets, and banners. Watch out for snapping tree branches.")
        hazards.append({"type": t_type, "severity": "HIGH", "icon": "💨", "headline": t_head, "action": t_act})

    # 5. Air Quality
    if aqi is not None and aqi > 200:
        t_type = {"hi": "गंभीर वायु प्रदूषण इमरजेंसी", "mr": "गंभीर हवा प्रदूषण आणीबाणी", "es": "Emergencia de Calidad del Aire", "bn": "মারাত্মক বায়ু দূষণ জরুরি অবস্থা", "gu": "ગંભીર વાયુ પ્રદૂષણ કટોકટી"}.get(lang, "Hazardous Air Quality Emergency")
        t_head = {"hi": f"खतरनाक AQI स्तर ({aqi})", "mr": f"धोकादायक हवेची गुणवत्ता ({aqi})", "es": f"AQI peligroso ({aqi})", "bn": f"বিপজ্জনক বায়ুর মান ({aqi})", "gu": f"જોખમી AQI સ્તર ({aqi})"}.get(lang, f"Severe AQI Spike ({aqi} - Hazardous)")
        t_act = {"hi": "बाहर की गतिविधियां टालें, खिड़कियां बंद रखें और घर से निकलते समय N95 मास्क अवश्य पहनें।", "mr": "बाहेर पडणे टाळा व बाहेर जाताना N95 मास्क वापरा.", "es": "Evite actividades al aire libre y use mascarilla N95 en exteriores.", "bn": "বাইরে বের হওয়া এড়িয়ে চলুন ও N95 মাস্ক ব্যবহার করুন।", "gu": "બહાર જવાનું ટાળો અને બહાર જતી વખતે N95 માસ્ક અવશ્ય પહેરો."}.get(lang, "Avoid outdoor activities. Keep windows closed and wear N95 outdoors.")
        hazards.append({"type": t_type, "severity": "CRITICAL", "icon": "😷", "headline": t_head, "action": t_act})

    # 6. High UV
    if uv is not None and uv >= 8:
        t_type = {"hi": "तीव्र UV विकिरण चेतावनी", "mr": "तीव्र UV किरणे इशारा", "es": "Alerta de Radiación UV Muy Alta", "bn": "তীব্র UV রশ্মি সতর্কতা", "gu": "તીવ્ર UV કિરણોની ચેતવણી"}.get(lang, "Very High UV Radiation Warning")
        t_head = {"hi": f"अत्यधिक पराबैंगनी किरणें ({uv})", "mr": f"अतिनील किरणे तीव्र ({uv})", "es": f"Radiación UV intensa ({uv})", "bn": f"তীব্র অতিবেগুনি রশ্মি ({uv})", "gu": f"તીવ્ર અલ્ટ્રાવાયોલેટ કિરણો ({uv})"}.get(lang, f"Intense UV Radiation ({uv})")
        t_act = {"hi": "त्वचा को धूप से बचाएं, SPF 50 सनस्क्रीन लगाएं और UV400 धूप का चश्मा पहनें।", "mr": "उन्हापासून त्वचा वाचवा व सनस्क्रीन आणि गॉगल वापरा.", "es": "Aplique protector solar SPF 50 y use gafas UV400.", "bn": "রোদে ত্বক বাঁচান ও সানস্ক্রিন ব্যবহার করুন।", "gu": "ત્વચાને તડકાથી બચાવો અને સનસ્ક્રીન તથા ચશ્મા વાપરો."}.get(lang, "Skin damage occurs in under 20 mins. Apply SPF 50 sunscreen generously and wear UV400 eyewear.")
        hazards.append({"type": t_type, "severity": "HIGH", "icon": "🕶️", "headline": t_head, "action": t_act})

    status = "HAZARD_ACTIVE" if hazards else "ALL_CLEAR"
    return {
        "status": status,
        "count": len(hazards),
        "hazards": hazards,
    }


def show_single_city(w):
    """Display creative weather card with ASCII art, AQI/UV, hourly strip, and alerts."""
    t_col = temp_color(w["temp"])
    art = WEATHER_ART[w["art_key"]]
    umbrella, alerts = get_umbrella_and_alerts(w)
    aqi_label, aqi_col = aqi_badge(w.get("aqi"))
    aqi_text = f"{aqi_col}{w['aqi']} ({aqi_label}){RESET}" if w.get("aqi") is not None else f"{DIM}N/A{RESET}"
    uv_text = f"{w['uv']}" if w.get("uv") is not None else "N/A"

    title = f"📍 {w['name']}, {w['country']}".strip(", ")
    if w.get("from_cache"):
        title += f"  {YELLOW}[OFFLINE CACHE: {w.get('cached_at', '')}]{RESET}"

    info_lines = [
        f"{BOLD}{WHITE}{title}{RESET}",
        f"{t_col}{BOLD}{w['temp']}°C{RESET} {DIM}(Feels {w['feels_like']}°C){RESET}  •  {w['condition']}",
        f"💧 Humidity: {make_bar(w['humidity'], 8, BLUE)} {w['humidity']}%   💨 Wind: {w['wind']} km/h",
        f"🌧️  Rain:     {make_bar(w['rain_prob'], 8, CYAN)} {w['rain_prob']}%   😷 AQI: {aqi_text}  ☀️ UV: {uv_text}",
        f"🌅 Sunrise:  {YELLOW}{w['sunrise']}{RESET}   🌇 Sunset: {MAGENTA}{w['sunset']}{RESET}",
    ]

    rows = [f" {art_line}  {info_line}" for art_line, info_line in zip(art, info_lines)]
    hourly = w.get("hourly", [])
    hourly_line = None
    if hourly:
        slots = "  ".join(f"{DIM}{h['time']}{RESET} {h['icon']} {h['temp']}°({h['rain']}%)" for h in hourly)
        hourly_line = f" 🕒 Next Hours: {slots}"

    footer_lines = [' 🎒 ' + umbrella]
    if alerts:
        footer_lines.extend(' 🚨 ' + alert for alert in alerts)
    else:
        footer_lines.append(f" {GREEN}✅ All clear — no severe weather alerts{RESET}")

    candidates = rows + footer_lines + ([hourly_line] if hourly_line else [])
    inner_width = max(78, max(visible_len(line) for line in candidates) + 2)

    print(f"\n{CYAN}╭{'─' * inner_width}╮{RESET}")
    for row in rows:
        print(f"{CYAN}│{RESET}{pad_ansi(row, inner_width)}{CYAN}│{RESET}")
    if hourly_line:
        print(f"{CYAN}├{'─' * inner_width}┤{RESET}")
        print(f"{CYAN}│{RESET}{pad_ansi(hourly_line, inner_width)}{CYAN}│{RESET}")
    print(f"{CYAN}├{'─' * inner_width}┤{RESET}")
    for line in footer_lines:
        print(f"{CYAN}│{RESET}{pad_ansi(line, inner_width)}{CYAN}│{RESET}")
    print(f"{CYAN}╰{'─' * inner_width}╯{RESET}\n")


def show_travel_packer(w):
    """Display specialized Travel Packer luggage & gear advisory."""
    pack = get_travel_packing_advice(w, color=True)
    title = f"🎒 TRAVEL PACKER ADVISORY — {w['name']}, {w['country']}".strip(", ")
    inner_width = 82

    print(f"\n{CYAN}╭{'─' * inner_width}╮{RESET}")
    print(f"{CYAN}│{RESET} {pad_ansi(f'{BOLD}{WHITE}{title}{RESET}', inner_width - 1)}{CYAN}│{RESET}")
    meta = f"🌡️ 5-Day Temp: {pack['min_temp']}°C to {pack['max_temp']}°C   |   🌧️ Max Rain Chance: {pack['max_rain']}%"
    print(f"{CYAN}│{RESET} {pad_ansi(meta, inner_width - 1)}{CYAN}│{RESET}")
    print(f"{CYAN}├{'─' * inner_width}┤{RESET}")
    print(f"{CYAN}│{RESET} {pad_ansi('🎯 ' + pack['verdict'], inner_width - 1)}{CYAN}│{RESET}")
    print(f"{CYAN}├{'─' * inner_width}┤{RESET}")

    for cat in pack["categories"]:
        c_title = cat["title"]
        print(f"{CYAN}│{RESET} {pad_ansi(f'{BOLD}{c_title}:{RESET}', inner_width - 1)}{CYAN}│{RESET}")
        for itm in cat["items"]:
            print(f"{CYAN}│{RESET} {pad_ansi(f'   ✔ {itm}', inner_width - 1)}{CYAN}│{RESET}")
        print(f"{CYAN}├{'─' * inner_width}┤{RESET}")

    umbrella, _ = get_umbrella_and_alerts(w, color=True)
    print(f"{CYAN}│{RESET} {pad_ansi('💡 Quick Tip: ' + umbrella, inner_width - 1)}{CYAN}│{RESET}")
    print(f"{CYAN}╰{'─' * inner_width}╯{RESET}\n")


def show_farmer_mode(w):
    """Display Kisan Weather & Agricultural Advisory."""
    farm = get_farmer_advisory(w, color=True)
    title = f"🌾 KISAN WEATHER ADVISORY (किसान सलाह) — {w['name']}, {w['country']}".strip(", ")
    inner_width = 86

    print(f"\n{GREEN}╭{'─' * inner_width}╮{RESET}")
    print(f"{GREEN}│{RESET} {pad_ansi(f'{BOLD}{WHITE}{title}{RESET}', inner_width - 1)}{GREEN}│{RESET}")
    meta = f"🌡️ 5-Day Range: {farm['temp_range']}  |  🌧️ Max Rain: {farm['max_rain']}%  |  💨 Wind: {w['wind']} km/h"
    print(f"{GREEN}│{RESET} {pad_ansi(meta, inner_width - 1)}{GREEN}│{RESET}")
    print(f"{GREEN}├{'─' * inner_width}┤{RESET}")

    print(f"{GREEN}│{RESET} {pad_ansi(f'{BOLD}💧 IRRIGATION ADVISORY (सिंचाई सलाह):{RESET}', inner_width - 1)}{GREEN}│{RESET}")
    print(f"{GREEN}│{RESET} {pad_ansi('   ' + farm['irrigation'], inner_width - 1)}{GREEN}│{RESET}")
    print(f"{GREEN}├{'─' * inner_width}┤{RESET}")

    print(f"{GREEN}│{RESET} {pad_ansi(f'{BOLD}🚜 SPRAYING & CHEMICALS (कीटनाशक व छिड़काव):{RESET}', inner_width - 1)}{GREEN}│{RESET}")
    print(f"{GREEN}│{RESET} {pad_ansi('   ' + farm['spraying'], inner_width - 1)}{GREEN}│{RESET}")
    print(f"{GREEN}├{'─' * inner_width}┤{RESET}")

    print(f"{GREEN}│{RESET} {pad_ansi(f'{BOLD}🌾 HARVESTING & DRYING (कटाई व सुखाना):{RESET}', inner_width - 1)}{GREEN}│{RESET}")
    print(f"{GREEN}│{RESET} {pad_ansi('   ' + farm['harvesting'], inner_width - 1)}{GREEN}│{RESET}")
    print(f"{GREEN}├{'─' * inner_width}┤{RESET}")

    print(f"{GREEN}│{RESET} {pad_ansi(f'{BOLD}⚠️ CROP & THERMAL STRESS (फसल व पाला जोखिम):{RESET}', inner_width - 1)}{GREEN}│{RESET}")
    for alert in farm['stress_alerts']:
        print(f"{GREEN}│{RESET} {pad_ansi('   • ' + alert, inner_width - 1)}{GREEN}│{RESET}")

    print(f"{GREEN}╰{'─' * inner_width}╯{RESET}\n")


def show_alert_mode(w):
    """Display dedicated severe weather & safety emergency dashboard."""
    alerts_data = get_severe_alerts_detail(w, color=True)
    title = f"🚨 EMERGENCY WEATHER MONITOR — {w['name']}, {w['country']}".strip(", ")
    inner_width = 86

    border_col = RED if alerts_data["status"] == "HAZARD_ACTIVE" else GREEN

    print(f"\n{border_col}╭{'─' * inner_width}╮{RESET}")
    print(f"{border_col}│{RESET} {pad_ansi(f'{BOLD}{WHITE}{title}{RESET}', inner_width - 1)}{border_col}│{RESET}")
    print(f"{border_col}├{'─' * inner_width}┤{RESET}")

    if alerts_data["status"] == "ALL_CLEAR":
        print(f"{border_col}│{RESET} {pad_ansi(f'{GREEN}✅ ALL CLEAR — No active severe weather warnings!{RESET}', inner_width - 1)}{border_col}│{RESET}")
        cond_str = f"   Current Conditions: {w['temp']}°C, {w['condition']}, Wind: {w['wind']} km/h, Rain: {w['rain_prob']}%"
        print(f"{border_col}│{RESET} {pad_ansi(cond_str, inner_width - 1)}{border_col}│{RESET}")
    else:
        cnt = alerts_data["count"]
        badge = f"{RED}{BOLD}🚨 {cnt} SEVERE WEATHER HAZARD(S) DETECTED{RESET}"
        print(f"{border_col}│{RESET} {pad_ansi(badge, inner_width - 1)}{border_col}│{RESET}")
        print(f"{border_col}├{'─' * inner_width}┤{RESET}")
        for h in alerts_data["hazards"]:
            h_sev = h["severity"]
            h_icon = h["icon"]
            h_type = h["type"]
            h_head = h["headline"]
            h_act = h["action"]
            sev_badge = f"{RED}[{h_sev}]{RESET}" if h_sev == "CRITICAL" else f"{YELLOW}[{h_sev}]{RESET}"
            print(f"{border_col}│{RESET} {pad_ansi(f'{h_icon} {BOLD}{h_type}{RESET}  {sev_badge}', inner_width - 1)}{border_col}│{RESET}")
            print(f"{border_col}│{RESET} {pad_ansi(f'   ⚠️ {h_head}', inner_width - 1)}{border_col}│{RESET}")
            print(f"{border_col}│{RESET} {pad_ansi(f'   🛡️ Action: {h_act}', inner_width - 1)}{border_col}│{RESET}")
            print(f"{border_col}├{'─' * inner_width}┤{RESET}")

    print(f"{border_col}╰{'─' * inner_width}╯{RESET}\n")


def compare_cities(city_names):
    """Compare up to 5 cities in a creative boxed dashboard."""
    results, missing = fetch_multiple_cities(city_names)
    for name in missing:
        print(f"{YELLOW}⚠️  City '{name}' not found (skipping).{RESET}")

    if not results:
        return

    w_city, w_temp, w_aqi, w_hum, w_rain, w_sun = 12, 8, 13, 13, 17, 21
    total_w = w_city + w_temp + w_aqi + w_hum + w_rain + w_sun + 17

    print(f"\n{CYAN}╭{'─' * total_w}╮{RESET}")
    header_title = f"{BOLD}{WHITE}🌍 MULTI-CITY WEATHER COMPARISON ({len(results)} CITIES){RESET}"
    print(f"{CYAN}│{RESET} {pad_ansi(header_title, total_w - 1)}{CYAN}│{RESET}")
    print(f"{CYAN}├{'─' * total_w}┤{RESET}")

    cols = (
        f" {BOLD}{'City':<{w_city}}{RESET} │ "
        f"{BOLD}{'Temp':<{w_temp}}{RESET} │ "
        f"{BOLD}{'AQI':<{w_aqi}}{RESET} │ "
        f"{BOLD}{'Humidity':<{w_hum}}{RESET} │ "
        f"{BOLD}{'Rain & Sky':<{w_rain}}{RESET} │ "
        f"{BOLD}{'Sunrise / Sunset':<{w_sun}}{RESET} "
    )
    print(f"{CYAN}│{RESET}{pad_ansi(cols, total_w)}{CYAN}│{RESET}")
    print(f"{CYAN}├{'─' * total_w}┤{RESET}")

    for w in results:
        t_col = temp_color(w["temp"])
        aqi_label, aqi_col = aqi_badge(w.get("aqi"))
        aqi_str = pad_ansi(
            f"{aqi_col}{w['aqi']} {aqi_label}{RESET}" if w.get("aqi") is not None else f"{DIM}N/A{RESET}",
            w_aqi,
        )
        c_str = f"{BOLD}{w['name'][:w_city]:<{w_city}}{RESET}"
        t_str = pad_ansi(f"{t_col}{w['temp']}°C{RESET}", w_temp)
        h_str = pad_ansi(f"{make_bar(w['humidity'], 5, BLUE)} {w['humidity']}%", w_hum)
        r_text = f"{w['rain_prob']}% {w['condition']}"[:w_rain]
        r_str = f"{r_text:<{w_rain}}"
        s_str = pad_ansi(f"{YELLOW}{w['sunrise']}{RESET} / {MAGENTA}{w['sunset']}{RESET}", w_sun)

        row = f" {c_str} │ {t_str} │ {aqi_str} │ {h_str} │ {r_str} │ {s_str} "
        print(f"{CYAN}│{RESET}{pad_ansi(row, total_w)}{CYAN}│{RESET}")

    print(f"{CYAN}╰{'─' * total_w}╯{RESET}")

    # Highlights
    warmest = max(results, key=lambda x: x["temp"])
    coolest = min(results, key=lambda x: x["temp"])
    humidest = max(results, key=lambda x: x["humidity"])
    print(
        f"\n✨ {BOLD}Highlights:{RESET} "
        f"{RED}🔥 Warmest: {warmest['name']} ({warmest['temp']}°C){RESET}  •  "
        f"{CYAN}❄️ Coolest: {coolest['name']} ({coolest['temp']}°C){RESET}  •  "
        f"{BLUE}💧 Most Humid: {humidest['name']} ({humidest['humidity']}%){RESET}"
    )

    print(f"\n{BOLD}🎒 Umbrella Suggestions & Weather Alerts:{RESET}")
    for w in results:
        umbrella, alerts = get_umbrella_and_alerts(w)
        print(f"  {w['icon']} {BOLD}{w['name']}:{RESET} {umbrella}")
        for alert in alerts:
            print(f"      🚨 {alert}")
    print()


def print_banner():
    """Print an eye-catching startup header."""
    title = f"  {BOLD}{WHITE}🌤️  SMART WEATHER & TRAVEL ADVISOR{RESET}  {DIM}(Open-Meteo API){RESET}"
    print(f"\n{CYAN}╭───────────────────────────────────────────────────────────╮{RESET}")
    print(f"{CYAN}│{RESET}{pad_ansi(title, 59)}{CYAN}│{RESET}")
    print(f"{CYAN}╰───────────────────────────────────────────────────────────╯{RESET}")


def print_mode_menu():
    """Print the interactive mode selection menu."""
    print(f"\n{CYAN}╭───────────────────────────────────────────────────────────╮{RESET}")
    print(f"{CYAN}│{RESET}  {BOLD}{WHITE}🧭 CHOOSE WEATHER MODE:{RESET}                                  {CYAN}│{RESET}")
    print(f"{CYAN}├───────────────────────────────────────────────────────────┤{RESET}")
    print(f"{CYAN}│{RESET}  [1] 📍 Single Place   - Standard weather & 5-day forecast {CYAN}│{RESET}")
    print(f"{CYAN}│{RESET}  [2] 🎒 Travel Packer  - Smart luggage & packing checklist {CYAN}│{RESET}")
    print(f"{CYAN}│{RESET}  [3] 🌾 Farmer Mode    - Irrigation, spray & crop advisory {CYAN}│{RESET}")
    print(f"{CYAN}│{RESET}  [4] 🚨 Alert Mode     - Severe weather & safety emergency {CYAN}│{RESET}")
    print(f"{CYAN}│{RESET}  [5] 🌍 Compare Mode   - Compare up to 5 cities            {CYAN}│{RESET}")
    print(f"{CYAN}╰───────────────────────────────────────────────────────────╯{RESET}")


def run_cli_mode(mode, target_input=""):
    """Execute a chosen mode for given input (or prompt if empty)."""
    mode = str(mode).strip()

    if mode == "5":
        # Compare mode
        if not target_input:
            target_input = input(f"\n🌍 Enter up to 5 cities separated by commas {DIM}(e.g. Pune, Mumbai, Delhi){RESET}: ").strip()
        cities = [c.strip() for c in target_input.split(",") if c.strip()][:5]
        if not cities:
            print(f"{YELLOW}⚠️ No cities entered.{RESET}")
            return
        compare_cities(cities)
        return

    # Single location modes (1, 2, 3, 4)
    prompt_labels = {
        "1": "📍 Enter city or press Enter for My Location: ",
        "2": "🎒 Enter travel destination city or press Enter for My Location: ",
        "3": "🌾 Enter village / agricultural city or press Enter for My Location: ",
        "4": "🚨 Enter city to check severe alerts or press Enter for My Location: ",
    }

    if not target_input:
        target_input = input(f"\n{prompt_labels.get(mode, 'Enter city: ')}").strip()

    weather = None
    if target_input == "" or target_input.lower() in ("me", "gps", "location", "auto"):
        print(f"{CYAN}📡 Detecting your location...{RESET}")
        loc = detect_my_location()
        if not loc:
            print(f"{RED}❌ Could not auto-detect location. Please enter a city name manually.{RESET}")
            return
        weather = fetch_weather_by_coords(loc["name"], loc["country"], loc["lat"], loc["lon"])
    else:
        weather = fetch_city_weather(target_input)
        if weather is None:
            print(f"{RED}❌ City '{target_input}' not found. Please check spelling.{RESET}")
            return

    if mode == "2":
        show_travel_packer(weather)
    elif mode == "3":
        show_farmer_mode(weather)
    elif mode == "4":
        show_alert_mode(weather)
    else:
        show_single_city(weather)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    os.system("")  # Enable ANSI colors on Windows console
    print_banner()

    # Parse CLI flags if passed
    import argparse
    parser = argparse.ArgumentParser(description="SkyPlus Weather & Travel Advisor", add_help=False)
    parser.add_argument("cities", nargs="*", help="City names")
    parser.add_argument("--mode", "-m", choices=["1", "2", "3", "4", "5", "single", "pack", "farm", "alert", "compare"])
    parser.add_argument("--pack", "-p", action="store_true")
    parser.add_argument("--farm", "-f", action="store_true")
    parser.add_argument("--alert", "-a", action="store_true")
    parser.add_argument("--compare", "-c", action="store_true")

    args, unknown = parser.parse_known_args()

    # Determine mode from flags
    selected_mode = None
    if args.pack:
        selected_mode = "2"
    elif args.farm:
        selected_mode = "3"
    elif args.alert:
        selected_mode = "4"
    elif args.compare or len(args.cities) > 1:
        selected_mode = "5"
    elif args.mode:
        mode_map = {"single": "1", "pack": "2", "farm": "3", "alert": "4", "compare": "5"}
        selected_mode = mode_map.get(args.mode, args.mode)

    try:
        if args.cities:
            # Arguments provided directly
            city_arg = ",".join(args.cities)
            if selected_mode is None:
                selected_mode = "5" if len(args.cities) > 1 else "1"
            run_cli_mode(selected_mode, city_arg)
        elif selected_mode:
            run_cli_mode(selected_mode, "")
        else:
            # Interactive mode menu
            print_mode_menu()
            user_choice = input(f"👉 Select Mode (1-5) {DIM}[Default: 1]{RESET}: ").strip()
            if not user_choice or user_choice not in ("1", "2", "3", "4", "5"):
                user_choice = "1"
            run_cli_mode(user_choice, "")

    except NoInternetError as e:
        print(f"{RED}❌ No internet connection and no offline cache found. ({e}){RESET}")
    except Exception as e:
        print(f"{RED}❌ Unexpected error: {e}{RESET}")
