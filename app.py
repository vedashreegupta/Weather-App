"""
Smart Weather & Travel Advisor - Glassmorphic Mobile & Desktop Web App
Powered by Open-Meteo (Free, No API Key Required)
"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components
import json
import urllib.parse
from weather import (
    NoInternetError,
    adjust_weather_day_night,
    c_to_f,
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


def fmt_temp(temp_c, unit="C"):
    """Format Celsius value in selected unit (°C or °F)."""
    val = c_to_f(temp_c) if unit == "F" else round(temp_c, 1)
    return f"{val}°{unit}"


def convert_val(temp_c, unit="C"):
    return c_to_f(temp_c) if unit == "F" else temp_c


@st.cache_data(ttl=600, show_spinner=False)
def cached_city_weather(city_key):
    return fetch_city_weather(city_key)


@st.cache_data(ttl=600, show_spinner=False)
def cached_coords_weather(lat_r, lon_r):
    city, country = reverse_geocode(lat_r, lon_r)
    return fetch_weather_by_coords(city, country, lat_r, lon_r)


@st.cache_data(ttl=600, show_spinner=False)
def cached_compare(cities_tuple):
    return fetch_multiple_cities(list(cities_tuple))


@st.cache_data(ttl=600, show_spinner=False)
def cached_ip_location():
    return detect_my_location()

st.set_page_config(
    page_title="SkyPlus Weather",
    page_icon="🌤️",
    layout="centered",
    initial_sidebar_state="expanded",
)


def get_theme_gradient(art_key="sun"):
    """Dynamic atmospheric background gradient matching current weather."""
    themes = {
        "sun": "radial-gradient(circle at 80% 10%, rgba(251, 191, 36, 0.22), transparent 45%), linear-gradient(160deg, #0b132b 0%, #1c2541 50%, #0f172a 100%)",
        "partly": "radial-gradient(circle at 80% 10%, rgba(56, 189, 248, 0.22), transparent 45%), linear-gradient(160deg, #0f172a 0%, #1e293b 55%, #0b1120 100%)",
        "cloud": "radial-gradient(circle at 70% 10%, rgba(148, 163, 184, 0.20), transparent 50%), linear-gradient(160deg, #111827 0%, #1f2937 55%, #0f172a 100%)",
        "rain": "radial-gradient(circle at 75% 15%, rgba(14, 165, 233, 0.25), transparent 50%), linear-gradient(160deg, #090d16 0%, #172554 55%, #0f172a 100%)",
        "storm": "radial-gradient(circle at 75% 15%, rgba(168, 85, 247, 0.25), transparent 50%), linear-gradient(160deg, #09090b 0%, #1e1b4b 55%, #0f172a 100%)",
        "fog": "radial-gradient(circle at 50% 10%, rgba(203, 213, 225, 0.18), transparent 55%), linear-gradient(160deg, #1e293b 0%, #334155 55%, #0f172a 100%)",
        "snow": "radial-gradient(circle at 80% 10%, rgba(186, 230, 253, 0.25), transparent 50%), linear-gradient(160deg, #0c4a6e 0%, #1e293b 55%, #0f172a 100%)",
    }
    return themes.get(art_key, themes["partly"])


def inject_css(bg_gradient):
    st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

#MainMenu, header, footer {{ visibility: hidden; height: 0; }}

html, body, [class*="css"] {{
  font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
  color: #f8fafc;
}}

.stApp {{
  background: {bg_gradient};
  background-attachment: fixed;
}}

.block-container {{
  padding: 1.2rem 1rem 3rem 1rem !important;
  max-width: 680px !important;
}}

/* App Top Bar */
.app-brand {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 14px;
}}
.brand-title {{
  font-size: 1.35rem;
  font-weight: 800;
  letter-spacing: -0.02em;
  background: linear-gradient(90deg, #ffffff 0%, #93c5fd 100%);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
}}
.brand-badge {{
  font-size: 0.72rem;
  font-weight: 600;
  padding: 4px 10px;
  border-radius: 999px;
  background: rgba(56, 189, 248, 0.14);
  border: 1px solid rgba(56, 189, 248, 0.35);
  color: #7dd3fc;
}}

/* Inputs & Buttons */
.stTextInput input {{
  background: rgba(255, 255, 255, 0.08) !important;
  border: 1px solid rgba(255, 255, 255, 0.16) !important;
  border-radius: 14px !important;
  color: #ffffff !important;
  padding: 10px 14px !important;
  font-size: 0.95rem !important;
}}
.stTextInput input:focus {{
  border-color: #60a5fa !important;
  box-shadow: 0 0 0 2px rgba(96, 165, 250, 0.25) !important;
}}
.stButton > button {{
  background: rgba(255, 255, 255, 0.08) !important;
  color: #f1f5f9 !important;
  border: 1px solid rgba(255, 255, 255, 0.15) !important;
  border-radius: 14px !important;
  min-height: 42px !important;
  font-weight: 600 !important;
  font-size: 0.88rem !important;
  transition: all 0.2s ease !important;
}}
.stButton > button:hover {{
  background: rgba(59, 130, 246, 0.28) !important;
  border-color: rgba(96, 165, 250, 0.55) !important;
  transform: translateY(-1px);
}}

/* Tabs */
.stTabs [data-baseweb="tab-list"] {{
  gap: 8px;
  background: rgba(255, 255, 255, 0.05);
  padding: 5px;
  border-radius: 16px;
  border: 1px solid rgba(255, 255, 255, 0.08);
}}
.stTabs [data-baseweb="tab"] {{
  border-radius: 12px;
  padding: 8px 16px;
  color: #94a3b8;
  font-weight: 600;
  flex: 1;
}}
.stTabs [aria-selected="true"] {{
  background: rgba(59, 130, 246, 0.28) !important;
  color: #ffffff !important;
}}
.stTabs [data-baseweb="tab-highlight"] {{ display: none; }}

/* Hero Weather Card */
.hero-glass {{
  background: linear-gradient(145deg, rgba(255, 255, 255, 0.11) 0%, rgba(255, 255, 255, 0.04) 100%);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
  border: 1px solid rgba(255, 255, 255, 0.18);
  border-radius: 24px;
  padding: 24px;
  margin: 14px 0;
  box-shadow: 0 20px 40px rgba(0, 0, 0, 0.32);
}}
.hero-top {{
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
}}
.city-name {{
  font-size: 1.45rem;
  font-weight: 800;
  color: #ffffff;
  letter-spacing: -0.02em;
}}
.city-sub {{
  font-size: 0.92rem;
  color: #cbd5e1;
  margin-top: 3px;
}}

.hero-icon-art {{
  display: flex;
  align-items: center;
  justify-content: center;
  width: 96px;
  height: 96px;
  flex-shrink: 0;
}}
.weather-art-svg {{
  width: 92px;
  height: 92px;
  overflow: visible;
  filter: drop-shadow(0 8px 24px rgba(0, 0, 0, 0.35));
}}
@keyframes sun-spin {{
  0% {{ transform: rotate(0deg); }}
  100% {{ transform: rotate(360deg); }}
}}
@keyframes cloud-drift {{
  0%, 100% {{ transform: translate(0, 0); }}
  50% {{ transform: translate(-5px, -3px); }}
}}
@keyframes cloud-back {{
  0%, 100% {{ transform: translate(0, 0); }}
  50% {{ transform: translate(4px, 2px); }}
}}
@keyframes rain-streak {{
  0% {{ opacity: 0; transform: translateY(-8px) rotate(-15deg); }}
  30% {{ opacity: 1; }}
  100% {{ opacity: 0; transform: translateY(16px) rotate(-15deg); }}
}}
@keyframes lightning-flash {{
  0%, 88%, 94%, 100% {{ opacity: 0; transform: scale(0.95); }}
  90%, 92% {{ opacity: 1; transform: scale(1.05); filter: drop-shadow(0 0 12px #fef08a); }}
}}
@keyframes snow-flake {{
  0% {{ opacity: 0; transform: translateY(-6px) translateX(-2px); }}
  50% {{ opacity: 1; }}
  100% {{ opacity: 0; transform: translateY(14px) translateX(3px); }}
}}
@keyframes fog-drift {{
  0%, 100% {{ transform: translateX(-4px); }}
  50% {{ transform: translateX(5px); }}
}}

.stat-tile {{
  transition: transform 0.2s cubic-bezier(0.16, 1, 0.3, 1), box-shadow 0.2s, border-color 0.2s;
}}
.stat-tile:hover {{
  transform: translateY(-3px);
  border-color: rgba(96, 165, 250, 0.45);
  box-shadow: 0 10px 24px rgba(0, 0, 0, 0.3);
}}

.hero-icon {{
  font-size: 3.8rem;
  line-height: 1;
  filter: drop-shadow(0 6px 16px rgba(255, 255, 255, 0.22));
}}
.hero-temp {{
  font-size: 4rem;
  font-weight: 800;
  line-height: 1;
  letter-spacing: -0.04em;
  margin: 14px 0 6px 0;
  background: linear-gradient(180deg, #ffffff 25%, #bae6fd 100%);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
}}
.hero-feels {{
  font-size: 0.9rem;
  color: #94a3b8;
  font-weight: 500;
}}

/* 2x3 Glass Metric Tiles */
.tile-grid {{
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 10px;
  margin: 12px 0;
}}
@media (min-width: 540px) {{
  .tile-grid {{ grid-template-columns: repeat(3, 1fr); }}
}}
.stat-tile {{
  background: rgba(255, 255, 255, 0.06);
  backdrop-filter: blur(12px);
  border: 1px solid rgba(255, 255, 255, 0.11);
  border-radius: 18px;
  padding: 14px;
}}
.stat-label {{
  font-size: 0.74rem;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: #94a3b8;
  font-weight: 600;
}}
.stat-val {{
  font-size: 1.25rem;
  font-weight: 700;
  color: #f8fafc;
  margin-top: 4px;
}}
.mini-bar-bg {{
  height: 5px;
  background: rgba(255, 255, 255, 0.1);
  border-radius: 99px;
  margin-top: 8px;
  overflow: hidden;
}}
.mini-bar-fill {{
  height: 100%;
  border-radius: 99px;
}}

/* Advisory & Alert Banners */
.advice-banner {{
  border-radius: 16px;
  padding: 13px 16px;
  margin: 8px 0;
  font-size: 0.94rem;
  font-weight: 600;
  display: flex;
  align-items: center;
  gap: 10px;
  backdrop-filter: blur(10px);
}}
.advice-ok {{
  background: rgba(34, 197, 94, 0.14);
  border: 1px solid rgba(34, 197, 94, 0.35);
  color: #bbf7d0;
}}
.advice-warn {{
  background: rgba(56, 189, 248, 0.16);
  border: 1px solid rgba(56, 189, 248, 0.4);
  color: #bae6fd;
}}
.advice-alert {{
  background: rgba(239, 68, 68, 0.16);
  border: 1px solid rgba(239, 68, 68, 0.42);
  color: #fecaca;
}}

/* Hourly Horizontal Scroll Strip */
.section-hdr {{
  font-size: 0.95rem;
  font-weight: 700;
  color: #e2e8f0;
  margin: 18px 0 10px 0;
  letter-spacing: 0.01em;
}}
.hour-strip {{
  display: flex;
  gap: 10px;
  overflow-x: auto;
  padding-bottom: 6px;
}}
.hour-pill {{
  flex: 1;
  min-width: 82px;
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(255, 255, 255, 0.11);
  border-radius: 18px;
  padding: 12px 8px;
  text-align: center;
}}
.hour-time {{ font-size: 0.78rem; color: #94a3b8; font-weight: 600; }}
.hour-icon {{ font-size: 1.55rem; margin: 6px 0; }}
.hour-temp {{ font-size: 1.05rem; font-weight: 700; color: #ffffff; }}
.hour-rain {{ font-size: 0.75rem; color: #38bdf8; font-weight: 600; margin-top: 3px; }}

/* Comparison City Cards */
.cmp-card {{
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 18px;
  padding: 14px 16px;
  margin-bottom: 10px;
}}
.cmp-top {{
  display: flex;
  justify-content: space-between;
  align-items: center;
}}
.cmp-meta {{
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 8px;
  font-size: 0.84rem;
  color: #cbd5e1;
}}
.tag-pill {{
  padding: 3px 9px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.08);
  font-size: 0.78rem;
  font-weight: 600;
}}

/* Mode Cards & Checklists */
.mode-card {{
  background: rgba(255, 255, 255, 0.06);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 20px;
  padding: 16px 18px;
  margin: 10px 0;
}}
.mode-title {{
  font-size: 1.05rem;
  font-weight: 700;
  color: #ffffff;
  display: flex;
  align-items: center;
  gap: 8px;
}}
.checklist-item {{
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 8px 0;
  font-size: 0.92rem;
  color: #e2e8f0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
}}
.checklist-item:last-child {{
  border-bottom: none;
}}
.check-icon {{
  color: #38bdf8;
  font-weight: 700;
  font-size: 1rem;
}}
.badge-status {{
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 0.74rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}}
.badge-pause {{ background: rgba(239, 68, 68, 0.22); border: 1px solid rgba(239, 68, 68, 0.5); color: #fca5a5; }}
.badge-irrigate {{ background: rgba(234, 179, 8, 0.22); border: 1px solid rgba(234, 179, 8, 0.5); color: #fde047; }}
.badge-normal {{ background: rgba(34, 197, 94, 0.22); border: 1px solid rgba(34, 197, 94, 0.5); color: #86efac; }}
.badge-ideal {{ background: rgba(34, 197, 94, 0.22); border: 1px solid rgba(34, 197, 94, 0.5); color: #86efac; }}
.badge-caution {{ background: rgba(245, 158, 11, 0.22); border: 1px solid rgba(245, 158, 11, 0.5); color: #fcd34d; }}

/* Sidebar Glassmorphic Styling */
[data-testid="stSidebar"] {{
  background: rgba(11, 19, 43, 0.90) !important;
  backdrop-filter: blur(24px) !important;
  -webkit-backdrop-filter: blur(24px) !important;
  border-right: 1px solid rgba(255, 255, 255, 0.12) !important;
}}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {{
  color: #e2e8f0;
}}
[data-testid="stSidebar"] .stRadio label {{
  color: #cbd5e1 !important;
  font-weight: 600 !important;
  font-size: 0.94rem !important;
  padding: 8px 12px !important;
  border-radius: 12px !important;
  transition: all 0.2s ease !important;
}}
[data-testid="stSidebar"] .stRadio label:hover {{
  background: rgba(255, 255, 255, 0.08) !important;
}}
</style>
""", unsafe_allow_html=True)


