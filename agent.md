# agent.md — Engineering Handoff Guide for AI Coding Agents

This file gives any AI coding agent full context to safely maintain, extend, and verify **Apple Health Studio (脉迹 Vitalis)** without regressions or privacy leaks.

---

## 1. Project Mission & Product Standards
- **What it is**: A local-first, standalone Windows desktop health analytics studio for Apple Health exports (`export.zip` / `导出.zip`), Apple Watch, and synced smart scales (Mi Home / Zepp Life / etc.).
- **Core focus**: Weight & Body Composition, Sleep Architecture, Personal Stress & Autonomic Recovery, Environment & Gait, Fitness / GPS Routes / 512 Hz ECG, and incremental deduplicated `.zip` sync.
- **UI & Design Non-Negotiables**:
  - **Style**: *Clinical Editorial Minimalism* — crisp light theme by default with persisted dark theme toggle (`data-theme="light" | "dark"`).
  - **Ultra-terse commercial copy**: Card titles must be 2–6 Chinese characters with **zero** tutorial/paragraph subtitles on cards. Put metric definitions inside the quiet hover `<InfoTip text="..." />` (`app/frontend/src/components/InfoTip.tsx`).
  - **Zero cross-page duplication**: `OverviewPage` owns the primary + secondary KPI snapshot; sub-pages (`Body`, `Sleep`, `Stress`, `Environment & Gait`, `Fitness & ECG`, `DataHub`) each own a distinct non-overlapping deep dive.
  - **100% offline**: All fonts (`@fontsource/plus-jakarta-sans`, `@fontsource/jetbrains-mono`) and libraries (`echarts`, `lucide-react`) are bundled locally via Vite. **Never** add external CDN scripts or Google Fonts links.
  - **Performance**: Queries must stay in the `5–50 ms` range by reading materialized SQLite tables (`daily_metrics`, `body_daily`, `sleep_nights`, `stress_daily`).

---

## 2. Repository Layout
```text
.
├── agent.md                       # This AI handoff guide
├── README.md                      # Public user documentation
├── requirements.txt               # Python runtime deps (fastapi, uvicorn, numpy, PySide6)
├── .gitignore                     # Strictly excludes all personal health exports & SQLite DB
├── data/                          # [GITIGNORED] vitalis.db (SQLite WAL) & desktop.log
└── app/
    ├── desktop.py                 # Fast Chrome/Edge --app launcher (default) + optional --mode=qt PySide6 fallback
    ├── cli_import.py              # CLI importer & DB integrity verifier
    ├── vitalis.ico                # App icon
    ├── backend/
    │   ├── db.py                  # SQLite WAL connection helper + full schema DDL
    │   ├── importer.py            # Streaming XML/ZIP/GPX/ECG parser + 15-min slot deduplication
    │   ├── analytics.py           # NumPy analytics: Body EMA/FFMI, Sleep nights/score, Stress 60d baseline
    │   └── server.py              # FastAPI REST endpoints (/api/*) + dynamic SPA static serving
    └── frontend/                  # React 19 + TypeScript + Vite + Apache ECharts
        ├── package.json
        ├── vite.config.ts
        └── src/
            ├── App.tsx            # Shell + QWebChannel desktop bridge attachment
            ├── api/client.ts      # Typed fetch client + Qt6 QWebChannel file picker wrapper
            ├── types/health.ts
            ├── styles/tokens.css  # Light & dark CSS variables
            ├── styles/app.css     # Layout, cards, pills, InfoTip hover bubbles
            ├── components/
            │   ├── EChart.tsx     # Canvas ECharts wrapper + normalizeSeriesColors + sleekTooltip/DataZoom
            │   ├── InfoTip.tsx    # Quiet '?' hover definition tooltip
            │   ├── MetricCard.tsx # Tabular KPI card
            │   ├── Sidebar.tsx    # 204px single-line nav rail
            │   └── TopBar.tsx     # Title + global range (30d/90d/1y/all) + theme toggle
            └── pages/
                ├── OverviewPage.tsx
                ├── BodyPage.tsx
                ├── SleepPage.tsx
                ├── StressPage.tsx
                ├── RadarPage.tsx          # "环境与步态" (Noise, Daylight, Steps/NEAT, SpO2, Gait)
                ├── FitnessCardioPage.tsx  # VO2Max, Workouts, 256 GPX vector canvas, 512Hz ECG viewer
                └── DataHubPage.tsx        # Incremental .zip/.xml import + CSV export
```

