# 🌤️ SkyPlus Weather (5 Modes • Mobile PWA • Streamlit • CLI)

Live App: **https://skyplus-forecast.vercel.app/**

A fast, free Python weather application powered by the **Open-Meteo API** — **zero API key required**!

---

## 🎯 5 Core Modes

1. **📍 Single Place Mode:**
   - Real-time weather, "Feels like" temperature, atmospheric condition & dynamic theme.
   - 🕒 12-hour upcoming hourly strip + interactive Plotly spline temperature/rain chart.
   - 📅 5-day daily forecast strip (High/Low & rain chance).
   - 😷 Live AQI (Air Quality Index), ☀️ UV Index, 💧 Humidity, 💨 Wind, and 🌅 Sunrise/Sunset.

2. **🎒 Travel Packer Mode:**
   - 5-day predictive luggage checklist tailored to destination weather.
   - ☔ Rain & Weather Protection gear (poncho, compact umbrella, waterproof bag covers).
   - 👕 Clothing & Layering guide (light cottons vs thermal inners & heavy jackets).
   - 🕶️ Sun, Skin & Health Care (SPF 50+ sunscreen, UV400 sunglasses, N95 masks, lip balm).
   - 👟 Footwear & Essentials (anti-slip shoes, extra socks, power banks).

3. **🌾 Farmer Mode (Kisan Weather Advisory / किसान सलाह):**
   - 💧 **Irrigation Advisory (सिंचाई सलाह):** Clear status (`PAUSE` on rain risk, `IRRIGATE` on high heat/evaporation, `LIGHT` evening watering for frost protection, `NORMAL`).
   - 🚜 **Pesticide & Chemical Spraying (कीटनाशक व छिड़काव):** Analyzes wind drift (<14 km/h) and rain wash-off risk to recommend `IDEAL WINDOW`, `CAUTION`, `DELAY`, or `DO NOT SPRAY`.
   - 🌾 **Harvesting & Drying (फसल कटाई व सुखाना):** Safe open-air window vs postpone & tarpaulin cover advice.
   - ⚠️ **Crop & Thermal Stress Alerts (फसल व पाला जोखिम):** Frost risk (पाला) for potato/mustard/tomato, extreme heat stress (36°C+), and fungal disease alerts for warm moist air.

4. **🚨 Alert Mode (Severe Weather & Disaster Monitor):**
   - Active emergency hazard scanner.
   - Categorized into `CRITICAL`, `HIGH`, and `MODERATE` alerts with actionable safety steps (`🛡️ Action`).
   - Covers thunderstorms & lightning, heavy precipitation/waterlogging, heatwaves, coldwaves/frost, gale winds, dense fog, hazardous AQI spikes (>150/200), and intense UV radiation.
   - Displays soothing `✅ ALL CLEAR` when conditions are calm and safe.

5. **🌍 Compare Mode (Multi-City):**
   - Side-by-side comparison of up to 5 cities fetched concurrently with thread pooling.
   - Highlights the **🔥 Warmest**, **❄️ Coolest**, and **💧 Most Humid** destinations.

---

## 💻 How to Access & Run in VS Code

### Step 1: Open Folder in VS Code
1. Open VS Code.
2. Click **File** ➔ **Open Folder...** (or press `Ctrl+K Ctrl+O`).
3. Browse and select:
   ```
   C:\Users\Vedashree\.gemini\antigravity\scratch\weather_app
   ```

### Step 2: One-Click Run via F5 (Pre-Configured)
Press **F5** in VS Code, or open the **Run & Debug** panel (`Ctrl+Shift+D`), and select any launch configuration:
- `🌤️ Weather CLI (Interactive 5 Modes)`: Runs the interactive terminal menu in the integrated terminal.
- `🌐 Streamlit Web App (5 Glassmorphic Tabs)`: Starts the Streamlit dashboard on `http://localhost:8501`.
- `📱 Mobile PWA Backend (Starlette + Uvicorn)`: Starts the mobile PWA on `http://localhost:8000`.
- `🧪 Run All Unit Tests`: Runs all 14 unit tests in milliseconds.

### Step 3: Run via VS Code Integrated Terminal
Open the terminal in VS Code (`Ctrl+\`` or **Terminal ➔ New Terminal**):

- **Terminal Mode Menu:**
  ```bash
  py weather.py
  ```
- **Streamlit Web App:**
  ```bash
  py -m streamlit run app.py
  ```
- **Zero-Flicker Mobile PWA:**
  ```bash
  py pwa_app.py
  ```
- **Unit Tests:**
  ```bash
  py -m unittest test_weather.py -v
  ```

### Step 4: Quick-Launch Windows `.bat` Scripts
You can also simply double-click any of the batch files:
- **`run.bat`** ➔ Interactive CLI app
- **`run_web.bat`** ➔ Streamlit web dashboard
- **`run_pwa.bat`** ➔ Fast zero-flicker mobile PWA app
