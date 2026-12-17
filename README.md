# Apple Health Studio (脉迹 Vitalis)

A local-first, standalone desktop health analytics studio for **Apple Health (`export.zip` / `导出.zip`)**, **Apple Watch**, and synced smart scales (e.g. Mi Home / Zepp Life).

Built for speed, privacy, and long-term personal tracking — all data stays 100% on your local machine in a WAL-mode SQLite database with millisecond query latency and zero cloud dependencies.

## Features

- **Overview Cockpit**: Single-screen summary of Body Composition, Sleep, Personal Stress, Steps, SpO₂, Walking HR, and VO₂ Max with synchronized multi-metric timelines.
- **Weight & Body Composition**: Time-aware 7-day / 14-day EMA trend smoothing, Fat Mass vs. Lean Body Mass decomposition, FFMI tracking, weekly activity correlation, and manual weigh-in logging.
- **Sleep Architecture**: Multi-source priority deduplication (Apple Watch stages > legacy trackers), Deep / Core / REM stacked trends, circular bedtime rhythm & 7-day sleep debt, weekday vs. weekend social jetlag, and single-night minute-level Hypnogram + nocturnal HR overlay.
- **Personal Stress & Autonomic Recovery**: Causal 60-day rolling personal baseline model (`ln(HRV)` + Resting HR + Sleep Debt/Shift + Respiratory Rate & ACWR), 365-day stress calendar heatmap, 24-hour intraday non-workout HR curve, empirical personal trigger mining, and daily lifestyle tagging.
- **Environment & Gait**: Multi-device 15-minute slot deduplicated daily steps (NEAT), 24-hour ambient noise exposure distribution, SpO₂ low-value audit, gait biomechanics, and seasonal daylight reference.
- **Fitness, GPS Routes & ECG**: VO₂ Max evolution, workout HR Zone 1–5 explorer, offline high-DPI interactive GPX vector route viewer, and 512 Hz Lead-I ECG oscilloscope.
- **Incremental Deduplicated Sync**: Drag-and-drop or pick new Apple Health `.zip` / `.xml` exports anytime with idempotent merging and UTF-8-BOM CSV export.

## Tech Stack

- **Desktop Shell**: Chrome / Edge `--app` standalone window (default, fast startup, dedicated profile, auto-exit backend on close) with optional `--mode=qt` PySide6 fallback
- **Backend & Analytics**: Python 3.11+, FastAPI, Uvicorn, SQLite (WAL), NumPy
- **Frontend**: React 19, TypeScript, Vite, Apache ECharts, Lucide Icons, bundled `@fontsource` typography (100% offline)

## Quick Start

### 1. Install Python dependencies
```bash
pip install -r requirements.txt
```

### 2. Build the offline frontend bundle
```bash
cd app/frontend
npm install
npm run build
```

### 3. Import your Apple Health export (optional CLI, or import inside the app)
Export your data from iPhone **Health App → Profile → Export All Health Data (`export.zip`)**, then run:
```bash
python app/cli_import.py --source path/to/export.zip
```

### 4. Launch the desktop app
```bash
python app/desktop.py
```

## Privacy

All personal health exports (`*.zip`, `*.xml`, `*.gpx`, `*.csv`) and the local SQLite database (`data/vitalis.db`) are strictly gitignored and never leave your device.
