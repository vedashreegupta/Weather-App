"""
Neon PostgreSQL & Database Persistence Layer for SkyPulse Weather
Supports Neon PostgreSQL with automatic schema migration, connection pooling,
search history, favorite locations, and distributed caching.
Falls back gracefully to SQLite if DATABASE_URL is not yet configured.
"""

import os
import json
import time
import tempfile
from datetime import datetime, timezone
from urllib.parse import urlparse

# Load .env if present
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

# Detect if psycopg2 is available
try:
    import psycopg2
    from psycopg2 import pool, extras
    PSYCOPG2_AVAILABLE = True
except ImportError:
    PSYCOPG2_AVAILABLE = False

import sqlite3

_PG_POOL = None
_DB_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if os.environ.get("VERCEL") or not os.access(_DB_BASE_DIR, os.W_OK):
    _LOCAL_SQLITE_PATH = os.path.join(tempfile.gettempdir(), "weather_local.db")
else:
    _LOCAL_SQLITE_PATH = os.path.join(_DB_BASE_DIR, "weather_local.db")


def is_neon_configured():
    """Check if a Neon PostgreSQL connection string is configured."""
    return bool(DATABASE_URL and ("neon.tech" in DATABASE_URL or "postgres" in DATABASE_URL))


def _normalize_db_url(url):
    """Normalize postgres:// to postgresql:// for psycopg2 compatibility."""
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    return url


def _get_pg_pool():
    global _PG_POOL
    if _PG_POOL is None and PSYCOPG2_AVAILABLE and is_neon_configured():
        try:
            norm_url = _normalize_db_url(DATABASE_URL)
            _PG_POOL = pool.SimpleConnectionPool(
                minconn=1,
                maxconn=10,
                dsn=norm_url,
                sslmode="require" if "neon.tech" in norm_url else "prefer",
                connect_timeout=8
            )
        except Exception as e:
            print(f"[Database] Warning: Could not connect to Neon PostgreSQL: {e}")
            _PG_POOL = None
    return _PG_POOL