def aqi_info(aqi, lang="en"):
    if aqi is None:
        return "N/A", "#94a3b8"
    lang = (lang or "en").lower()
    meta = {
        "hi": [(50, "उत्कृष्ट (Good)", "#22c55e"), (100, "मध्यम (Moderate)", "#eab308"), (150, "संवेदनशील (Sensitive)", "#f97316"), (200, "अस्वस्थ (Unhealthy)", "#ef4444"), (999, "खतरनाक (Hazardous)", "#a855f7")],
        "mr": [(50, "उत्तम (Good)", "#22c55e"), (100, "मध्यम (Moderate)", "#eab308"), (150, "संवेदनशील (Sensitive)", "#f97316"), (200, "अस्वच्छ (Unhealthy)", "#ef4444"), (999, "धोकादायक (Hazardous)", "#a855f7")],
        "es": [(50, "Buena (Good)", "#22c55e"), (100, "Moderada (Moderate)", "#eab308"), (150, "Sensible (Sensitive)", "#f97316"), (200, "Dañina (Unhealthy)", "#ef4444"), (999, "Peligrosa (Hazardous)", "#a855f7")],
        "bn": [(50, "উত্তম (Good)", "#22c55e"), (100, "মাঝারি (Moderate)", "#eab308"), (150, "সংবেদনশীল (Sensitive)", "#f97316"), (200, "অস্বাস্থ্যকর (Unhealthy)", "#ef4444"), (999, "বিপজ্জনক (Hazardous)", "#a855f7")],
        "gu": [(50, "ઉત્તમ (Good)", "#22c55e"), (100, "મધ્યમ (Moderate)", "#eab308"), (150, "સંવેદનશીલ (Sensitive)", "#f97316"), (200, "અસ્વસ્થ (Unhealthy)", "#ef4444"), (999, "જોખમી (Hazardous)", "#a855f7")],
        "en": [(50, "Good", "#22c55e"), (100, "Moderate", "#eab308"), (150, "Sensitive", "#f97316"), (200, "Unhealthy", "#ef4444"), (999, "Hazardous", "#a855f7")],
    }
    levels = meta.get(lang, meta["en"])
    for threshold, label, color in levels:
        if aqi <= threshold:
            return f"{aqi} • {label}", color
    return f"{aqi} • Hazardous", "#a855f7"


def uv_label(uv, lang="en"):
    if uv is None:
        return "N/A"
    lang = (lang or "en").lower()
    lbls = {
        "hi": ["कम (Low)", "मध्यम (Moderate)", "उच्च (High)", "अत्यधिक उच्च (Very High)"],
        "mr": ["कमी (Low)", "मध्यम (Moderate)", "जास्त (High)", "अति तीव्र (Very High)"],
        "es": ["Bajo (Low)", "Moderado (Moderate)", "Alto (High)", "Muy Alto (Very High)"],
        "bn": ["কম (Low)", "মাঝারি (Moderate)", "উচ্চ (High)", "খুব উচ্চ (Very High)"],
        "gu": ["ઓછો (Low)", "મધ્યમ (Moderate)", "વધુ (High)", "અતિ વધુ (Very High)"],
        "en": ["Low", "Moderate", "High", "Very High"],
    }
    cur = lbls.get(lang, lbls["en"])
    if uv < 3:
        return f"{uv} • {cur[0]}"
    if uv < 6:
        return f"{uv} • {cur[1]}"
    if uv < 8:
        return f"{uv} • {cur[2]}"
    return f"{uv} • {cur[3]}"



def render_voice_tts(text_to_speak, lang="en"):
    """Render a lightweight Web Speech API voice readout button."""
    btn_lbls = {
        "hi": ("बोलकर सुनें", "बोलना बंद करें"),
        "mr": ("ऐका (आवाज)", "थांबवा"),
        "es": ("Escuchar Clima", "Detener"),
        "bn": ("আবহাওয়া শুনুন", "থামান"),
        "gu": ("હવામાન સાંભળો", "બંધ કરો"),
        "en": ("Listen Weather", "Stop"),
    }
    btn_txt, stop_txt = btn_lbls.get(lang, btn_lbls["en"])
    clean_text = text_to_speak.replace('"', '\"').replace("\n", " ").replace("•", "-")
    lang_codes = {
        "hi": "hi-IN",
        "mr": "mr-IN",
        "es": "es-ES",
        "bn": "bn-IN",
        "gu": "gu-IN",
        "en": "en-US",
    }
    voice_lang = lang_codes.get(lang, "en-US")
    components.html(
        f"""
        <div style="margin: 4px 0 6px 0;">
          <button id="ttsBtn" onclick="toggleSpeech()" style="
            background: rgba(56, 189, 248, 0.16);
            border: 1px solid rgba(56, 189, 248, 0.45);
            color: #7dd3fc;
            padding: 8px 16px;
            border-radius: 12px;
            font-weight: 700;
            font-size: 0.88rem;
            cursor: pointer;
            font-family: -apple-system, BlinkMacSystemFont, sans-serif;
            display: inline-flex;
            align-items: center;
            gap: 6px;
            box-shadow: 0 4px 12px rgba(56, 189, 248, 0.15);
            transition: all 0.2s ease;
          ">
            <span id="ttsIcon">🔊</span> <span id="ttsText">{btn_txt}</span>
          </button>
        </div>
        <script>
          let speaking = false;
          function toggleSpeech() {{
            if (!('speechSynthesis' in window)) {{
              alert('Speech Synthesis not supported in this browser.');
              return;
            }}
            if (speaking) {{
              window.speechSynthesis.cancel();
              speaking = false;
              document.getElementById('ttsIcon').textContent = '🔊';
              document.getElementById('ttsText').textContent = '{btn_txt}';
              return;
            }}
            window.speechSynthesis.cancel();
            const text = "{clean_text}";
            const u = new SpeechSynthesisUtterance(text);
            u.lang = '{voice_lang}';
            u.rate = 0.95;
            u.onstart = () => {{
              speaking = true;
              document.getElementById('ttsIcon').textContent = '⏹️';
              document.getElementById('ttsText').textContent = '{stop_txt}';
            }};
            u.onend = u.onerror = () => {{
              speaking = false;
              document.getElementById('ttsIcon').textContent = '🔊';
              document.getElementById('ttsText').textContent = '{btn_txt}';
            }};
            window.speechSynthesis.speak(u);
          }}
        </script>
        """,
        height=48,
    )


def render_whatsapp_share(share_text, lang="en"):
    """Render a 1-click WhatsApp share link."""
    wa_lbls = {
        "hi": "WhatsApp पर शेयर करें",
        "mr": "WhatsApp वर शेअर करा",
        "es": "Compartir en WhatsApp",
        "bn": "WhatsApp এ শেয়ার করুন",
        "gu": "WhatsApp પર શેર કરો",
        "en": "Share on WhatsApp",
    }
    btn_lbl = wa_lbls.get(lang, wa_lbls["en"])
    wa_svg = '<svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" style="flex-shrink:0;"><path d="M20.52 3.48A11.86 11.86 0 0 0 12.06 0C5.49 0 .16 5.33.16 11.9c0 2.1.55 4.15 1.59 5.96L0 24l6.33-1.66a11.87 11.87 0 0 0 5.73 1.46h.01c6.57 0 11.9-5.33 11.9-11.9 0-3.18-1.24-6.17-3.45-8.42zM12.07 21.8h-.01a9.87 9.87 0 0 1-5.03-1.38l-.36-.21-3.76.99 1-3.66-.24-.38a9.85 9.85 0 0 1-1.51-5.26c0-5.45 4.44-9.89 9.9-9.89 2.64 0 5.12 1.03 6.99 2.9a9.82 9.82 0 0 1 2.9 6.99c0 5.45-4.44 9.9-9.88 9.9zm5.43-7.41c-.3-.15-1.76-.87-2.03-.97-.27-.1-.47-.15-.67.15-.2.3-.77.97-.94 1.17-.17.2-.35.22-.65.07-.3-.15-1.26-.46-2.4-1.48-.89-.79-1.49-1.77-1.66-2.07-.17-.3-.02-.46.13-.61.13-.13.3-.35.45-.52.15-.17.2-.3.3-.5.1-.2.05-.37-.02-.52-.07-.15-.67-1.62-.92-2.22-.24-.58-.49-.5-.67-.51h-.57c-.2 0-.52.07-.79.37-.27.3-1.04 1.02-1.04 2.48 0 1.46 1.07 2.88 1.22 3.08.15.2 2.1 3.21 5.09 4.5.71.31 1.27.49 1.7.63.71.23 1.36.2 1.87.12.57-.08 1.76-.72 2.01-1.41.25-.7.25-1.29.17-1.41-.07-.13-.27-.2-.57-.35z"/></svg>'
    encoded = urllib.parse.quote(share_text)
    wa_url = f"https://api.whatsapp.com/send?text={encoded}"
    st.markdown(
        f"""
        <div style="margin: 6px 0 12px 0;">
          <a href="{wa_url}" target="_blank" style="
            display: inline-flex;
            align-items: center;
            gap: 8px;
            background: linear-gradient(135deg, #25D366 0%, #128C7E 100%);
            color: #ffffff;
            font-weight: 700;
            font-size: 0.88rem;
            padding: 8px 18px;
            border-radius: 12px;
            text-decoration: none;
            box-shadow: 0 4px 14px rgba(37, 211, 102, 0.35);
          ">
            {wa_svg} <span>{btn_lbl}</span>
          </a>
        </div>
        """,
        unsafe_allow_html=True,
    )



