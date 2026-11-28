"""
Vercel Serverless Entrypoint for SkyPulse Weather
Exposes Starlette ASGI application with Neon PostgreSQL & Radar API.
"""
import sys
import os

# Add project root directory to sys.path
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from pwa_app import app
