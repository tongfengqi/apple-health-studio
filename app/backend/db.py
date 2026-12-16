"""SQLite WAL connection helper and schema definition for Vitalis."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Optional

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "vitalis.db"


def get_db_path() -> Path:
    env_path = os.environ.get("VITALIS_DB_PATH")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


def get_connection(db_path: Optional[Path] = None, readonly: bool = False) -> sqlite3.Connection:
    path = Path(db_path) if db_path else get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if readonly:
        uri = f"file:{path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    else:
        conn = sqlite3.connect(str(path), check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA temp_store=MEMORY;")
    conn.execute("PRAGMA mmap_size=268435456;")
    conn.execute("PRAGMA cache_size=-65536;")
    return conn


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS user_profile (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS import_batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    imported_at TEXT NOT NULL,
    source_path TEXT NOT NULL,
    file_size_mb REAL NOT NULL,
    elements_scanned INTEGER NOT NULL,
    new_records INTEGER NOT NULL,
    duration_sec REAL NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS slots_15m (
    metric TEXT NOT NULL,
    slot_ts INTEGER NOT NULL,
    day TEXT NOT NULL,
    priority INTEGER NOT NULL,
    value REAL NOT NULL,
    PRIMARY KEY (metric, slot_ts)
);
CREATE INDEX IF NOT EXISTS idx_slots_day ON slots_15m(day);

CREATE TABLE IF NOT EXISTS activity_summaries (
    day TEXT PRIMARY KEY,
    active_kcal REAL,
    active_goal REAL,
    exercise_min REAL,
    exercise_goal REAL,
    stand_hours REAL,
    stand_goal REAL
);

CREATE TABLE IF NOT EXISTS body_measurements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    day TEXT NOT NULL,
    metric TEXT NOT NULL,
    value REAL NOT NULL,
    source TEXT NOT NULL,
    UNIQUE(metric, ts, source)
);
CREATE INDEX IF NOT EXISTS idx_body_day ON body_measurements(day);

CREATE TABLE IF NOT EXISTS body_daily (
    day TEXT PRIMARY KEY,
    weight_kg REAL,
    weight_ema7 REAL,
    weight_ema14 REAL,
    body_fat_pct REAL,
    body_fat_ema7 REAL,
    lean_mass_kg REAL,
    fat_mass_kg REAL,
    bmi REAL,
    ffmi REAL,
    source TEXT,
    is_interpolated INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sleep_segments (
    start_ts INTEGER NOT NULL,
    end_ts INTEGER NOT NULL,
    stage TEXT NOT NULL,
    source TEXT NOT NULL,
    priority INTEGER NOT NULL,
    PRIMARY KEY (start_ts, end_ts, stage, source)
);
CREATE INDEX IF NOT EXISTS idx_sleep_seg_ts ON sleep_segments(start_ts, end_ts);

CREATE TABLE IF NOT EXISTS sleep_nights (
    day TEXT PRIMARY KEY,
    bedtime_ts INTEGER,
    wake_ts INTEGER,
    bedtime_offset_hr REAL,
    wake_offset_hr REAL,
    in_bed_min REAL,
    total_sleep_min REAL,
    deep_min REAL,
    core_min REAL,
    rem_min REAL,
    unspecified_min REAL,
    awake_min REAL,
    awakenings INTEGER,
    efficiency_pct REAL,
    sleep_score REAL,
    sleeping_hr_min REAL,
    sleeping_hr_avg REAL,
    resp_rate_avg REAL,
    spo2_avg REAL,
    spo2_min REAL,
    nocturnal_hrv REAL,
    nap_min REAL,
    primary_source TEXT
);

CREATE TABLE IF NOT EXISTS vitals_raw (
    metric TEXT NOT NULL,
    ts INTEGER NOT NULL,
    day TEXT NOT NULL,
    value REAL NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY (metric, ts, source)
);
CREATE INDEX IF NOT EXISTS idx_vitals_metric_day ON vitals_raw(metric, day);

CREATE TABLE IF NOT EXISTS heart_rate_samples (
    ts INTEGER NOT NULL,
    day TEXT NOT NULL,
    bpm REAL NOT NULL,
    priority INTEGER NOT NULL,
    PRIMARY KEY (ts, priority)
);
CREATE INDEX IF NOT EXISTS idx_hr_day ON heart_rate_samples(day);

CREATE TABLE IF NOT EXISTS workouts (
    id TEXT PRIMARY KEY,
    activity_type TEXT NOT NULL,
    day TEXT NOT NULL,
    start_ts INTEGER NOT NULL,
    end_ts INTEGER NOT NULL,
    duration_min REAL,
    active_kcal REAL,
    basal_kcal REAL,
    distance_km REAL,
    avg_hr REAL,
    max_hr REAL,
    min_hr REAL,
    avg_mets REAL,
    indoor INTEGER,
    elevation_m REAL,
    effort_score REAL,
    zone1_min REAL,
    zone2_min REAL,
    zone3_min REAL,
    zone4_min REAL,
    zone5_min REAL,
    route_file TEXT,
    source TEXT
);
CREATE INDEX IF NOT EXISTS idx_workouts_day ON workouts(day);

CREATE TABLE IF NOT EXISTS gpx_routes (
    filename TEXT PRIMARY KEY,
    workout_day TEXT,
    start_ts INTEGER,
    end_ts INTEGER,
    point_count INTEGER,
    distance_km REAL,
    elevation_gain_m REAL,
    avg_speed_kmh REAL,
    max_speed_kmh REAL,
    min_lat REAL,
    max_lat REAL,
    min_lon REAL,
    max_lon REAL,
    track_json TEXT
);

CREATE TABLE IF NOT EXISTS ecg_records (
    filename TEXT PRIMARY KEY,
    recorded_at TEXT,
    day TEXT,
    classification TEXT,
    symptoms TEXT,
    device TEXT,
    sample_rate_hz INTEGER,
    avg_bpm REAL,
    sample_count INTEGER,
    samples_json TEXT
);

CREATE TABLE IF NOT EXISTS health_events (
    event_type TEXT NOT NULL,
    start_ts INTEGER NOT NULL,
    end_ts INTEGER NOT NULL,
    day TEXT NOT NULL,
    source TEXT NOT NULL,
    detail TEXT,
    PRIMARY KEY (event_type, start_ts)
);
CREATE INDEX IF NOT EXISTS idx_events_day ON health_events(day);

CREATE TABLE IF NOT EXISTS daily_metrics (
    day TEXT PRIMARY KEY,
    steps REAL,
    distance_km REAL,
    active_kcal REAL,
    basal_kcal REAL,
    exercise_min REAL,
    stand_hours REAL,
    flights_climbed REAL,
    rhr REAL,
    walking_hr REAL,
    hrv_sdnn REAL,
    hrv_ln REAL,
    spo2_avg REAL,
    resp_rate REAL,
    vo2max REAL,
    daylight_min REAL,
    headphone_db_avg REAL,
    env_db_avg REAL,
    workout_count INTEGER,
    workout_min REAL,
    workout_kcal REAL
);

CREATE TABLE IF NOT EXISTS stress_daily (
    day TEXT PRIMARY KEY,
    stress_score REAL,
    recovery_score REAL,
    stress_level TEXT,
    hrv_z REAL,
    rhr_z REAL,
    sleep_strain_z REAL,
    resp_acwr_z REAL,
    hrv_baseline_mean REAL,
    hrv_baseline_sd REAL,
    rhr_baseline_mean REAL,
    rhr_baseline_sd REAL,
    daytime_nonworkout_hr_avg REAL,
    daytime_arousal_min REAL,
    factors_json TEXT
);

CREATE TABLE IF NOT EXISTS user_notes (
    day TEXT PRIMARY KEY,
    subjective_stress INTEGER,
    mood TEXT,
    tags_json TEXT,
    note TEXT,
    updated_at TEXT
);
"""


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    conn.commit()