def get_connection():
    """Return an active connection and boolean indicating if it's PostgreSQL."""
    pg_pool = _get_pg_pool()
    if pg_pool:
        try:
            conn = pg_pool.getconn()
            return conn, True
        except Exception:
            pass
    
    # Fallback to SQLite
    conn = sqlite3.connect(_LOCAL_SQLITE_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn, False


def release_connection(conn, is_pg):
    """Safely release connection back to pool or close sqlite."""
    if is_pg and _PG_POOL:
        try:
            _PG_POOL.putconn(conn)
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
    else:
        try:
            conn.close()
        except Exception:
            pass


def init_db():
    """Idempotent database initialization and schema migration."""
    conn, is_pg = get_connection()
    try:
        cur = conn.cursor()
        if is_pg:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS weather_search_history (
                    id SERIAL PRIMARY KEY,
                    city_name VARCHAR(255) NOT NULL,
                    country VARCHAR(255),
                    latitude DOUBLE PRECISION,
                    longitude DOUBLE PRECISION,
                    temp_c DOUBLE PRECISION,
                    condition VARCHAR(255),
                    aqi INTEGER,
                    searched_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS favorite_locations (
                    id SERIAL PRIMARY KEY,
                    city_name VARCHAR(255) NOT NULL,
                    country VARCHAR(255),
                    latitude DOUBLE PRECISION,
                    longitude DOUBLE PRECISION,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
                    CONSTRAINT unique_favorite UNIQUE (city_name, country)
                );

                CREATE TABLE IF NOT EXISTS weather_cache_entries (
                    cache_key VARCHAR(255) PRIMARY KEY,
                    payload JSONB NOT NULL,
                    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
                );
            """)
        else:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS weather_search_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    city_name TEXT NOT NULL,
                    country TEXT,
                    latitude REAL,
                    longitude REAL,
                    temp_c REAL,
                    condition TEXT,
                    aqi INTEGER,
                    searched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS favorite_locations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    city_name TEXT NOT NULL,
                    country TEXT,
                    latitude REAL,
                    longitude REAL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(city_name, country)
                );
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS weather_cache_entries (
                    cache_key TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    expires_at TIMESTAMP NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
        conn.commit()
        cur.close()
        provider = "Neon PostgreSQL" if is_pg else "SQLite Local Fallback"
        print(f"[Database] Initialized tables successfully via {provider}.")
        return True
    except Exception as e:
        print(f"[Database] Error initializing database: {e}")
        return False
    finally:
        release_connection(conn, is_pg)


def record_search(city_name, country="", lat=None, lon=None, temp_c=None, condition="", aqi=None):
    """Log a city weather search into history."""
    if not city_name:
        return False
    conn, is_pg = get_connection()
    try:
        cur = conn.cursor()
        query = """
            INSERT INTO weather_search_history (city_name, country, latitude, longitude, temp_c, condition, aqi)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """ if is_pg else """
            INSERT INTO weather_search_history (city_name, country, latitude, longitude, temp_c, condition, aqi)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """
        cur.execute(query, (city_name.title(), country, lat, lon, temp_c, condition, aqi))
        conn.commit()
        cur.close()
        return True
    except Exception as e:
        print(f"[Database] Error recording search: {e}")
        return False
    finally:
        release_connection(conn, is_pg)


def get_recent_searches(limit=8):
    """Retrieve recent unique searches from history."""
    conn, is_pg = get_connection()
    try:
        cur = conn.cursor()
        query = f"""
            SELECT city_name, country, latitude, longitude, temp_c, condition, aqi, searched_at
            FROM weather_search_history
            ORDER BY id DESC
            LIMIT {int(limit)}
        """
        cur.execute(query)
        rows = cur.fetchall()
        cur.close()
        results = []
        for r in rows:
            if is_pg:
                results.append({
                    "city": r[0], "country": r[1], "lat": r[2], "lon": r[3],
                    "temp_c": r[4], "condition": r[5], "aqi": r[6],
                    "timestamp": r[7].isoformat() if hasattr(r[7], "isoformat") else str(r[7])
                })
            else:
                results.append({
                    "city": r["city_name"], "country": r["country"], "lat": r["latitude"], "lon": r["longitude"],
                    "temp_c": r["temp_c"], "condition": r["condition"], "aqi": r["aqi"],
                    "timestamp": str(r["searched_at"])
                })
        return results
    except Exception as e:
        print(f"[Database] Error fetching recent searches: {e}")
        return []
    finally:
        release_connection(conn, is_pg)


def add_favorite(city_name, country="", lat=None, lon=None):
    """Add a city to favorites."""
    if not city_name:
        return False
    conn, is_pg = get_connection()
    try:
        cur = conn.cursor()
        if is_pg:
            query = """
                INSERT INTO favorite_locations (city_name, country, latitude, longitude)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (city_name, country) DO UPDATE SET latitude = EXCLUDED.latitude, longitude = EXCLUDED.longitude
            """
            cur.execute(query, (city_name.title(), country, lat, lon))
        else:
            query = """
                INSERT OR REPLACE INTO favorite_locations (city_name, country, latitude, longitude)
                VALUES (?, ?, ?, ?)
            """
            cur.execute(query, (city_name.title(), country, lat, lon))
        conn.commit()
        cur.close()
        return True
    except Exception as e:
        print(f"[Database] Error adding favorite: {e}")
        return False
    finally:
        release_connection(conn, is_pg)


def remove_favorite(city_name):
    """Remove a city from favorites."""
    conn, is_pg = get_connection()
    try:
        cur = conn.cursor()
        query = "DELETE FROM favorite_locations WHERE LOWER(city_name) = LOWER(%s)" if is_pg else "DELETE FROM favorite_locations WHERE LOWER(city_name) = LOWER(?)"
        cur.execute(query, (city_name.strip(),))
        conn.commit()
        cur.close()
        return True
    except Exception as e:
        print(f"[Database] Error removing favorite: {e}")
        return False
    finally:
        release_connection(conn, is_pg)


def get_favorites():
    """List all saved favorite locations."""
    conn, is_pg = get_connection()
    try:
        cur = conn.cursor()
        query = "SELECT city_name, country, latitude, longitude FROM favorite_locations ORDER BY id DESC"
        cur.execute(query)
        rows = cur.fetchall()
        cur.close()
        results = []
        for r in rows:
            if is_pg:
                results.append({"city": r[0], "country": r[1], "lat": r[2], "lon": r[3]})
            else:
                results.append({"city": r["city_name"], "country": r["country"], "lat": r["latitude"], "lon": r["longitude"]})
        return results
    except Exception as e:
        print(f"[Database] Error fetching favorites: {e}")
        return []
    finally:
        release_connection(conn, is_pg)


def get_db_cache(cache_key):
    """Retrieve cached payload from database if not expired."""
    conn, is_pg = get_connection()
    try:
        cur = conn.cursor()
        now = datetime.now(timezone.utc)
        if is_pg:
            cur.execute("SELECT payload FROM weather_cache_entries WHERE cache_key = %s AND expires_at > %s", (cache_key, now))
            row = cur.fetchone()
            cur.close()
            if row:
                return row[0] if isinstance(row[0], dict) else json.loads(row[0])
        else:
            cur.execute("SELECT payload FROM weather_cache_entries WHERE cache_key = ? AND expires_at > ?", (cache_key, now.isoformat()))
            row = cur.fetchone()
            cur.close()
            if row:
                return json.loads(row["payload"])
        return None
    except Exception:
        return None
    finally:
        release_connection(conn, is_pg)


def set_db_cache(cache_key, payload, ttl_seconds=600):
    """Save weather payload in database cache with TTL."""
    conn, is_pg = get_connection()
    try:
        cur = conn.cursor()
        expires = datetime.fromtimestamp(time.time() + ttl_seconds, tz=timezone.utc)
        if is_pg:
            query = """
                INSERT INTO weather_cache_entries (cache_key, payload, expires_at)
                VALUES (%s, %s, %s)
                ON CONFLICT (cache_key) DO UPDATE SET payload = EXCLUDED.payload, expires_at = EXCLUDED.expires_at
            """
            cur.execute(query, (cache_key, json.dumps(payload), expires))
        else:
            query = """
                INSERT OR REPLACE INTO weather_cache_entries (cache_key, payload, expires_at)
                VALUES (?, ?, ?)
            """
            cur.execute(query, (cache_key, json.dumps(payload), expires.isoformat()))
        conn.commit()
        cur.close()
        return True
    except Exception:
        return False
    finally:
        release_connection(conn, is_pg)


def get_db_status():
    """Return live status of database connectivity and metrics."""
    conn, is_pg = get_connection()
    try:
        cur = conn.cursor()
        t0 = time.time()
        cur.execute("SELECT 1")
        cur.fetchone()
        latency_ms = round((time.time() - t0) * 1000, 2)

        cur.execute("SELECT COUNT(*) FROM weather_search_history")
        history_cnt = cur.fetchone()[0]

        cur.execute("SELECT COUNT(*) FROM favorite_locations")
        fav_cnt = cur.fetchone()[0]

        cur.close()
        return {
            "connected": True,
            "provider": "Neon PostgreSQL" if is_pg else "SQLite Local Fallback",
            "is_neon": is_pg,
            "latency_ms": latency_ms,
            "database_url_configured": bool(DATABASE_URL),
            "stats": {
                "search_history_records": history_cnt,
                "favorites_saved": fav_cnt
            }
        }
    except Exception as e:
        return {
            "connected": False,
            "provider": "Neon PostgreSQL" if is_pg else "SQLite Local Fallback",
            "is_neon": is_pg,
            "error": str(e),
            "database_url_configured": bool(DATABASE_URL)
        }
    finally:
        release_connection(conn, is_pg)


# Auto-initialize on module load
try:
    init_db()
except Exception as _e:
    print(f"[Database] Auto-init notice: {_e}")