---

## 3. Core Algorithms & Data Model (`app/backend/`)
- **Database (`db.py`)**: SQLite in `WAL` mode (`synchronous=NORMAL`, `mmap_size=268435456`). Default path resolves relative to repo root (`<repo>/data/vitalis.db`, overridable via `VITALIS_DB_PATH`).
- **Body (`analytics.py:build_body_analytics`)**:
  - Source priority: `米家` > `手动记录` > `派健康` > others.
  - Irregular time-aware EMA: `alpha = 1 - exp(-dt_days / tau)` for `tau = 7` and `14`.
  - Computes `fat_mass_kg`, `lean_mass_kg`, `bmi`, and `ffmi = lean_mass_kg / height_m^2`.
- **Sleep (`analytics.py:build_sleep_analytics`)**:
  - Daytime naps (`11:30–17:30` local start, `<3.5h`) separated from overnight sleep.
  - Overnight segments assigned to wake-up morning date via `+9h` shift (`15:00` local cutoff).
  - Source priority per night (`Apple Watch` > `小米运动` > `iPhone InBed`), then interval-boundary sweep with stage rank `Deep > REM > Core > Unspecified > Awake > InBed` to prevent overlap double-counting.
  - Circular bedtime stored as `bedtime_offset_hr` relative to midnight (`23:30` = `-0.5`, `01:15` = `+1.25`).
- **Personal Stress (`analytics.py:build_stress_analytics`)**:
  - Causal 60-day trailing personal baseline on `ln(HRV)` (40%), `RestingHeartRate` (30%), sleep deficit & bedtime shift (18%), and respiratory rate + 7d/28d ACWR load (12%).
  - Mapped to `5..98` centered around `~44` (`<30` 放松恢复, `30–54` 平稳均衡, `55–74` 压力偏高, `≥75` 高压透支).
  - Daytime non-workout HR arousal excludes workout intervals and active-walking 15-min slots (`steps > 380`).
  - `/api/stress/insights` mines empirical paired-day comparisons directly from SQLite.

---