def render_browser_notification_button(w, lang="en"):
    """Render 1-click Browser Push / Alert Notifications enabler."""
    is_hi = lang == "hi"
    btn_lbl = "🔔 आपातकालीन मौसम अलर्ट चालू करें" if is_hi else "🔔 Enable Weather Alert Notifications"
    alerts_count = len(w.get("alerts", []))
    city = w.get("name", "Current City")
    components.html(
        f"""
        <div style="margin: 4px 0 10px 0;">
          <button id="alertPermBtn" onclick="requestAlertPermission()" style="
            background: rgba(234, 179, 8, 0.15);
            border: 1px solid rgba(234, 179, 8, 0.45);
            color: #fde047;
            padding: 8px 16px;
            border-radius: 12px;
            font-weight: 700;
            font-size: 0.88rem;
            cursor: pointer;
            font-family: -apple-system, BlinkMacSystemFont, sans-serif;
            display: inline-flex;
            align-items: center;
            gap: 6px;
            transition: all 0.2s ease;
          ">
            <span>🔔</span> <span id="alertPermText">{btn_lbl}</span>
          </button>
        </div>
        <script>
          function requestAlertPermission() {{
            if (!('Notification' in window)) {{
              alert('Notifications are not supported in this browser.');
              return;
            }}
            Notification.requestPermission().then(function(perm) {{
              if (perm === 'granted') {{
                document.getElementById('alertPermText').textContent = '✅ Notifications Active';
                document.getElementById('alertPermBtn').style.borderColor = '#22c55e';
                document.getElementById('alertPermBtn').style.color = '#86efac';
                new Notification('🌤️ SkyPlus Weather Alerts Enabled', {{
                  body: 'You will receive desktop alerts for severe weather and storms in {city}.',
                  icon: '/icon.svg'
                }});
              }}
            }});
          }}
        </script>
        """,
        height=48,
    )


