"""
Vercel Serverless Entrypoint for SkyPulse Weather
Exposes Starlette ASGI application with Neon PostgreSQL & Radar API.
"""
from pwa_app import app