## 4. Known Pitfalls — Do Not Regress
1. **Privacy (CRITICAL)**: **Never** commit `data/`, `*.db`, `*.zip`, `*.xml`, `*.gpx`, `*.csv`, `*.log`, or personal health metrics/paths into git. Always verify `git status --short` before committing.
2. **Chinese ZIP filename mojibake**: iOS Chinese `导出.zip` often extracts `导出.xml` as `瀵煎嚭.xml` on Windows. `importer.py` intentionally selects the largest `.xml` whose name is not `export_cda.xml` — never hardcode `export.xml`.
3. **Apple Watch `\xa0` non-breaking space**: `sourceName` contains U+00A0 (`Apple\xa0Watch`). Always normalize via `normalize_source()`.
4. **Decimal percentage unit traps**: `BodyFatPercentage`, `OxygenSaturation`, `AppleWalkingSteadiness`, `WalkingDoubleSupportPercentage`, and `WalkingAsymmetryPercentage` are stored as `0.0..1.0` fractions in Apple Health XML despite `unit="%"`. Keep the `* 100.0` normalization guards intact.
5. **Streaming XML `<Workout>` children**: `importer.py` streams ~1 GB XML via `ET.iterparse(..., events=("end",))`. **Only** call `elem.clear()` on top-level tags (`Record`, `Workout`, `ActivitySummary`, `Correlation`, `Audiogram`, `ClinicalRecord`) — clearing child tags like `WorkoutStatistics` or `MetadataEntry` prematurely breaks `<Workout>` parsing.
6. **Multi-device deduplication & idempotency**: `StepCount`, `Distance`, `ActiveEnergyBurned`, etc. are bucketed into 15-minute slots (`slots_15m`) keeping only the highest-priority device per slot, with `ON CONFLICT DO UPDATE` so re-importing overlapping `.zip` exports never doubles counts.
7. **`pythonw.exe` + `uvicorn` silent crash**: Under Windows `pythonw.exe`, `sys.stdout` and `sys.stderr` are `None`, which crashes `uvicorn`'s default TTY logging formatter (`AttributeError: 'NoneType' object has no attribute 'isatty'`). Keep the `sys.stdout`/`sys.stderr` redirection to `data/desktop.log` AND `log_config=None` in `app/desktop.py`.
8. **No `python-multipart` dependency**: `/api/import/upload` reads raw `request.stream()` with `X-Filename` header so `python-multipart` is not required.
9. **FastAPI `range` shadowing**: Inside route handlers that use Python's builtin `range()`, declare the query param as `range_key: str = Query("1y", alias="range")` (see `api_radar`).
10. **ECharts legend vs line color sync**: Always render charts via `components/EChart.tsx` (which normalizes `lineStyle.color` → `itemStyle.color` automatically) and use `sleekTooltip`, `sleekDataZoom`, `fmtAxisDate`, `fmtHoursHM` for consistent styling. If using `visualMap` to color a line by Y-value (e.g., `StressPage`), do NOT set `itemStyle.color` on that series or it will override `visualMap`.
11. **Apple Watch `TimeInDaylight` caveat**: Long sleeves in autumn/winter cover the watch face sensor and under-report daylight; keep the seasonal caveat rather than raising hard deficiency alarms.

---

## 5. Development, Build & Verification Commands

### Backend API Smoke Test
```powershell
python -c "
import sys; sys.path.insert(0, 'app')
from fastapi.testclient import TestClient
from backend.server import app
c = TestClient(app)
for ep in ['/api/bootstrap', '/api/overview?range=1y', '/api/body?range=1y', '/api/sleep?range=1y', '/api/stress?range=1y', '/api/radar?range=1y', '/api/fitness?range=1y']:
    r = c.get(ep); assert r.status_code == 200, (ep, r.status_code)
print('ALL ENDPOINTS OK')
"
```

### Frontend Build (Required after any `app/frontend/src/` edit)
```powershell
cd app/frontend
npm run build
```
*(If `npm install` stalls behind a local proxy in mainland China, clear `HTTP_PROXY`/`HTTPS_PROXY` and use `--registry=https://registry.npmmirror.com`.)*

### Run Desktop App
```powershell
python app/desktop.py          # Console mode (shows stdout/stderr)
pythonw app/desktop.py         # Windowless mode (logs to data/desktop.log)
```

### Git Push on Windows
If `git push` hits `curl 52 schannel: server closed abruptly`, push over HTTP/1.1:
```powershell
git -c http.version=HTTP/1.1 -c http.postBuffer=524288000 push
```

---

## 6. Planned Future Extensions
- **Bedroom Environment Integration (Qingping Air Monitor Lite)**: Add a CSV / API importer for minute-level `CO₂ (ppm)`, `PM2.5`, `Temperature`, and `Humidity` into a new `env_samples` table, then overlay CO₂ & temperature directly onto `SleepPage`'s single-night Hypnogram and add environment thresholds to `StressPage` / `SleepPage` trigger mining.
- **Blood Pressure & Annual Lab Biomarkers**: Optional table for Bluetooth upper-arm BP readings (already supported in Apple Health `BloodPressureSystolic`/`Diastolic`) and annual blood-panel milestones.