def render_radar_map(w, lang="en"):
    """Render Leaflet map with RainViewer Doppler Radar and Windy-style animated Wind Streamlines."""
    lat = w.get("lat", 18.5204)
    lon = w.get("lon", 73.8567)
    city_name = w.get("name", "City")
    wind_speed = w.get("wind", 14)
    wind_dir = w.get("wind_dir", 240)
    wind_card = w.get("wind_cardinal", "WSW")
    is_hi = lang == "hi"

    title_txt = "🗺️ लाइव बादलों व हवा के रुख का रडar (Radar & Wind)" if is_hi else "🗺️ Live Radar & Wind Streamlines"
    sub_txt = (
        f"📍 {city_name} • लाइव डॉपलर बारिश + हवा का रुख व कण गति (Windy-style Streamlines)"
        if is_hi else
        f"📍 {city_name} • Live Doppler Precipitation Radar & Animated Wind Streamlines"
    )

    st.markdown(f"""
<div class="hero-glass" style="margin-bottom:12px;">
<div style="font-size:1.35rem; font-weight:800; color:#fff;">{title_txt}</div>
<div style="font-size:0.92rem; color:#cbd5e1; margin-top:2px;">{sub_txt}</div>
</div>
""", unsafe_allow_html=True)

    radar_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8" />
      <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
      <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
      <style>
        body {{ margin: 0; padding: 0; background: #0b1120; font-family: -apple-system, BlinkMacSystemFont, sans-serif; }}
        #radarContainer {{ position: relative; width: 100%; height: 480px; border-radius: 18px; overflow: hidden; border: 1px solid rgba(255,255,255,0.15); }}
        #map {{ width: 100%; height: 100%; }}
        .top-layer-bar {{
          position: absolute; top: 12px; left: 12px;
          display: flex; gap: 6px; z-index: 1000;
        }}
        .layer-btn {{
          background: rgba(15, 23, 42, 0.88); backdrop-filter: blur(10px);
          border: 1px solid rgba(255,255,255,0.2); color: #cbd5e1;
          border-radius: 10px; padding: 6px 12px; font-size: 0.8rem; font-weight: 700; cursor: pointer;
        }}
        .layer-btn.active {{
          background: rgba(56, 189, 248, 0.35); border-color: #38bdf8; color: #fff;
        }}
        .wind-info-pill {{
          position: absolute; top: 12px; right: 12px;
          background: rgba(15, 23, 42, 0.88); backdrop-filter: blur(10px);
          border: 1px solid rgba(56, 189, 248, 0.4); border-radius: 12px;
          padding: 6px 14px; font-size: 0.82rem; color: #7dd3fc; z-index: 1000; font-weight: 700;
        }}
        .radar-bar {{
          position: absolute; bottom: 12px; left: 12px; right: 12px;
          background: rgba(15, 23, 42, 0.88); backdrop-filter: blur(12px);
          border: 1px solid rgba(255,255,255,0.18); border-radius: 14px;
          padding: 8px 14px; display: flex; align-items: center; justify-content: space-between;
          z-index: 1000; color: #f1f5f9; font-size: 0.85rem;
        }}
        .radar-btn {{
          background: rgba(56, 189, 248, 0.22); border: 1px solid rgba(56, 189, 248, 0.45);
          color: #7dd3fc; border-radius: 10px; padding: 5px 12px; cursor: pointer; font-weight: 700;
        }}
        .radar-legend {{
          display: flex; align-items: center; gap: 4px; font-size: 0.75rem; color: #94a3b8;
        }}
        .leg-box {{ width: 14px; height: 8px; border-radius: 2px; }}
      </style>
    </head>
    <body>
      <div id="radarContainer">
        <div id="map"></div>
        <canvas id="windCanvas" style="position:absolute; top:0; left:0; width:100%; height:100%; pointer-events:none; z-index:450;"></canvas>
        <div class="top-layer-bar">
          <button id="btn_rain" class="layer-btn" onclick="setMode('rain')">🌧️ Rain</button>
          <button id="btn_wind" class="layer-btn" onclick="setMode('wind')">💨 Wind</button>
          <button id="btn_both" class="layer-btn active" onclick="setMode('both')">🌀 Both</button>
        </div>
        <div class="wind-info-pill">
          💨 Wind: <b>{wind_speed} km/h</b> • <b>{wind_card} ({wind_dir}°)</b>
        </div>
        <div class="radar-bar">
          <button class="radar-btn" id="playBtn" onclick="togglePlay()">⏸️ Pause</button>
          <div id="timeLabel" style="font-weight:600; color:#38bdf8;">Loading radar...</div>
          <div class="radar-legend">
            <span>Light</span>
            <div class="leg-box" style="background:#00e5ff;"></div>
            <div class="leg-box" style="background:#00a3e0;"></div>
            <div class="leg-box" style="background:#ffb300;"></div>
            <div class="leg-box" style="background:#e53935;"></div>
            <span>Heavy</span>
          </div>
        </div>
      </div>
      <script>
        const map = L.map('map', {{ zoomControl: true }}).setView([{lat}, {lon}], 7);
        L.tileLayer('https://{{s}}.basemaps.cartocdn.com/dark_all/{{z}}/{{x}}/{{y}}{{r}}.png', {{
          attribution: '&copy; CartoDB & RainViewer',
          subdomains: 'abcd',
          maxZoom: 19
        }}).addTo(map);

        L.circleMarker([{lat}, {lon}], {{
          radius: 8,
          fillColor: '#38bdf8',
          color: '#ffffff',
          weight: 2,
          opacity: 1,
          fillOpacity: 0.9
        }}).addTo(map).bindPopup("<b>{city_name}</b>").openPopup();

        let radarLayers = [];
        let radarFrames = [];
        let curFrame = 0;
        let isPlaying = true;
        let timer = null;
        let currentMode = "both";

        // Wind Streamline Canvas
        const canvas = document.getElementById("windCanvas");
        const ctx = canvas.getContext("2d");
        function resizeCanvas() {{
          canvas.width = canvas.parentElement.clientWidth;
          canvas.height = canvas.parentElement.clientHeight;
        }}
        resizeCanvas();
        window.addEventListener("resize", resizeCanvas);

        const wSpeed = {wind_speed};
        const wDir = {wind_dir};
        const rad = (wDir + 180) * Math.PI / 180;
        const spdMult = Math.max(1.2, Math.min(wSpeed / 5, 5.5));
        const vx = Math.sin(rad) * spdMult;
        const vy = -Math.cos(rad) * spdMult;

        const particles = [];
        for (let i = 0; i < 110; i++) {{
          particles.push({{
            x: Math.random() * (canvas.width || 400),
            y: Math.random() * (canvas.height || 460),
            age: Math.floor(Math.random() * 50),
            maxAge: 35 + Math.floor(Math.random() * 45)
          }});
        }}

        function drawWind() {{
          if (currentMode === "rain") {{
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            requestAnimationFrame(drawWind);
            return;
          }}
          ctx.fillStyle = "rgba(11, 17, 32, 0.20)";
          ctx.fillRect(0, 0, canvas.width, canvas.height);

          const col = wSpeed > 28 ? "#f97316" : (wSpeed > 14 ? "#34d399" : "#38bdf8");
          ctx.strokeStyle = col;
          ctx.lineWidth = 1.9;
          ctx.lineCap = "round";

          particles.forEach(p => {{
            const oldX = p.x;
            const oldY = p.y;
            const turb = Math.sin(p.age * 0.12) * 0.7;
            p.x += vx + turb;
            p.y += vy + turb * 0.4;
            p.age++;

            ctx.beginPath();
            ctx.moveTo(oldX, oldY);
            ctx.lineTo(p.x, p.y);
            ctx.stroke();

            if (p.x < 0 || p.x > canvas.width || p.y < 0 || p.y > canvas.height || p.age > p.maxAge) {{
              p.x = Math.random() * canvas.width;
              p.y = Math.random() * canvas.height;
              p.age = 0;
              p.maxAge = 35 + Math.floor(Math.random() * 45);
            }}
          }});
          requestAnimationFrame(drawWind);
        }}
        drawWind();

        function setMode(m) {{
          currentMode = m;
          document.querySelectorAll(".layer-btn").forEach(b => b.classList.remove("active"));
          document.getElementById("btn_" + m).classList.add("active");
          const op = (m === "wind") ? 0 : (m === "both" ? 0.65 : 0.85);
          radarLayers.forEach((l, i) => {{
            l.setOpacity(i === curFrame ? op : 0);
          }});
        }}

        fetch("https://api.rainviewer.com/public/weather-maps.json")
          .then(r => r.json())
          .then(data => {{
            const host = data.host || "https://tilecache.rainviewer.com";
            const past = data.radar && data.radar.past ? data.radar.past : [];
            const now = data.radar && data.radar.nowcast ? data.radar.nowcast : [];
            radarFrames = [...past, ...now];
            if (!radarFrames.length) {{
              document.getElementById("timeLabel").textContent = "Live Radar Active";
              return;
            }}

            radarLayers = radarFrames.map(f => {{
              return L.tileLayer(host + f.path + '/256/{{z}}/{{x}}/{{y}}/2/1_1.png', {{
                opacity: 0,
                zIndex: 500
              }}).addTo(map);
            }});

            showFrame(radarFrames.length - 1);
            startAnimation();
          }})
          .catch(() => {{
            document.getElementById("timeLabel").textContent = "Satellite Offline";
          }});

        function showFrame(idx) {{
          const op = (currentMode === "wind") ? 0 : (currentMode === "both" ? 0.65 : 0.85);
          radarLayers.forEach((l, i) => l.setOpacity(i === idx ? op : 0));
          curFrame = idx;
          const f = radarFrames[idx];
          if (f) {{
            const d = new Date(f.time * 1000);
            const timeStr = d.toLocaleTimeString([], {{ hour: '2-digit', minute: '2-digit' }});
            const isNowcast = idx >= (radarFrames.length - 3);
            document.getElementById("timeLabel").textContent = (isNowcast ? "🔮 Forecast " : "📡 Past ") + timeStr;
          }}
        }}

        function startAnimation() {{
          if (timer) clearInterval(timer);
          timer = setInterval(() => {{
            if (!isPlaying || !radarFrames.length) return;
            const next = (curFrame + 1) % radarFrames.length;
            showFrame(next);
          }}, 850);
        }}

        function togglePlay() {{
          isPlaying = !isPlaying;
          document.getElementById("playBtn").textContent = isPlaying ? "⏸️ Pause" : "▶️ Play";
        }}
      </script>
    </body>
    </html>
    """
    components.html(radar_html, height=500)



def render_animated_weather_art(art_key="partly"):
    """Generate sleek animated Apple Weather-style pure SVG vector art."""
    key = str(art_key or "partly").lower()
    if key == "sun":
        return """<svg class="weather-art-svg" viewBox="0 0 100 100">
  <defs>
    <radialGradient id="sunGradPy" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#fef08a"/>
      <stop offset="65%" stop-color="#f59e0b"/>
      <stop offset="100%" stop-color="#ea580c"/>
    </radialGradient>
    <filter id="sunGlowPy" x="-20%" y="-20%" width="140%" height="140%">
      <feGaussianBlur stdDeviation="4" result="blur"/>
      <feComposite in="SourceGraphic" in2="blur" operator="over"/>
    </filter>
  </defs>
  <g>
    <line x1="50" y1="12" x2="50" y2="20" stroke="#fbbf24" stroke-width="4" stroke-linecap="round"/>
    <line x1="50" y1="80" x2="50" y2="88" stroke="#fbbf24" stroke-width="4" stroke-linecap="round"/>
    <line x1="12" y1="50" x2="20" y2="50" stroke="#fbbf24" stroke-width="4" stroke-linecap="round"/>
    <line x1="80" y1="50" x2="88" y2="50" stroke="#fbbf24" stroke-width="4" stroke-linecap="round"/>
    <line x1="23" y1="23" x2="29" y2="29" stroke="#fbbf24" stroke-width="4" stroke-linecap="round"/>
    <line x1="71" y1="71" x2="77" y2="77" stroke="#fbbf24" stroke-width="4" stroke-linecap="round"/>
    <line x1="23" y1="77" x2="29" y2="71" stroke="#fbbf24" stroke-width="4" stroke-linecap="round"/>
    <line x1="71" y1="29" x2="77" y2="23" stroke="#fbbf24" stroke-width="4" stroke-linecap="round"/>
  </g>
  <circle cx="50" cy="50" r="22" fill="url(#sunGradPy)" filter="url(#sunGlowPy)"/>
</svg>"""
    elif key == "rain":
        return """<svg class="weather-art-svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="rainCloudPy" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#64748b"/>
      <stop offset="100%" stop-color="#334155"/>
    </linearGradient>
  </defs>
  <path d="M 30 55 A 14 14 0 0 1 54 44 A 18 18 0 0 1 76 52 A 12 12 0 0 1 72 68 L 30 68 A 12 12 0 0 1 30 55 Z" fill="url(#rainCloudPy)" style="animation: cloud-drift 4s ease-in-out infinite;"/>
  <line x1="36" y1="72" x2="30" y2="86" stroke="#38bdf8" stroke-width="3" stroke-linecap="round" style="animation: rain-streak 1.1s linear infinite;"/>
  <line x1="50" y1="72" x2="44" y2="86" stroke="#38bdf8" stroke-width="3" stroke-linecap="round" style="animation: rain-streak 1.1s linear infinite 0.35s;"/>
  <line x1="64" y1="72" x2="58" y2="86" stroke="#38bdf8" stroke-width="3" stroke-linecap="round" style="animation: rain-streak 1.1s linear infinite 0.7s;"/>
</svg>"""
    elif key == "storm":
        return """<svg class="weather-art-svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="stormCloudPy" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#475569"/>
      <stop offset="100%" stop-color="#1e1b4b"/>
    </linearGradient>
  </defs>
  <path d="M 30 52 A 14 14 0 0 1 54 41 A 18 18 0 0 1 76 49 A 12 12 0 0 1 72 65 L 30 65 A 12 12 0 0 1 30 52 Z" fill="url(#stormCloudPy)" style="animation: cloud-drift 3.5s ease-in-out infinite;"/>
  <polygon points="48,56 40,71 49,71 43,87 62,67 52,67 60,56" fill="#fde047" style="animation: lightning-flash 3.2s infinite;"/>
</svg>"""
    elif key == "snow":
        return """<svg class="weather-art-svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="snowCloudPy" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#94a3b8"/>
      <stop offset="100%" stop-color="#475569"/>
    </linearGradient>
  </defs>
  <path d="M 30 52 A 14 14 0 0 1 54 41 A 18 18 0 0 1 76 49 A 12 12 0 0 1 72 65 L 30 65 A 12 12 0 0 1 30 52 Z" fill="url(#snowCloudPy)" style="animation: cloud-drift 4s ease-in-out infinite;"/>
  <circle cx="36" cy="74" r="3" fill="#bae6fd" style="animation: snow-flake 2s ease-in-out infinite;"/>
  <circle cx="50" cy="76" r="3.5" fill="#bae6fd" style="animation: snow-flake 2s ease-in-out infinite 0.65s;"/>
  <circle cx="64" cy="74" r="3" fill="#bae6fd" style="animation: snow-flake 2s ease-in-out infinite 1.3s;"/>
</svg>"""
    elif key == "fog":
        return """<svg class="weather-art-svg" viewBox="0 0 100 100">
  <rect x="22" y="38" width="56" height="6" rx="3" fill="#cbd5e1" opacity="0.8" style="animation: fog-drift 4s ease-in-out infinite;"/>
  <rect x="18" y="50" width="64" height="6" rx="3" fill="#94a3b8" opacity="0.7" style="animation: fog-drift 4s ease-in-out infinite 0.8s;"/>
  <rect x="26" y="62" width="48" height="6" rx="3" fill="#cbd5e1" opacity="0.6" style="animation: fog-drift 4s ease-in-out infinite 1.6s;"/>
</svg>"""
    elif key == "cloud":
        return """<svg class="weather-art-svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="cloudBackPy" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#64748b"/>
      <stop offset="100%" stop-color="#475569"/>
    </linearGradient>
    <linearGradient id="cloudFrontPy" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#e2e8f0"/>
      <stop offset="100%" stop-color="#94a3b8"/>
    </linearGradient>
  </defs>
  <path d="M 38 46 A 12 12 0 0 1 58 37 A 15 15 0 0 1 77 44 A 10 10 0 0 1 74 58 L 38 58 A 10 10 0 0 1 38 46 Z" fill="url(#cloudBackPy)" style="animation: cloud-back 5s ease-in-out infinite;"/>
  <path d="M 24 58 A 14 14 0 0 1 48 47 A 18 18 0 0 1 70 55 A 12 12 0 0 1 66 71 L 24 71 A 12 12 0 0 1 24 58 Z" fill="url(#cloudFrontPy)" style="animation: cloud-drift 4s ease-in-out infinite;"/>
</svg>"""
    elif key == "moon":
        return """<svg class="weather-art-svg" viewBox="0 0 100 100">
  <defs>
    <radialGradient id="moonGradPy" cx="40%" cy="35%" r="65%">
      <stop offset="0%" stop-color="#fffbeb"/>
      <stop offset="45%" stop-color="#fef08a"/>
      <stop offset="100%" stop-color="#fde047"/>
    </radialGradient>
    <filter id="moonGlowPy" x="-20%" y="-20%" width="140%" height="140%">
      <feGaussianBlur stdDeviation="3.5" result="blur"/>
      <feComposite in="SourceGraphic" in2="blur" operator="over"/>
    </filter>
  </defs>
  <path d="M 58 18 C 38 18 24 34 24 54 C 24 74 38 88 58 88 C 70 88 80 82 86 73 C 62 74 46 56 48 35 C 49 27 53 22 58 18 Z" fill="url(#moonGradPy)" filter="url(#moonGlowPy)"/>
  <circle cx="42" cy="46" r="2.8" fill="#fbbf24" opacity="0.35"/>
  <circle cx="36" cy="62" r="3.2" fill="#fbbf24" opacity="0.3"/>
  <circle cx="46" cy="72" r="2.2" fill="#fbbf24" opacity="0.3"/>
</svg>"""
    elif key == "moon_cloud":
        return """<svg class="weather-art-svg" viewBox="0 0 100 100">
  <defs>
    <radialGradient id="moonCloudGradPy" cx="40%" cy="35%" r="65%">
      <stop offset="0%" stop-color="#fffbeb"/>
      <stop offset="50%" stop-color="#fef08a"/>
      <stop offset="100%" stop-color="#fde047"/>
    </radialGradient>
    <linearGradient id="cloudNightPy" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#94a3b8"/>
      <stop offset="100%" stop-color="#475569"/>
    </linearGradient>
  </defs>
  <path d="M 66 18 C 50 18 38 30 38 46 C 38 62 48 72 64 73 C 73 73 80 69 85 62 C 67 63 54 48 56 32 C 57 25 61 21 66 18 Z" fill="url(#moonCloudGradPy)"/>
  <path d="M 24 60 A 14 14 0 0 1 48 49 A 18 18 0 0 1 70 57 A 12 12 0 0 1 66 73 L 24 73 A 12 12 0 0 1 24 60 Z" fill="url(#cloudNightPy)" style="animation: cloud-drift 4s ease-in-out infinite;"/>
</svg>"""
    else:  # partly (default)
        return """<svg class="weather-art-svg" viewBox="0 0 100 100">
  <defs>
    <radialGradient id="sunPartlyPy" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#fef08a"/>
      <stop offset="100%" stop-color="#f59e0b"/>
    </radialGradient>
    <linearGradient id="cloudPartlyPy" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="100%" stop-color="#cbd5e1"/>
    </linearGradient>
  </defs>
  <g>
    <circle cx="65" cy="36" r="14" fill="url(#sunPartlyPy)"/>
    <line x1="65" y1="14" x2="65" y2="19" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>
    <line x1="65" y1="53" x2="65" y2="58" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>
    <line x1="43" y1="36" x2="48" y2="36" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>
    <line x1="82" y1="36" x2="87" y2="36" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>
    <line x1="50" y1="21" x2="54" y2="25" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>
    <line x1="76" y1="47" x2="80" y2="51" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>
  </g>
  <path d="M 24 60 A 14 14 0 0 1 48 49 A 18 18 0 0 1 70 57 A 12 12 0 0 1 66 73 L 24 73 A 12 12 0 0 1 24 60 Z" fill="url(#cloudPartlyPy)" style="animation: cloud-drift 4s ease-in-out infinite;"/>
</svg>"""


def render_single_city(w, unit="C", lang="en"):
    w = adjust_weather_day_night(w)
    is_hi = lang == "hi"
    if w.get("from_cache"):
        cached_msg = f'📶 ऑफलाइन मोड — {w.get("cached_at", "")} पर सहेजा गया' if is_hi else f'📶 Offline mode — cached at {w.get("cached_at", "")}'
        st.markdown(
            f'<div class="advice-banner advice-warn">{cached_msg}</div>',
            unsafe_allow_html=True,
        )

    aqi_txt, aqi_col = aqi_info(w.get("aqi"), lang=lang)
    uv_txt = uv_label(w.get("uv"), lang=lang)
    feels_txt = "महसूस तापमान" if is_hi else "Feels like"

    # Hero Glass Card
    st.markdown(f"""
<div class="hero-glass">
<div class="hero-top">
<div>
<div class="city-name">📍 {w['name']}, {w['country']}</div>
<div class="city-sub">{w['condition']}</div>
</div>
<div class="hero-icon-art">{render_animated_weather_art(w.get('art_key', 'partly'))}</div>
</div>
<div class="hero-temp">{fmt_temp(w['temp'], unit)}</div>
<div class="hero-feels">{feels_txt} {fmt_temp(w['feels_like'], unit)}  •  🌅 {w['sunrise']}  •  🌇 {w['sunset']}</div>
</div>
""", unsafe_allow_html=True)

    # Umbrella & Alerts
    umbrella, alerts = get_umbrella_and_alerts(w, color=False, lang=lang)
    cls = "advice-warn" if ("Carry an umbrella" in umbrella or "small umbrella" in umbrella or "छाता" in umbrella) else "advice-ok"
    st.markdown(f'<div class="advice-banner {cls}">{umbrella}</div>', unsafe_allow_html=True)
    for alert in alerts:
        st.markdown(f'<div class="advice-banner advice-alert">🚨 {alert}</div>', unsafe_allow_html=True)

    # Voice Audio & WhatsApp Share
    speak_txt = f"{w['name']} mein vartamaan taapmaan {round(w['temp'])} degree hai. Mausam {w['condition']} hai. {umbrella}" if is_hi else f"Currently in {w['name']}, temperature is {round(w['temp'])} degrees with {w['condition']}. {umbrella}"
    render_voice_tts(speak_txt, lang=lang)

    wa_text = f"🌤️ SkyPlus Weather Update: {w['name']}, {w['country']}\n🌡️ Temp: {fmt_temp(w['temp'], unit)} (Feels {fmt_temp(w['feels_like'], unit)})\n☁️ Sky: {w['condition']}\n💧 Rain: {w['rain_prob']}% • AQI: {w.get('aqi', 'N/A')}\n{umbrella}\n📲 Live radar & forecast: SkyPlus"
    render_whatsapp_share(wa_text, lang=lang)
    render_browser_notification_button(w, lang=lang)

    # 2x3 Metric Tiles
    lbl_hum = "💧 नमी (Humidity)" if is_hi else "💧 Humidity"
    lbl_rain = "🌧️ बारिश (Rain)" if is_hi else "🌧️ Rain Chance"
    lbl_wind = "💨 हवा (Wind)" if is_hi else "💨 Wind Speed"
    lbl_aqi = "😷 वायु गुणवत्ता (AQI)" if is_hi else "😷 Air Quality"
    lbl_uv = "☀️ यूवी इंडेक्स (UV)" if is_hi else "☀️ UV Index"
    lbl_sun = "🌅 सूर्योदय / सूर्यास्त" if is_hi else "🌅 Sun Cycle"

    st.markdown(f"""
<div class="tile-grid">
<div class="stat-tile">
<div class="stat-label">{lbl_hum}</div>
<div class="stat-val">{w['humidity']}%</div>
<div class="mini-bar-bg"><div class="mini-bar-fill" style="width:{min(100, w['humidity'])}%; background:#38bdf8;"></div></div>
</div>
<div class="stat-tile">
<div class="stat-label">{lbl_rain}</div>
<div class="stat-val">{w['rain_prob']}%</div>
<div class="mini-bar-bg"><div class="mini-bar-fill" style="width:{min(100, w['rain_prob'])}%; background:#60a5fa;"></div></div>
</div>
<div class="stat-tile">
<div class="stat-label">{lbl_wind}</div>
<div class="stat-val">{w['wind']} <span style="font-size:0.85rem; color:#94a3b8;">km/h</span></div>
</div>
<div class="stat-tile">
<div class="stat-label">{lbl_aqi}</div>
<div class="stat-val" style="font-size:1.02rem; color:{aqi_col};">{aqi_txt}</div>
</div>
<div class="stat-tile">
<div class="stat-label">{lbl_uv}</div>
<div class="stat-val" style="font-size:1.02rem;">{uv_txt}</div>
</div>
<div class="stat-tile">
<div class="stat-label">{lbl_sun}</div>
<div class="stat-val" style="font-size:0.9rem; line-height:1.4;">↑ {w['sunrise']}<br/>↓ {w['sunset']}</div>
</div>
</div>
""", unsafe_allow_html=True)

    # Hourly Strip + Sleek Chart
    hourly = w.get("hourly", [])
    if hourly:
        hdr_hours = "🕒 अगले 12 घंटे का पूर्वानुमान" if is_hi else "🕒 Upcoming Hours"
        st.markdown(f'<div class="section-hdr">{hdr_hours}</div>', unsafe_allow_html=True)
        pills = "".join(
            f'<div class="hour-pill"><div class="hour-time">{h["time"]}</div>'
            f'<div class="hour-icon">{h["icon"]}</div>'
            f'<div class="hour-temp">{round(convert_val(h["temp"], unit))}°</div>'
            f'<div class="hour-rain">💧 {h["rain"]}%</div></div>'
            for h in hourly
        )
        st.markdown(f'<div class="hour-strip">{pills}</div>', unsafe_allow_html=True)

        df_hr = pd.DataFrame(hourly)
        df_hr["display_temp"] = [convert_val(t, unit) for t in df_hr["temp"]]
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=df_hr["time"],
            y=df_hr["display_temp"],
            mode="lines+markers",
            name=f"Temp (°{unit})",
            line=dict(color="#fbbf24", width=3, shape="spline"),
            marker=dict(size=7, color="#fde68a"),
            fill="tozeroy",
            fillcolor="rgba(251, 191, 36, 0.12)",
        ))
        fig.add_trace(go.Bar(
            x=df_hr["time"],
            y=df_hr["rain"],
            name="Rain %" if not is_hi else "बारिश %",
            marker_color="rgba(56, 189, 248, 0.35)",
            yaxis="y2",
        ))
        fig.update_layout(
            template="plotly_dark",
            height=220,
            margin=dict(l=8, r=8, t=24, b=8),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            legend=dict(orientation="h", y=1.18, x=0),
            xaxis=dict(showgrid=False),
            yaxis=dict(title=f"°{unit}", showgrid=True, gridcolor="rgba(255,255,255,0.07)"),
            yaxis2=dict(title="Rain %" if not is_hi else "बारिश %", overlaying="y", side="right", range=[0, 100], showgrid=False),
        )
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    # 5-Day Forecast Strip
    daily = w.get("daily", [])
    if daily:
        hdr_daily = "📅 5-दिन का पूर्वानुमान" if is_hi else "📅 5-Day Forecast"
        st.markdown(f'<div class="section-hdr">{hdr_daily}</div>', unsafe_allow_html=True)
        day_pills = "".join(
            f'<div class="hour-pill" style="min-width:105px;">'
            f'<div class="hour-time">{d["day"]} • {d["date"]}</div>'
            f'<div class="hour-icon">{d["icon"]}</div>'
            f'<div class="hour-temp">{round(convert_val(d["temp_max"], unit))}° <span style="font-size:0.82rem; color:#94a3b8; font-weight:500;">/ {round(convert_val(d["temp_min"], unit))}°</span></div>'
            f'<div class="hour-rain">💧 {d["rain_prob"]}%</div></div>'
            for d in daily
        )
        st.markdown(f'<div class="hour-strip">{day_pills}</div>', unsafe_allow_html=True)


def render_travel_packer(w, unit="C", lang="en"):
    is_hi = lang == "hi"
    pack = get_travel_packing_advice(w, color=False, lang=lang)
    title_text = "🎒 स्मार्ट यात्रा पैकिंग चेकलिस्ट" if is_hi else "🎒 Travel Packing Checklist"
    sub_text = f"📍 {w['name']}, {w['country']} • {'5-दिन का मौसम पूर्वानुमान' if is_hi else '5-Day Trip Outlook'}"

    st.markdown(f"""
<div class="hero-glass" style="margin-bottom:12px;">
<div style="font-size:1.35rem; font-weight:800; color:#fff;">{title_text}</div>
<div style="font-size:0.92rem; color:#cbd5e1; margin-top:2px;">{sub_text}</div>
<div class="advice-banner advice-warn" style="margin-top:14px; font-size:1.02rem;">{pack['verdict']}</div>
</div>
""", unsafe_allow_html=True)

    lbl_max = "🔥 अधिकतम तापमान" if is_hi else "🔥 Trip Max Temp"
    lbl_min = "❄️ न्यूनतम तापमान" if is_hi else "❄️ Trip Min Temp"
    lbl_rain = "🌧️ अधिकतम बारिश" if is_hi else "🌧️ Peak Rain Risk"

    st.markdown(f"""
<div class="tile-grid">
<div class="stat-tile">
<div class="stat-label">{lbl_max}</div>
<div class="stat-val" style="color:#fbbf24;">{fmt_temp(pack['max_temp'], unit)}</div>
</div>
<div class="stat-tile">
<div class="stat-label">{lbl_min}</div>
<div class="stat-val" style="color:#38bdf8;">{fmt_temp(pack['min_temp'], unit)}</div>
</div>
<div class="stat-tile">
<div class="stat-label">{lbl_rain}</div>
<div class="stat-val" style="color:#60a5fa;">{pack['max_rain']}%</div>
</div>
</div>
""", unsafe_allow_html=True)

    for cat in pack["categories"]:
        items_html = "".join(f'<div class="checklist-item"><span class="check-icon">✔</span><div>{itm}</div></div>' for itm in cat["items"])
        st.markdown(f"""
<div class="mode-card">
<div class="mode-title">{cat['title']}</div>
<div style="margin-top:10px;">{items_html}</div>
</div>
""", unsafe_allow_html=True)

    umbrella, _ = get_umbrella_and_alerts(w, color=False, lang=lang)
    tip_label = "💡 <b>यात्रा टिप:</b>" if is_hi else "💡 <b>Quick Travel Tip:</b>"
    st.markdown(f'<div class="advice-banner advice-ok" style="margin-top:12px;">{tip_label} {umbrella}</div>', unsafe_allow_html=True)

    # Voice & WhatsApp Share
    pack_voice = f"Trip to {w['name']}. {pack['verdict']}. Max temp {pack['max_temp']} degrees, peak rain risk {pack['max_rain']} percent."
    render_voice_tts(pack_voice, lang=lang)
    wa_pack = f"🎒 SkyPlus Travel Packing List for {w['name']}:\n🌡️ Outlook: Max {pack['max_temp']}°C / Min {pack['min_temp']}°C, Rain {pack['max_rain']}%\n📋 Verdict: {pack['verdict']}\n📲 Live checklist on SkyPlus"
    render_whatsapp_share(wa_pack, lang=lang)


def render_farmer_mode(w, unit="C", lang="en"):
    is_hi = lang == "hi"
    farm = get_farmer_advisory(w, color=False, lang=lang)
    irrig_badges = {
        "PAUSE": ("badge-pause", "⛔ सिंचाई रोकें" if is_hi else "⛔ PAUSE"),
        "IRRIGATE": ("badge-irrigate", "💧 सिंचाई करें" if is_hi else "💧 IRRIGATE"),
        "LIGHT": ("badge-caution", "💧 हल्की शाम की सिंचाई" if is_hi else "💧 LIGHT EVENING"),
        "NORMAL": ("badge-normal", "✅ सामान्य सिंचाई" if is_hi else "✅ NORMAL"),
    }
    i_cls, i_lbl = irrig_badges.get(farm["irrig_status"], ("badge-normal", farm["irrig_status"]))

    spray_badges = {
        "NO": ("badge-pause", "⛔ छिड़काव न करें" if is_hi else "⛔ DO NOT SPRAY"),
        "DELAY": ("badge-caution", "⚠️ छिड़काव टालें" if is_hi else "⚠️ DELAY"),
        "IDEAL": ("badge-ideal", "✅ उत्तम समय" if is_hi else "✅ IDEAL WINDOW"),
        "CAUTION": ("badge-caution", "⚠️ सावधानी बरतें" if is_hi else "⚠️ CAUTION"),
    }
    s_cls, s_lbl = spray_badges.get(farm["spray_status"], ("badge-caution", farm["spray_status"]))

    title_text = "🌾 किसान मौसम व कृषि सलाह (Kisan Salah)" if is_hi else "🌾 Kisan Weather Advisory"
    sub_text = f"📍 {w['name']}, {w['country']} • {'रीयल-टाइम कृषि व फसल सुरक्षा गाइड' if is_hi else 'Real-time Agricultural Decision Support'}"

    st.markdown(f"""
<div class="hero-glass" style="margin-bottom:12px;">
<div style="font-size:1.35rem; font-weight:800; color:#fff;">{title_text}</div>
<div style="font-size:0.92rem; color:#cbd5e1; margin-top:2px;">{sub_text}</div>
</div>
""", unsafe_allow_html=True)

    lbl_range = "🌡️ 5-दिन तापमान" if is_hi else "🌡️ 5-Day Temp Range"
    lbl_rain = "🌧️ अधिकतम बारिश" if is_hi else "🌧️ Max Rain Chance"
    lbl_wind = "💨 हवा की गति" if is_hi else "💨 Wind Speed"
    lbl_hum = "💧 हवा में नमी" if is_hi else "💧 Air Humidity"

    st.markdown(f"""
<div class="tile-grid">
<div class="stat-tile">
<div class="stat-label">{lbl_range}</div>
<div class="stat-val" style="font-size:1.05rem;">{farm['temp_range']}</div>
</div>
<div class="stat-tile">
<div class="stat-label">{lbl_rain}</div>
<div class="stat-val" style="color:#60a5fa;">{farm['max_rain']}%</div>
</div>
<div class="stat-tile">
<div class="stat-label">{lbl_wind}</div>
<div class="stat-val" style="font-size:1.15rem;">{w['wind']} km/h</div>
</div>
<div class="stat-tile">
<div class="stat-label">{lbl_hum}</div>
<div class="stat-val" style="font-size:1.15rem; color:#38bdf8;">{w['humidity']}%</div>
</div>
</div>
""", unsafe_allow_html=True)

    title_irrig = "💧 सिंचाई सलाह (Irrigation)" if is_hi else "💧 Irrigation Advisory"
    st.markdown(f"""
<div class="mode-card">
<div style="display:flex; justify-content:space-between; align-items:center;">
<div class="mode-title">{title_irrig}</div>
<span class="badge-status {i_cls}">{i_lbl}</span>
</div>
<div style="margin-top:10px; font-size:0.93rem; color:#e2e8f0; line-height:1.5;">{farm['irrigation']}</div>
</div>
""", unsafe_allow_html=True)

    title_spray = "🚜 कीटनाशक व छिड़काव (Spraying)" if is_hi else "🚜 Pesticide & Spraying"
    st.markdown(f"""
<div class="mode-card">
<div style="display:flex; justify-content:space-between; align-items:center;">
<div class="mode-title">{title_spray}</div>
<span class="badge-status {s_cls}">{s_lbl}</span>
</div>
<div style="margin-top:10px; font-size:0.93rem; color:#e2e8f0; line-height:1.5;">{farm['spraying']}</div>
</div>
""", unsafe_allow_html=True)

    title_harv = "🌾 फसल कटाई व सुखाना (Harvesting)" if is_hi else "🌾 Harvesting & Drying"
    st.markdown(f"""
<div class="mode-card">
<div class="mode-title">{title_harv}</div>
<div style="margin-top:10px; font-size:0.93rem; color:#e2e8f0; line-height:1.5;">{farm['harvesting']}</div>
</div>
""", unsafe_allow_html=True)

    title_stress = "⚠️ फसल व पाला जोखिम (Crop Stress)" if is_hi else "⚠️ Crop & Thermal Stress Risks"
    stress_html = "".join(f'<div class="checklist-item"><span style="font-size:1rem;">⚠️</span><div>{alert}</div></div>' for alert in farm['stress_alerts'])
    st.markdown(f"""
<div class="mode-card">
<div class="mode-title">{title_stress}</div>
<div style="margin-top:10px;">{stress_html}</div>
</div>
""", unsafe_allow_html=True)

    # Voice & WhatsApp Share for Farmers
    farm_voice = f"Kisan Salah for {w['name']}: Sinchai salah: {farm['irrigation']}. Keetnashak chhidkaav: {farm['spraying']}." if is_hi else f"Kisan Advisory for {w['name']}: Irrigation advice: {farm['irrigation']}. Spraying advice: {farm['spraying']}."
    render_voice_tts(farm_voice, lang=lang)
    wa_farm = f"🌾 किसान मौसम व कृषि सलाह (Kisan Salah) - {w['name']}:\n💧 सिंचाई: {farm['irrig_status']} - {farm['irrigation'][:90]}\n🚜 छिड़काव: {farm['spray_status']} - {farm['spraying'][:90]}\n🌾 कटाई: {farm['harvesting'][:90]}\n📲 स्काईप्लस किसान केंद्र"
    render_whatsapp_share(wa_farm, lang=lang)


def render_alert_mode(w, unit="C", lang="en"):
    is_hi = lang == "hi"
    alerts_data = get_severe_alerts_detail(w, color=False, lang=lang)
    title_text = "🚨 आपातकालीन मौसम चेतावनी केंद्र" if is_hi else "🚨 Emergency Severe Weather Monitor"
    sub_text = f"📍 {w['name']}, {w['country']} • {'सक्रिय मौसम जोखिम व सुरक्षा निर्देश' if is_hi else 'Active Hazard & Safety Protocols'}"

    st.markdown(f"""
<div class="hero-glass" style="margin-bottom:12px;">
<div style="font-size:1.35rem; font-weight:800; color:#fff;">{title_text}</div>
<div style="font-size:0.92rem; color:#cbd5e1; margin-top:2px;">{sub_text}</div>
</div>
""", unsafe_allow_html=True)

    if alerts_data["status"] == "ALL_CLEAR":
        clear_title = "✅ मौसम सामान्य — कोई गंभीर मौसम चेतावनी नहीं" if is_hi else "✅ ALL CLEAR — No Severe Weather Hazards"
        if is_hi:
            clear_desc = (
                f"वर्तमान मौसम की स्थिति सामान्य और सुरक्षित सीमा के भीतर है:<br/>"
                f"• तापमान: <b>{fmt_temp(w['temp'], unit)}</b> (महसूस {fmt_temp(w['feels_like'], unit)})<br/>"
                f"• आसमान व बारिश: <b>{w['condition']}</b> ({w['rain_prob']}% बारिश की संभावना)<br/>"
                f"• हवा की गति: <b>{w['wind']} km/h</b> (सामान्य हवा)<br/>"
                f"• वायु गुणवत्ता (AQI): <b>{w.get('aqi', 'N/A')}</b> • UV इंडेक्स: <b>{w.get('uv', 'N/A')}</b>"
            )
        else:
            clear_desc = (
                f"Current conditions are within safe operational limits for {w['name']}:<br/>"
                f"• Temperature: <b>{fmt_temp(w['temp'], unit)}</b> (Feels like {fmt_temp(w['feels_like'], unit)})<br/>"
                f"• Sky & Rain: <b>{w['condition']}</b> (Rain probability {w['rain_prob']}%)<br/>"
                f"• Wind Speed: <b>{w['wind']} km/h</b> (Normal breeze)<br/>"
                f"• Air Quality (AQI): <b>{w.get('aqi', 'N/A')}</b> • UV Index: <b>{w.get('uv', 'N/A')}</b>"
            )
        st.markdown(f"""
<div class="mode-card" style="border-color:rgba(34, 197, 94, 0.45); background:rgba(34, 197, 94, 0.08);">
<div style="font-size:1.2rem; font-weight:800; color:#86efac;">{clear_title}</div>
<div style="margin-top:8px; font-size:0.93rem; color:#cbd5e1; line-height:1.5;">{clear_desc}</div>
</div>
""", unsafe_allow_html=True)
    else:
        warn_banner = (
            f"🚨 <b>{alerts_data['count']} गंभीर मौसम चेतावनियां सक्रिय हैं!</b> कृपया नीचे दिए गए सुरक्षा निर्देशों का पालन करें।"
            if is_hi else
            f"🚨 <b>{alerts_data['count']} Severe Weather Hazard(s) Active!</b> Review precautions below."
        )
        st.markdown(f'<div class="advice-banner advice-alert" style="font-size:1.02rem;">{warn_banner}</div>', unsafe_allow_html=True)

        for h in alerts_data["hazards"]:
            crit_lbl = "अति गंभीर" if is_hi else "CRITICAL"
            high_lbl = "उच्च जोखिम" if is_hi else "HIGH RISK"
            adv_lbl = "सलाह" if is_hi else "ADVISORY"
            sev_badge = f'<span class="badge-status badge-pause">{crit_lbl}</span>' if h["severity"] == "CRITICAL" else f'<span class="badge-status badge-caution">{high_lbl}</span>' if h["severity"] == "HIGH" else f'<span class="badge-status badge-irrigate">{adv_lbl}</span>'
            border_style = "rgba(239, 68, 68, 0.45)" if h["severity"] == "CRITICAL" else "rgba(245, 158, 11, 0.4)"
            act_prefix = "🛡️ <b>सुरक्षा उपाय (Action):</b>" if is_hi else "🛡️ <b>Safety Action:</b>"
            st.markdown(f"""
<div class="mode-card" style="border-color:{border_style};">
<div style="display:flex; justify-content:space-between; align-items:center;">
<div class="mode-title">{h['icon']} {h['type']}</div>
{sev_badge}
</div>
<div style="margin-top:10px; font-size:0.95rem; font-weight:700; color:#f8fafc;">⚠️ {h['headline']}</div>
<div style="margin-top:8px; font-size:0.92rem; color:#cbd5e1; line-height:1.5; background:rgba(0,0,0,0.25); padding:10px 14px; border-radius:12px;">
{act_prefix} {h['action']}
</div>
</div>
""", unsafe_allow_html=True)

    # Voice & WhatsApp Share for Alerts
    alert_voice = f"Emergency Alert for {w['name']}. {alerts_data['count']} active severe hazards detected." if alerts_data['status'] != 'ALL_CLEAR' else f"Weather is all clear in {w['name']}. No active hazards."
    render_voice_tts(alert_voice, lang=lang)
    wa_alert = f"🚨 SkyPlus Severe Weather Alert - {w['name']}:\n⚠️ Active Hazards: {alerts_data['count']}\n📲 Live Emergency Radar: SkyPlus"
    render_whatsapp_share(wa_alert, lang=lang)


# --- Session State ---
if "selected_city" not in st.session_state:
    st.session_state.selected_city = "Pune"
if "bg_art" not in st.session_state:
    st.session_state.bg_art = "sun"
if "temp_unit" not in st.session_state:
    st.session_state.temp_unit = "C"
if "recent_cities" not in st.session_state:
    st.session_state.recent_cities = ["Pune", "Mumbai", "Delhi", "London", "Tokyo"]
if "favorite_cities" not in st.session_state:
    st.session_state.favorite_cities = ["Pune", "Mumbai", "Delhi"]
if "gps_pending" not in st.session_state:
    st.session_state.gps_pending = False
if "gps_coords" not in st.session_state:
    st.session_state.gps_coords = None
if "gps_source" not in st.session_state:
    st.session_state.gps_source = None
if "app_lang" not in st.session_state:
    st.session_state.app_lang = "en"
if "current_mode_idx" not in st.session_state:
    st.session_state.current_mode_idx = 0

inject_css(get_theme_gradient(st.session_state.bg_art))

# --- SIDEBAR MENU ---
with st.sidebar:
    st.markdown("""
<div style="margin-bottom: 14px;">
  <div style="font-size: 1.45rem; font-weight: 800; background: linear-gradient(90deg, #ffffff 0%, #93c5fd 100%); -webkit-background-clip: text; -webkit-text-fill-color: transparent;">🌤️ SkyPlus</div>
  <div style="font-size: 0.8rem; color: #94a3b8; font-weight: 500;">Smart Weather & Advisory</div>
</div>
""", unsafe_allow_html=True)

    # 1. Multi-Language Selection (6 Popular Languages)
    LANG_DISPLAY = [
        ("en", "🇬🇧 English"),
        ("hi", "🇮🇳 हिंदी (Hindi)"),
        ("mr", "🚩 मराठी (Marathi)"),
        ("es", "🇪🇸 Español (Spanish)"),
        ("bn", "🌾 বাংলা (Bengali)"),
        ("gu", "🚜 ગુજરાતી (Gujarati)"),
    ]
    code_list = [c for c, _ in LANG_DISPLAY]
    name_list = [n for _, n in LANG_DISPLAY]
    cur_lang = st.session_state.get("app_lang", "en")
    cur_idx_lang = code_list.index(cur_lang) if cur_lang in code_list else 0

    selected_lang_name = st.selectbox(
        "🌐 Language / भाषा निवडा / चुनें",
        name_list,
        index=cur_idx_lang,
    )
    lang = code_list[name_list.index(selected_lang_name)]
    st.session_state.app_lang = lang
    is_hi = lang == "hi"

    st.markdown("---")

    # 2. Side Menu for Modes (Localized across all 6 languages)
    MODE_TITLES_MAP = {
        "en": ["📍 Single Place", "🎒 Travel Packer", "🌾 Farmer Mode", "🚨 Alert Mode", "🗺️ Live Radar Map", "🌍 Compare Mode"],
        "hi": ["📍 एकल स्थान (मौसम)", "🎒 यात्रा पैकिंग (Packer)", "🌾 किसान सलाह (Kisan)", "🚨 मौसम अलर्ट (Alerts)", "🗺️ लाइव रडार नक्शा (Radar)", "🌍 5 शहरों की तुलना (Compare)"],
        "mr": ["📍 एकल ठिकाण (हवामान)", "🎒 प्रवास पॅकिंग (Packer)", "🌾 शेतकरी सल्ला (Kisan)", "🚨 हवामान इशारा (Alerts)", "🗺️ थेट रडार नकाशा (Radar)", "🌍 ५ शहरांची तुलना (Compare)"],
        "es": ["📍 Ciudad Única", "🎒 Empaque de Viaje", "🌾 Modo Agricultor", "🚨 Centro de Alertas", "🗺️ Mapa de Radar en Vivo", "🌍 Comparar 5 Ciudades"],
        "bn": ["📍 একক স্থান (আবহাওয়া)", "🎒 ভ্রমণ প্যাকিং", "🌾 কৃষক পরামর্শ", "🚨 আবহাওয়া সতর্কতা", "🗺️ লাইভ রাডার মানচিত্র", "🌍 ৫টি শহরের তুলনা"],
        "gu": ["📍 એકલ સ્થળ (હવામાન)", "🎒 યાત્રા પેકિંગ", "🌾 ખેડૂત સલાહ", "🚨 હવામાન એલર્ટ", "🗺️ લાઈવ રડાર નકશો", "🌍 5 શહેરોની સરખામણી"],
    }
    mode_options = MODE_TITLES_MAP.get(lang, MODE_TITLES_MAP["en"])

    nav_title_map = {
        "en": "📋 Navigation Menu",
        "hi": "📋 मोड मेनू (Menu)",
        "mr": "📋 मोड मेनू (Navigation)",
        "es": "📋 Menú de Navegación",
        "bn": "📋 নেভিগেশন মেনু",
        "gu": "📋 નેવિગેશન મેનૂ",
    }
    selected_mode_text = st.radio(
        nav_title_map.get(lang, "📋 Navigation Menu"),
        mode_options,
        index=min(st.session_state.current_mode_idx, len(mode_options) - 1),
    )
    current_idx = mode_options.index(selected_mode_text)
    st.session_state.current_mode_idx = current_idx

    st.markdown("---")

    # 3. Preferences (Unit switch & Quick Info)
    next_unit = "F" if st.session_state.temp_unit == "C" else "C"
    btn_text = f"°{st.session_state.temp_unit} ⇄ °{next_unit}" if not is_hi else f"तापमान: °{st.session_state.temp_unit} (बदलें °{next_unit})"
    if st.button(btn_text, width="stretch"):
        st.session_state.temp_unit = next_unit
        st.rerun()

    st.markdown(f"""
<div style="font-size:0.75rem; color:#94a3b8; margin-top:14px; padding:10px 12px; background:rgba(255,255,255,0.04); border-radius:14px; border:1px solid rgba(255,255,255,0.08);">
  ⚡ <b>{'Open-Meteo API' if not is_hi else 'ओपन-मेटियो मौसम API'}</b><br/>
  {'100% Free • No API Key' if not is_hi else '100% मुफ्त • कोई API Key नहीं'}<br/>
  {'Offline Smart Cache' if not is_hi else 'ऑफलाइन स्मार्ट ऑटो-कैश'}
</div>
""", unsafe_allow_html=True)

# --- MAIN CONTENT AREA ---
hdr_title = [
    "📍 Single Place Weather" if not is_hi else "📍 एकल स्थान का लाइव मौसम",
    "🎒 Travel Packer Checklist" if not is_hi else "🎒 स्मार्ट यात्रा पैकिंग चेकलिस्ट",
    "🌾 Kisan Weather Advisory" if not is_hi else "🌾 किसान मौसम व कृषि सलाह (Kisan Salah)",
    "🚨 Severe Weather Alert Center" if not is_hi else "🚨 आपातकालीन मौसम चेतावनी केंद्र",
    "🗺️ Live Precipitation Radar Map" if not is_hi else "🗺️ लाइव बादलों व बारिश का रडार नक्शा",
    "🌍 Multi-City Weather Comparison" if not is_hi else "🌍 बहु-शहर मौसम तुलना (Compare)",
][current_idx]

st.markdown(f"""
<div class="app-brand" style="margin-bottom:12px;">
<div class="brand-title">{hdr_title}</div>
</div>
""", unsafe_allow_html=True)

if current_idx < 5:
    col_in, col_pin, col_gps, col_ref = st.columns([1.65, 0.48, 0.95, 0.38])
    with col_in:
        placeholder_txt = "Search any city (e.g. Pune, Mumbai, London)..." if not is_hi else "शहर खोजें (जैसे पुणे, मुंबई, दिल्ली)..."
        city_input = st.text_input(
            "City",
            value=st.session_state.selected_city,
            placeholder=placeholder_txt,
            label_visibility="collapsed",
        )
    with col_pin:
        is_fav = st.session_state.selected_city in st.session_state.favorite_cities
        pin_lbl = "⭐ Pinned" if is_fav else "☆ Pin"
        if is_hi:
            pin_lbl = "⭐ पिन है" if is_fav else "☆ पिन करें"
        if st.button(pin_lbl, key="pin_toggle_btn", width="stretch"):
            if is_fav:
                st.session_state.favorite_cities.remove(st.session_state.selected_city)
            else:
                st.session_state.favorite_cities.append(st.session_state.selected_city)
            st.rerun()
    with col_gps:
        gps_btn_label = "📍 My Location" if not is_hi else "📍 मेरी लोकेशन"
        gps_clicked = st.button(gps_btn_label, width="stretch")
    with col_ref:
        refresh_clicked = st.button("🔄", help="रिफ्रेश करें" if is_hi else "Refresh live weather", width="stretch")

    # Search Auto-Suggestions dropdown / chips
    typed_city = city_input.strip()
    sugs = []
    if typed_city:
        try:
            sugs = search_city_suggestions(typed_city, count=4)
        except Exception:
            sugs = []

    if sugs:
        st.markdown(
            f"<div style='font-size:0.78rem; color:#38bdf8; font-weight:700; margin:3px 0 5px 2px;'>🔍 ऑटो-सुझाव (Auto-Suggestions for \"{typed_city}\"):</div>"
            if is_hi else
            f"<div style='font-size:0.78rem; color:#38bdf8; font-weight:700; margin:3px 0 5px 2px;'>🔍 Auto-Suggestions for \"{typed_city}\":</div>",
            unsafe_allow_html=True,
        )
        s_cols = st.columns(len(sugs))
        for s_i, s_item in enumerate(sugs):
            s_label = f"📍 {s_item['name']}, {s_item.get('admin1', s_item.get('country', ''))}"
            if s_cols[s_i].button(s_label, key=f"sug_{s_i}_{s_item['name']}", width="stretch"):
                st.session_state.selected_city = s_item["name"]
                st.session_state.gps_coords = (s_item["lat"], s_item["lon"]) if "lat" in s_item else None
                st.session_state.gps_source = f"🔍 {s_item['name']}"
                st.query_params.clear()
                st.rerun()

    # Favorite Cities (Pin ⭐) row
    if st.session_state.favorite_cities:
        fav_header = "⭐ पसंदीदा शहर (Pinned Favorites):" if is_hi else "⭐ Pinned Favorites:"
        st.markdown(f"<div style='font-size:0.76rem; font-weight:700; color:#fbbf24; margin:4px 0 2px 2px;'>{fav_header}</div>", unsafe_allow_html=True)
        fav_chips = st.session_state.favorite_cities[:5]
        f_cols = st.columns(len(fav_chips))
        for f_i, f_name in enumerate(fav_chips):
            if f_cols[f_i].button(f"⭐ {f_name}", key=f"fav_chip_{f_i}_{f_name}", width="stretch"):
                st.session_state.selected_city = f_name
                st.session_state.gps_coords = None
                st.session_state.gps_source = None
                st.query_params.clear()
                st.rerun()

    chips = st.session_state.recent_cities[:5]
    p_cols = st.columns(len(chips))
    for i, name in enumerate(chips):
        if p_cols[i].button(name, key=f"chip_{i}_{name}", width="stretch"):
            st.session_state.selected_city = name
            st.session_state.gps_coords = None
            st.session_state.gps_source = None
            st.query_params.clear()
            st.rerun()

    if refresh_clicked:
        st.cache_data.clear()
        st.rerun()

    if gps_clicked:
        st.session_state.gps_pending = True
        st.query_params.clear()
        st.rerun()

    typed_city = city_input.strip()
    if typed_city and typed_city.lower() != st.session_state.selected_city.lower():
        # Auto-match with suggestions if available (e.g. 'patna' -> 'Patna' with exact coords)
        matched = next((s for s in sugs if s["name"].lower() == typed_city.lower()), None)
        if matched:
            st.session_state.selected_city = matched["name"]
            st.session_state.gps_coords = (matched["lat"], matched["lon"]) if "lat" in matched else None
        else:
            st.session_state.selected_city = typed_city
            st.session_state.gps_coords = None
        st.session_state.gps_source = None
        st.query_params.clear()

    if "gps_lat" in st.query_params and "gps_lon" in st.query_params:
        try:
            g_lat = round(float(st.query_params["gps_lat"]), 4)
            g_lon = round(float(st.query_params["gps_lon"]), 4)
            st.session_state.gps_coords = (g_lat, g_lon)
            st.session_state.gps_source = "📡 Exact Browser GPS" if not is_hi else "📡 ब्राऊज़र सटीक GPS"
            st.query_params.clear()
        except ValueError:
            st.query_params.clear()
    elif "gps_fallback" in st.query_params:
        st.query_params.clear()
        loc = cached_ip_location()
        if loc:
            st.session_state.gps_coords = (round(loc["lat"], 4), round(loc["lon"], 4))
            st.session_state.gps_source = "🌐 Auto-Detected (IP)" if not is_hi else "🌐 ऑटो-डिटेक्टेड (IP)"
        else:
            err_loc = "❌ Could not auto-detect location. Enter a city manually." if not is_hi else "❌ लोकेशन का पता नहीं चल सका। कृपया शहर का नाम लिखें।"
            st.markdown(f'<div class="advice-banner advice-alert">{err_loc}</div>', unsafe_allow_html=True)

    if st.session_state.gps_pending:
        st.session_state.gps_pending = False
        req_msg = "📡 Requesting browser GPS permission..." if not is_hi else "📡 ब्राऊज़र GPS अनुमति का अनुरोध किया जा रहा है..."
        st.markdown(f'<div class="advice-banner advice-warn">{req_msg}</div>', unsafe_allow_html=True)
        components.html(
            """
            <script>
            (function() {
              const targetWin = (window.parent && window.parent !== window) ? window.parent : window;
              const geo = (targetWin.navigator && targetWin.navigator.geolocation) || navigator.geolocation;
              if (!geo) {
                targetWin.location.search = '?gps_fallback=1';
                return;
              }
              geo.getCurrentPosition(
                function(pos) {
                  const lat = pos.coords.latitude.toFixed(4);
                  const lon = pos.coords.longitude.toFixed(4);
                  targetWin.location.search = '?gps_lat=' + lat + '&gps_lon=' + lon;
                },
                function() {
                  targetWin.location.search = '?gps_fallback=1';
                },
                { enableHighAccuracy: false, timeout: 6000, maximumAge: 300000 }
              );
            })();
            </script>
            """,
            height=0,
        )

    weather_data = None
    try:
        if st.session_state.gps_coords:
            g_lat, g_lon = st.session_state.gps_coords
            spin_txt = "Loading GPS weather..." if not is_hi else "GPS लोकेशन का मौसम लोड हो रहा है..."
            with st.spinner(spin_txt):
                weather_data = cached_coords_weather(g_lat, g_lon)
            if weather_data:
                st.session_state.selected_city = weather_data["name"]
                if st.session_state.gps_source:
                    st.caption(st.session_state.gps_source)
        elif st.session_state.selected_city:
            spin_txt = f"Loading {st.session_state.selected_city}..." if not is_hi else f"{st.session_state.selected_city} का मौसम लोड हो रहा है..."
            with st.spinner(spin_txt):
                weather_data = cached_city_weather(st.session_state.selected_city)
            if weather_data is None:
                not_found_txt = f'❌ City "{st.session_state.selected_city}" not found. Check spelling.' if not is_hi else f'❌ "{st.session_state.selected_city}" शहर नहीं मिला। स्पेलिंग जांचें।'
                st.markdown(f'<div class="advice-banner advice-alert">{not_found_txt}</div>', unsafe_allow_html=True)

        if weather_data:
            city_found = weather_data["name"]
            if city_found not in st.session_state.recent_cities:
                st.session_state.recent_cities = [city_found] + st.session_state.recent_cities[:4]
            new_art = weather_data.get("art_key", "partly")
            if new_art != st.session_state.bg_art:
                st.session_state.bg_art = new_art
                st.markdown(f"<style>.stApp {{ background: {get_theme_gradient(new_art)}; background-attachment: fixed; }}</style>", unsafe_allow_html=True)

            if current_idx == 0:
                render_single_city(weather_data, st.session_state.temp_unit, lang=lang)
            elif current_idx == 1:
                render_travel_packer(weather_data, st.session_state.temp_unit, lang=lang)
            elif current_idx == 2:
                render_farmer_mode(weather_data, st.session_state.temp_unit, lang=lang)
            elif current_idx == 3:
                render_alert_mode(weather_data, st.session_state.temp_unit, lang=lang)
            elif current_idx == 4:
                render_radar_map(weather_data, lang=lang)

    except NoInternetError:
        net_err = "❌ No internet connection and no offline cache found." if not is_hi else "❌ इंटरनेट कनेक्शन नहीं है और कोई ऑफलाइन कैश उपलब्ध नहीं है।"
        st.markdown(f'<div class="advice-banner advice-alert">{net_err}</div>', unsafe_allow_html=True)
    except Exception as e:
        st.markdown(f'<div class="advice-banner advice-alert">❌ Error: {e}</div>', unsafe_allow_html=True)

else:
    # Compare Mode (current_idx == 4)
    compare_placeholder = "Pune, Mumbai, Delhi, London, Tokyo" if not is_hi else "पुणे, मुंबई, दिल्ली, लंदन, टोक्यो"
    compare_raw = st.text_input(
        "Compare cities",
        value="Pune, Mumbai, Delhi, London, Tokyo",
        placeholder=compare_placeholder,
        label_visibility="collapsed",
    )
    cmp_btn_text = "✨ Compare Weather" if not is_hi else "✨ 5 शहरों के मौसम की तुलना करें"
    if st.button(cmp_btn_text, width="stretch"):
        city_list = [c.strip() for c in compare_raw.split(",") if c.strip()]
        if not city_list:
            st.warning("कम से कम एक शहर का नाम दर्ज करें।" if is_hi else "Enter at least one city.")
        else:
            if len(city_list) > 5:
                st.info("अधिकतम 5 शहर दिखाए जा सकते हैं।" if is_hi else "Showing first 5 cities (maximum allowed is 5).")
                city_list = city_list[:5]

            results = []
            try:
                spin_cmp = "Fetching all cities in parallel..." if not is_hi else "सभी शहरों का मौसम एक साथ लाया जा रहा है..."
                with st.spinner(spin_cmp):
                    results, missing = cached_compare(tuple(city_list))
                for m in missing:
                    st.warning(f"⚠️ '{m}' नहीं मिला।" if is_hi else f"⚠️ '{m}' not found.")
            except NoInternetError:
                st.markdown('<div class="advice-banner advice-alert">❌ No internet connection while comparing cities.</div>', unsafe_allow_html=True)

            if results:
                warmest = max(results, key=lambda x: x["temp"])
                coolest = min(results, key=lambda x: x["temp"])
                humidest = max(results, key=lambda x: x["humidity"])

                unit = st.session_state.temp_unit
                lbl_warm = "🔥 सबसे गर्म" if is_hi else "🔥 Warmest"
                lbl_cool = "❄️ सबसे ठंडा" if is_hi else "❄️ Coolest"
                lbl_humid = "💧 सबसे अधिक नमी" if is_hi else "💧 Most Humid"

                st.markdown(f"""
<div class="tile-grid">
<div class="stat-tile">
<div class="stat-label">{lbl_warm}</div>
<div class="stat-val" style="color:#fbbf24;">{warmest['name']}</div>
<div style="font-size:0.85rem; color:#cbd5e1;">{fmt_temp(warmest['temp'], unit)}</div>
</div>
<div class="stat-tile">
<div class="stat-label">{lbl_cool}</div>
<div class="stat-val" style="color:#38bdf8;">{coolest['name']}</div>
<div style="font-size:0.85rem; color:#cbd5e1;">{fmt_temp(coolest['temp'], unit)}</div>
</div>
<div class="stat-tile">
<div class="stat-label">{lbl_humid}</div>
<div class="stat-val" style="color:#60a5fa;">{humidest['name']}</div>
<div style="font-size:0.85rem; color:#cbd5e1;">{humidest['humidity']}%</div>
</div>
</div>
""", unsafe_allow_html=True)

                for w in results:
                    aqi_txt, aqi_col = aqi_info(w.get("aqi"), lang=lang)
                    umbrella, alerts = get_umbrella_and_alerts(w, color=False, lang=lang)
                    alert_html = "".join(
                        f'<div style="color:#fca5a5; font-size:0.82rem; margin-top:4px;">🚨 {a}</div>'
                        for a in alerts
                    )
                    st.markdown(f"""
<div class="cmp-card">
<div class="cmp-top">
<div>
<div style="font-size:1.1rem; font-weight:700;">{w['icon']} {w['name']} <span style="font-size:0.82rem; color:#94a3b8; font-weight:500;">{w['country']}</span></div>
<div style="font-size:0.85rem; color:#cbd5e1;">{w['condition']} • {umbrella}</div>
</div>
<div style="font-size:1.65rem; font-weight:800; color:#f8fafc;">{fmt_temp(w['temp'], unit)}</div>
</div>
<div class="cmp-meta">
<span class="tag-pill">💧 {w['humidity']}%</span>
<span class="tag-pill">🌧️ {w['rain_prob']}%</span>
<span class="tag-pill" style="color:{aqi_col};">😷 AQI {aqi_txt}</span>
<span class="tag-pill">🌅 {w['sunrise']}</span>
<span class="tag-pill">🌇 {w['sunset']}</span>
</div>
{alert_html}
</div>
""", unsafe_allow_html=True)


if __name__ == "__main__":
    if not st.runtime.exists():
        import sys
        from streamlit.web import cli as stcli

        sys.argv = ["streamlit", "run", __file__]
        sys.exit(stcli.main())
