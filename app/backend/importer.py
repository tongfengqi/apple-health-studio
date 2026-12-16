"""Streaming Apple Health XML / ZIP / GPX / ECG importer with multi-device deduplication."""

from __future__ import annotations

import csv
import io
import json
import math
import os
import sqlite3
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from calendar import timegm
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import numpy as np

from .db import get_connection, init_db

TZ_SHANGHAI = timezone(timedelta(hours=8))

SLOTTED_METRICS = {
    "HKQuantityTypeIdentifierStepCount": "StepCount",
    "HKQuantityTypeIdentifierDistanceWalkingRunning": "DistanceWalkingRunning",
    "HKQuantityTypeIdentifierDistanceCycling": "DistanceCycling",
    "HKQuantityTypeIdentifierActiveEnergyBurned": "ActiveEnergyBurned",
    "HKQuantityTypeIdentifierBasalEnergyBurned": "BasalEnergyBurned",
    "HKQuantityTypeIdentifierAppleExerciseTime": "AppleExerciseTime",
    "HKQuantityTypeIdentifierAppleStandTime": "AppleStandTime",
    "HKQuantityTypeIdentifierFlightsClimbed": "FlightsClimbed",
}

BODY_METRICS = {
    "HKQuantityTypeIdentifierBodyMass": "BodyMass",
    "HKQuantityTypeIdentifierBodyFatPercentage": "BodyFatPercentage",
    "HKQuantityTypeIdentifierLeanBodyMass": "LeanBodyMass",
    "HKQuantityTypeIdentifierBodyMassIndex": "BodyMassIndex",
    "HKQuantityTypeIdentifierHeight": "Height",
}

VITALS_METRICS = {
    "HKQuantityTypeIdentifierHeartRateVariabilitySDNN": "HeartRateVariabilitySDNN",
    "HKQuantityTypeIdentifierRestingHeartRate": "RestingHeartRate",
    "HKQuantityTypeIdentifierWalkingHeartRateAverage": "WalkingHeartRateAverage",
    "HKQuantityTypeIdentifierOxygenSaturation": "OxygenSaturation",
    "HKQuantityTypeIdentifierRespiratoryRate": "RespiratoryRate",
    "HKQuantityTypeIdentifierVO2Max": "VO2Max",
    "HKQuantityTypeIdentifierHeartRateRecoveryOneMinute": "HeartRateRecoveryOneMinute",
    "HKQuantityTypeIdentifierSixMinuteWalkTestDistance": "SixMinuteWalkTestDistance",
    "HKQuantityTypeIdentifierAppleWalkingSteadiness": "AppleWalkingSteadiness",
    "HKQuantityTypeIdentifierTimeInDaylight": "TimeInDaylight",
    "HKQuantityTypeIdentifierHeadphoneAudioExposure": "HeadphoneAudioExposure",
    "HKQuantityTypeIdentifierEnvironmentalAudioExposure": "EnvironmentalAudioExposure",
    "HKQuantityTypeIdentifierWalkingSpeed": "WalkingSpeed",
    "HKQuantityTypeIdentifierWalkingStepLength": "WalkingStepLength",
    "HKQuantityTypeIdentifierWalkingDoubleSupportPercentage": "WalkingDoubleSupportPercentage",
    "HKQuantityTypeIdentifierWalkingAsymmetryPercentage": "WalkingAsymmetryPercentage",
}

EVENT_METRICS = {
    "HKCategoryTypeIdentifierHighHeartRateEvent": "HighHeartRateEvent",
    "HKCategoryTypeIdentifierLowCardioFitnessEvent": "LowCardioFitnessEvent",
    "HKCategoryTypeIdentifierAudioExposureEvent": "AudioExposureEvent",
    "HKCategoryTypeIdentifierMindfulSession": "MindfulSession",
}

SLEEP_STAGE_MAP = {
    "HKCategoryValueSleepAnalysisInBed": "InBed",
    "HKCategoryValueSleepAnalysisAsleepCore": "Core",
    "HKCategoryValueSleepAnalysisAsleepDeep": "Deep",
    "HKCategoryValueSleepAnalysisAsleepREM": "REM",
    "HKCategoryValueSleepAnalysisAsleepUnspecified": "Unspecified",
    "HKCategoryValueSleepAnalysisAwake": "Awake",
}

DECIMAL_PCT_METRICS = {"BodyFatPercentage", "OxygenSaturation", "AppleWalkingSteadiness"}


def normalize_source(src: str) -> str:
    if not src:
        return "未知设备"
    return " ".join(src.replace("\xa0", " ").split())


def source_priority(norm_src: str) -> int:
    low = norm_src.lower()
    if "apple" in low and "watch" in low:
        return 1
    if any(k in low for k in ("小米", "米家", "zepp", "igpsport", "蓝牙", "strava")):
        return 2
    if "iphone" in low or "13pm" in low:
        return 3
    return 4


def parse_hk_ts(s: str) -> Tuple[int, str]:
    """Fast timestamp parser for 'YYYY-MM-DD HH:MM:SS +0800' -> (unix_epoch_int, 'YYYY-MM-DD')."""
    if not s or len(s) < 19:
        return 0, ""
    # Fast path for +0800
    y = int(s[0:4])
    m = int(s[5:7])
    d = int(s[8:10])
    hh = int(s[11:13])
    mm = int(s[14:16])
    ss = int(s[17:19])
    utc_ts = timegm((y, m, d, hh, mm, ss, 0, 0, 0))
    offset_sec = 28800
    if len(s) >= 25 and (s[20] == "+" or s[20] == "-"):
        sign = 1 if s[20] == "+" else -1
        oh = int(s[21:23])
        om = int(s[23:25])
        offset_sec = sign * (oh * 3600 + om * 60)
    ts = utc_ts - offset_sec
    # Local date in Asia/Shanghai (+0800)
    if offset_sec == 28800:
        day = s[:10]
    else:
        dt = datetime.fromtimestamp(ts, tz=TZ_SHANGHAI)
        day = dt.strftime("%Y-%m-%d")
    return ts, day


def parse_iso_utc(s: str) -> int:
    if not s:
        return 0
    s = s.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        return int(datetime.fromisoformat(s).timestamp())
    except Exception:
        return 0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(math.sqrt(min(1.0, a)))


def parse_gpx_stream(stream: io.BufferedReader | Any, filename: str) -> Optional[Dict[str, Any]]:
    pts: List[Tuple[float, float, float, float, int]] = []
    try:
        for _, el in ET.iterparse(stream, events=("end",)):
            tag = el.tag.split("}")[-1]
            if tag == "trkpt":
                lat = float(el.attrib.get("lat", 0.0))
                lon = float(el.attrib.get("lon", 0.0))
                ele = 0.0
                spd = 0.0
                ts = 0
                for c in el:
                    ctag = c.tag.split("}")[-1]
                    if ctag == "ele" and c.text:
                        ele = float(c.text)
                    elif ctag == "time" and c.text:
                        ts = parse_iso_utc(c.text)
                    elif ctag == "extensions":
                        for ec in c:
                            if ec.tag.split("}")[-1] == "speed" and ec.text:
                                try:
                                    spd = max(0.0, float(ec.text))
                                except ValueError:
                                    pass
                pts.append((lon, lat, ele, spd, ts))
                el.clear()
    except Exception:
        return None

    if len(pts) < 2:
        return None

    start_ts = next((p[4] for p in pts if p[4] > 0), 0)
    end_ts = next((p[4] for p in reversed(pts) if p[4] > 0), start_ts)
    w_day = datetime.fromtimestamp(start_ts, tz=TZ_SHANGHAI).strftime("%Y-%m-%d") if start_ts else ""

    total_dist = 0.0
    elev_gain = 0.0
    last_ele_ref = pts[0][2]
    speeds_kmh: List[float] = []
    min_lat = max_lat = pts[0][1]
    min_lon = max_lon = pts[0][0]

    for i, (lon, lat, ele, spd, ts) in enumerate(pts):
        if lat < min_lat:
            min_lat = lat
        if lat > max_lat:
            max_lat = lat
        if lon < min_lon:
            min_lon = lon
        if lon > max_lon:
            max_lon = lon
        if i > 0:
            plon, plat, _, _, _ = pts[i - 1]
            total_dist += haversine_km(plat, plon, lat, lon)
            diff_e = ele - last_ele_ref
            if diff_e > 1.8:
                elev_gain += diff_e
                last_ele_ref = ele
            elif diff_e < -1.8:
                last_ele_ref = ele
        if spd > 0:
            speeds_kmh.append(spd * 3.6)

    dur_hr = max((end_ts - start_ts) / 3600.0, 1e-4) if end_ts > start_ts else 0.0
    avg_spd = (total_dist / dur_hr) if dur_hr > 0 else (float(np.mean(speeds_kmh)) if speeds_kmh else 0.0)
    max_spd = float(np.percentile(speeds_kmh, 99)) if speeds_kmh else avg_spd

    # Downsample to <= 260 points for smooth instant map rendering
    n = len(pts)
    if n > 260:
        idxs = np.linspace(0, n - 1, 260, dtype=int)
        sampled = [pts[int(k)] for k in idxs]
    else:
        sampled = pts

    track_compact = [
        [
            round(lon, 6),
            round(lat, 6),
            round(ele, 1),
            round(spd * 3.6, 1),
            int(ts - start_ts) if (ts and start_ts) else 0,
        ]
        for (lon, lat, ele, spd, ts) in sampled
    ]

    return {
        "filename": filename,
        "workout_day": w_day,
        "start_ts": start_ts,
        "end_ts": end_ts,
        "point_count": n,
        "distance_km": round(total_dist, 3),
        "elevation_gain_m": round(elev_gain, 1),
        "avg_speed_kmh": round(avg_spd, 2),
        "max_speed_kmh": round(max_spd, 2),
        "min_lat": round(min_lat, 6),
        "max_lat": round(max_lat, 6),
        "min_lon": round(min_lon, 6),
        "max_lon": round(max_lon, 6),
        "track_json": json.dumps(track_compact, separators=(",", ":")),
    }


def parse_ecg_bytes(raw_bytes: bytes, filename: str) -> Optional[Dict[str, Any]]:
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    lines = text.splitlines()
    meta: Dict[str, str] = {}
    samples: List[float] = []
    in_wave = False
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if not in_wave:
            # Check if numeric voltage line
            try:
                val = float(s.split(",")[0])
                in_wave = True
                samples.append(round(val, 2))
                continue
            except ValueError:
                pass
            parts = next(csv.reader([s]))
            if len(parts) >= 2:
                meta[parts[0].strip()] = parts[1].strip()
        else:
            try:
                samples.append(round(float(s.split(",")[0]), 2))
            except ValueError:
                pass

    if not samples:
        return None

    recorded_at = meta.get("记录日期") or meta.get("Recorded Date") or ""
    day = recorded_at[:10] if len(recorded_at) >= 10 else ""
    classification = meta.get("分类") or meta.get("Classification") or "未知"
    symptoms = meta.get("症状") or meta.get("Symptoms") or ""
    device = meta.get("设备") or meta.get("Device") or "Apple Watch"
    sr_str = meta.get("采样速率") or meta.get("Sample Rate") or "512"
    sr_digits = "".join(ch for ch in sr_str if ch.isdigit())
    sample_rate = int(sr_digits) if sr_digits else 512

    # Estimate avg BPM from R-peaks
    arr = np.asarray(samples, dtype=np.float64)
    # Remove baseline wander via centered 0.6s moving average
    win = max(int(sample_rate * 0.6), 5)
    kernel = np.ones(win) / win
    baseline = np.convolve(arr, kernel, mode="same")
    clean = arr - baseline
    thr = max(float(np.percentile(clean, 97)) * 0.55, 180.0)
    min_dist = int(sample_rate * 0.35)
    peaks: List[int] = []
    i = 1
    n = len(clean)
    while i < n - 1:
        if clean[i] > thr and clean[i] >= clean[i - 1] and clean[i] >= clean[i + 1]:
            if not peaks or (i - peaks[-1]) >= min_dist:
                peaks.append(i)
                i += min_dist
                continue
            elif clean[i] > clean[peaks[-1]]:
                peaks[-1] = i
        i += 1
    avg_bpm = 0.0
    if len(peaks) >= 2:
        rr = np.diff(peaks) / float(sample_rate)
        rr = rr[(rr > 0.3) & (rr < 2.0)]
        if len(rr) > 0:
            avg_bpm = round(float(60.0 / np.median(rr)), 1)

    return {
        "filename": filename,
        "recorded_at": recorded_at,
        "day": day,
        "classification": classification,
        "symptoms": symptoms,
        "device": device,
        "sample_rate_hz": sample_rate,
        "avg_bpm": avg_bpm,
        "sample_count": len(samples),
        "samples_json": json.dumps(samples, separators=(",", ":")),
    }


def _parse_float_prefix(val_str: str) -> Optional[float]:
    if not val_str:
        return None
    part = val_str.strip().split()[0]
    try:
        return float(part)
    except ValueError:
        return None


def _resolve_input_source(source_path: str | Path) -> Tuple[str, Path, Optional[Path]]:
    """
    Returns (mode, target_path, dir_root):
      - mode == 'zip': target_path is .zip
      - mode == 'xml': target_path is .xml, dir_root is apple_health_export dir
    """
    p = Path(source_path)
    if not p.exists():
        raise FileNotFoundError(f"路径不存在: {p}")

    if p.is_file():
        if p.suffix.lower() == ".zip":
            return "zip", p, None
        if p.suffix.lower() == ".xml":
            return "xml", p, p.parent
        raise ValueError(f"不支持的文件类型: {p.name}（仅支持 .zip 或 .xml）")

    # Directory: search self or apple_health_export child
    candidates_dirs = [p]
    sub = p / "apple_health_export"
    if sub.is_dir():
        candidates_dirs.insert(0, sub)

    for d in candidates_dirs:
        xmls = [
            f
            for f in d.iterdir()
            if f.is_file() and f.suffix.lower() == ".xml" and f.name.lower() != "export_cda.xml"
        ]
        if xmls:
            xmls.sort(key=lambda x: x.stat().st_size, reverse=True)
            return "xml", xmls[0], d

    # Fallback: check for a zip inside folder
    zips = [f for f in p.iterdir() if f.is_file() and f.suffix.lower() == ".zip"]
    if zips:
        zips.sort(key=lambda x: x.stat().st_size, reverse=True)
        return "zip", zips[0], None

    raise FileNotFoundError(f"在目录中未找到 Apple Health 导出 XML 或 ZIP: {p}")


class ImportProgress:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = False
        self.phase = "idle"
        self.elements_scanned = 0
        self.estimated_total = 4_000_000
        self.percent = 0.0
        self.message = "等待导入"
        self.last_result: Optional[Dict[str, Any]] = None
        self.error: Optional[str] = None

    def update(self, **kwargs: Any) -> None:
        with self.lock:
            for k, v in kwargs.items():
                setattr(self, k, v)

    def snapshot(self) -> Dict[str, Any]:
        with self.lock:
            return {
                "running": self.running,
                "phase": self.phase,
                "elements_scanned": self.elements_scanned,
                "estimated_total": self.estimated_total,
                "percent": round(self.percent, 1),
                "message": self.message,
                "last_result": self.last_result,
                "error": self.error,
            }


PROGRESS = ImportProgress()


def run_import(
    source_path: str | Path,
    db_path: Optional[Path] = None,
    progress: Optional[ImportProgress] = None,
    rebuild_analytics_fn: Optional[Callable[[sqlite3.Connection], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    prog = progress or PROGRESS
    t0 = time.time()
    mode, target_path, dir_root = _resolve_input_source(source_path)

    file_size_mb = round(target_path.stat().st_size / (1024**2), 2)
    prog.update(
        running=True,
        phase="scanning_xml",
        elements_scanned=0,
        percent=2.0,
        message=f"正在流式读取 {target_path.name} ({file_size_mb} MB)...",
        error=None,
    )

    conn = get_connection(db_path)
    init_db(conn)

    # Accumulators
    slot_buckets: Dict[Tuple[str, int, str], Dict[int, float]] = defaultdict(lambda: defaultdict(float))
    hr_best: Dict[int, Tuple[int, str, float]] = {}  # ts -> (priority, day, bpm)
    vitals_rows: List[Tuple[str, int, str, float, str]] = []
    body_rows: List[Tuple[int, str, str, float, str]] = []
    sleep_rows: List[Tuple[int, int, str, str, int]] = []
    event_rows: List[Tuple[str, int, int, str, str, str]] = []
    activity_rows: List[Tuple[str, float, float, float, float, float, float]] = []
    workout_rows: List[Tuple[Any, ...]] = []

    profile_kv: Dict[str, str] = {}
    elements_scanned = 0
    new_records_count = 0

    def flush_batches() -> int:
        nonlocal vitals_rows, body_rows, sleep_rows, event_rows, activity_rows, workout_rows, hr_best
        inserted = 0
        cur = conn.cursor()
        if vitals_rows:
            cur.executemany(
                "INSERT OR IGNORE INTO vitals_raw(metric, ts, day, value, source) VALUES (?,?,?,?,?)",
                vitals_rows,
            )
            inserted += max(cur.rowcount, 0)
            vitals_rows.clear()
        if body_rows:
            cur.executemany(
                "INSERT OR IGNORE INTO body_measurements(ts, day, metric, value, source) VALUES (?,?,?,?,?)",
                body_rows,
            )
            inserted += max(cur.rowcount, 0)
            body_rows.clear()
        if sleep_rows:
            cur.executemany(
                "INSERT OR IGNORE INTO sleep_segments(start_ts, end_ts, stage, source, priority) VALUES (?,?,?,?,?)",
                sleep_rows,
            )
            inserted += max(cur.rowcount, 0)
            sleep_rows.clear()
        if event_rows:
            cur.executemany(
                "INSERT OR IGNORE INTO health_events(event_type, start_ts, end_ts, day, source, detail) VALUES (?,?,?,?,?,?)",
                event_rows,
            )
            inserted += max(cur.rowcount, 0)
            event_rows.clear()
        if activity_rows:
            cur.executemany(
                """
                INSERT INTO activity_summaries(day, active_kcal, active_goal, exercise_min, exercise_goal, stand_hours, stand_goal)
                VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(day) DO UPDATE SET
                    active_kcal=excluded.active_kcal,
                    active_goal=excluded.active_goal,
                    exercise_min=excluded.exercise_min,
                    exercise_goal=excluded.exercise_goal,
                    stand_hours=excluded.stand_hours,
                    stand_goal=excluded.stand_goal
                """,
                activity_rows,
            )
            inserted += len(activity_rows)
            activity_rows.clear()
        if workout_rows:
            cur.executemany(
                """
                INSERT INTO workouts(
                    id, activity_type, day, start_ts, end_ts, duration_min,
                    active_kcal, basal_kcal, distance_km, avg_hr, max_hr, min_hr,
                    avg_mets, indoor, elevation_m, effort_score,
                    zone1_min, zone2_min, zone3_min, zone4_min, zone5_min,
                    route_file, source
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    duration_min=excluded.duration_min,
                    active_kcal=excluded.active_kcal,
                    basal_kcal=excluded.basal_kcal,
                    distance_km=excluded.distance_km,
                    avg_hr=excluded.avg_hr,
                    max_hr=excluded.max_hr,
                    min_hr=excluded.min_hr,
                    avg_mets=excluded.avg_mets,
                    elevation_m=excluded.elevation_m,
                    effort_score=excluded.effort_score,
                    zone1_min=excluded.zone1_min,
                    zone2_min=excluded.zone2_min,
                    zone3_min=excluded.zone3_min,
                    zone4_min=excluded.zone4_min,
                    zone5_min=excluded.zone5_min,
                    route_file=COALESCE(excluded.route_file, workouts.route_file)
                """,
                workout_rows,
            )
            inserted += len(workout_rows)
            workout_rows.clear()
        if len(hr_best) >= 60000:
            hr_list = [(ts, d, bpm, prio) for ts, (prio, d, bpm) in hr_best.items()]
            cur.executemany(
                "INSERT OR IGNORE INTO heart_rate_samples(ts, day, bpm, priority) VALUES (?,?,?,?)",
                hr_list,
            )
            inserted += max(cur.rowcount, 0)
            hr_best.clear()
        conn.commit()
        return inserted

    def process_xml_stream(xml_stream: Any, est_total: int) -> None:
        nonlocal elements_scanned, new_records_count
        prog.update(estimated_total=max(est_total, 100_000))

        for _, elem in ET.iterparse(xml_stream, events=("end",)):
            tag = elem.tag
            elements_scanned += 1

            if tag == "Record":
                rtype = elem.attrib.get("type", "")
                if rtype in SLOTTED_METRICS:
                    val_s = elem.attrib.get("value")
                    sdate = elem.attrib.get("startDate", "")
                    if val_s and sdate:
                        try:
                            val = float(val_s)
                        except ValueError:
                            val = 0.0
                        if val > 0:
                            ts, day = parse_hk_ts(sdate)
                            if ts:
                                slot_ts = (ts // 900) * 900
                                prio = source_priority(normalize_source(elem.attrib.get("sourceName", "")))
                                slot_buckets[(SLOTTED_METRICS[rtype], slot_ts, day)][prio] += val

                elif rtype == "HKQuantityTypeIdentifierHeartRate":
                    val_s = elem.attrib.get("value")
                    sdate = elem.attrib.get("startDate", "")
                    if val_s and sdate:
                        try:
                            bpm = float(val_s)
                        except ValueError:
                            bpm = 0.0
                        if 25.0 <= bpm <= 240.0:
                            ts, day = parse_hk_ts(sdate)
                            if ts:
                                prio = source_priority(normalize_source(elem.attrib.get("sourceName", "")))
                                prev = hr_best.get(ts)
                                if prev is None or prio < prev[0]:
                                    hr_best[ts] = (prio, day, round(bpm, 1))

                elif rtype in BODY_METRICS:
                    val_s = elem.attrib.get("value")
                    sdate = elem.attrib.get("startDate", "")
                    if val_s and sdate:
                        try:
                            val = float(val_s)
                        except ValueError:
                            val = 0.0
                        if val > 0:
                            metric = BODY_METRICS[rtype]
                            if metric in DECIMAL_PCT_METRICS and val <= 1.5:
                                val *= 100.0
                            ts, day = parse_hk_ts(sdate)
                            src = normalize_source(elem.attrib.get("sourceName", ""))
                            body_rows.append((ts, day, metric, round(val, 3), src))

                elif rtype in VITALS_METRICS:
                    val_s = elem.attrib.get("value")
                    sdate = elem.attrib.get("startDate", "")
                    if val_s and sdate:
                        try:
                            val = float(val_s)
                        except ValueError:
                            val = -1.0
                        if val >= 0:
                            metric = VITALS_METRICS[rtype]
                            if metric in DECIMAL_PCT_METRICS and 0 < val <= 1.5:
                                val *= 100.0
                            elif metric == "WalkingDoubleSupportPercentage" and 0 < val < 1.0:
                                val *= 100.0
                            ts, day = parse_hk_ts(sdate)
                            src = normalize_source(elem.attrib.get("sourceName", ""))
                            vitals_rows.append((metric, ts, day, round(val, 4), src))

                elif rtype == "HKCategoryTypeIdentifierSleepAnalysis":
                    stage = SLEEP_STAGE_MAP.get(elem.attrib.get("value", ""))
                    sdate = elem.attrib.get("startDate", "")
                    edate = elem.attrib.get("endDate", "")
                    if stage and sdate and edate:
                        ts_s, _ = parse_hk_ts(sdate)
                        ts_e, _ = parse_hk_ts(edate)
                        if ts_e > ts_s and (ts_e - ts_s) <= 18 * 3600:
                            src = normalize_source(elem.attrib.get("sourceName", ""))
                            sleep_rows.append((ts_s, ts_e, stage, src, source_priority(src)))

                elif rtype in EVENT_METRICS:
                    sdate = elem.attrib.get("startDate", "")
                    edate = elem.attrib.get("endDate", "") or sdate
                    if sdate:
                        ts_s, day = parse_hk_ts(sdate)
                        ts_e, _ = parse_hk_ts(edate)
                        src = normalize_source(elem.attrib.get("sourceName", ""))
                        detail = ""
                        for child in elem:
                            if child.tag == "MetadataEntry":
                                k = child.attrib.get("key", "")
                                v = child.attrib.get("value", "")
                                if k or v:
                                    detail = f"{k}={v}"
                                    break
                        event_rows.append((EVENT_METRICS[rtype], ts_s, max(ts_e, ts_s), day, src, detail))

                elem.clear()

            elif tag == "Workout":
                wtype_raw = elem.attrib.get("workoutActivityType", "Unknown")
                wtype = wtype_raw.replace("HKWorkoutActivityType", "")
                sdate = elem.attrib.get("startDate", "")
                edate = elem.attrib.get("endDate", "") or sdate
                dur_s = elem.attrib.get("duration")
                dur_unit = elem.attrib.get("durationUnit", "min")
                src = normalize_source(elem.attrib.get("sourceName", ""))

                dur_min = float(dur_s) if dur_s else 0.0
                if dur_unit == "s":
                    dur_min /= 60.0
                elif dur_unit == "hr":
                    dur_min *= 60.0

                ts_s, day = parse_hk_ts(sdate)
                ts_e, _ = parse_hk_ts(edate)
                if dur_min <= 0 and ts_e > ts_s:
                    dur_min = (ts_e - ts_s) / 60.0

                active_kcal = None
                basal_kcal = None
                dist_km = None
                avg_hr = None
                max_hr = None
                min_hr = None
                avg_mets = None
                indoor = None
                elevation_m = None
                effort_score = None
                zones: List[Tuple[float, float]] = []
                route_file = None

                for child in elem:
                    ctag = child.tag
                    if ctag == "MetadataEntry":
                        k = child.attrib.get("key", "")
                        v = child.attrib.get("value", "")
                        if k == "HKIndoorWorkout":
                            indoor = 1 if v == "1" else 0
                        elif k == "HKElevationAscended":
                            fv = _parse_float_prefix(v)
                            if fv is not None:
                                elevation_m = round(fv / 100.0 if "cm" in v else fv, 2)
                        elif k == "HKAverageMETs":
                            avg_mets = _parse_float_prefix(v)
                    elif ctag == "WorkoutStatistics":
                        st = child.attrib.get("type", "")
                        if st == "HKQuantityTypeIdentifierActiveEnergyBurned":
                            active_kcal = _parse_float_prefix(child.attrib.get("sum", ""))
                        elif st == "HKQuantityTypeIdentifierBasalEnergyBurned":
                            basal_kcal = _parse_float_prefix(child.attrib.get("sum", ""))
                        elif st in (
                            "HKQuantityTypeIdentifierDistanceWalkingRunning",
                            "HKQuantityTypeIdentifierDistanceCycling",
                        ):
                            dval = _parse_float_prefix(child.attrib.get("sum", ""))
                            if dval is not None:
                                u = child.attrib.get("unit", "km")
                                dist_km = dval / 1000.0 if u == "m" else dval
                        elif st == "HKQuantityTypeIdentifierHeartRate":
                            avg_hr = _parse_float_prefix(child.attrib.get("average", ""))
                            max_hr = _parse_float_prefix(child.attrib.get("maximum", ""))
                            min_hr = _parse_float_prefix(child.attrib.get("minimum", ""))
                    elif ctag == "WorkoutZoneGroup" and child.attrib.get("type") == "HKQuantityTypeIdentifierHeartRate":
                        for z in child:
                            if z.tag == "WorkoutZone":
                                zmax = _parse_float_prefix(z.attrib.get("maximum", ""))
                                if zmax is None:
                                    zmax = 999.0
                                zdur = _parse_float_prefix(z.attrib.get("duration", "")) or 0.0
                                if z.attrib.get("durationUnit") == "s":
                                    zdur /= 60.0
                                zones.append((zmax, round(zdur, 2)))
                    elif ctag == "WorkoutRoute":
                        for rc in child:
                            if rc.tag == "FileReference":
                                p_attr = rc.attrib.get("path", "")
                                if p_attr:
                                    route_file = os.path.basename(p_attr)

                # Legacy attribute fallback (older iOS exports)
                if active_kcal is None and elem.attrib.get("totalEnergyBurned"):
                    active_kcal = _parse_float_prefix(elem.attrib.get("totalEnergyBurned", ""))
                if dist_km is None and elem.attrib.get("totalDistance"):
                    dval = _parse_float_prefix(elem.attrib.get("totalDistance", ""))
                    if dval is not None:
                        u = elem.attrib.get("totalDistanceUnit", "km")
                        dist_km = dval / 1000.0 if u == "m" else dval

                zones.sort(key=lambda x: x[0])
                z_vals = [zones[i][1] if i < len(zones) else None for i in range(5)]

                wid = f"{wtype}|{ts_s}|{src}"
                workout_rows.append((
                    wid, wtype, day, ts_s, ts_e, round(dur_min, 2),
                    round(active_kcal, 1) if active_kcal is not None else None,
                    round(basal_kcal, 1) if basal_kcal is not None else None,
                    round(dist_km, 3) if dist_km is not None else None,
                    round(avg_hr, 1) if avg_hr is not None else None,
                    round(max_hr, 1) if max_hr is not None else None,
                    round(min_hr, 1) if min_hr is not None else None,
                    round(avg_mets, 2) if avg_mets is not None else None,
                    indoor, elevation_m, effort_score,
                    z_vals[0], z_vals[1], z_vals[2], z_vals[3], z_vals[4],
                    route_file, src,
                ))
                elem.clear()

            elif tag == "ActivitySummary":
                dc = elem.attrib.get("dateComponents", "")
                if dc:
                    activity_rows.append((
                        dc,
                        float(elem.attrib.get("activeEnergyBurned") or 0.0),
                        float(elem.attrib.get("activeEnergyBurnedGoal") or 0.0),
                        float(elem.attrib.get("appleExerciseTime") or 0.0),
                        float(elem.attrib.get("appleExerciseTimeGoal") or 0.0),
                        float(elem.attrib.get("appleStandHours") or 0.0),
                        float(elem.attrib.get("appleStandHoursGoal") or 0.0),
                    ))
                elem.clear()

            elif tag == "Me":
                dob = elem.attrib.get("HKCharacteristicTypeIdentifierDateOfBirth", "")
                sex = elem.attrib.get("HKCharacteristicTypeIdentifierBiologicalSex", "")
                if dob:
                    profile_kv["date_of_birth"] = dob
                if sex:
                    profile_kv["biological_sex"] = "male" if "Male" in sex else ("female" if "Female" in sex else sex)
                elem.clear()

            elif tag == "ExportDate":
                val = elem.attrib.get("value", "")
                if val:
                    profile_kv["latest_export_date"] = val[:19]
                elem.clear()

            elif tag in ("Correlation", "Audiogram", "ClinicalRecord"):
                elem.clear()

            if elements_scanned % 150_000 == 0:
                new_records_count += flush_batches()
                pct = min(65.0, 5.0 + 60.0 * (elements_scanned / max(prog.estimated_total, 1)))
                prog.update(
                    elements_scanned=elements_scanned,
                    percent=pct,
                    message=f"正在解析健康记录: 已扫描 {elements_scanned:,} 个 XML 节点...",
                )

    try:
        gpx_items: List[Tuple[str, Callable[[], Any]]] = []
        ecg_items: List[Tuple[str, Callable[[], bytes]]] = []

        if mode == "zip":
            with zipfile.ZipFile(target_path, "r") as zf:
                infos = zf.infolist()
                xml_infos = [
                    inf
                    for inf in infos
                    if not inf.is_dir()
                    and inf.filename.lower().endswith(".xml")
                    and Path(inf.filename).name.lower() != "export_cda.xml"
                ]
                if not xml_infos:
                    raise FileNotFoundError("压缩包内未找到 Apple Health XML 文件")
                xml_infos.sort(key=lambda x: x.file_size, reverse=True)
                main_info = xml_infos[0]
                est_elems = max(int(main_info.file_size / 245), 100_000)

                with zf.open(main_info, "r") as xstream:
                    process_xml_stream(xstream, est_elems)

                # Collect GPX & ECG from zip
                gpx_infos = [inf for inf in infos if not inf.is_dir() and inf.filename.lower().endswith(".gpx")]
                ecg_infos = [
                    inf
                    for inf in infos
                    if not inf.is_dir()
                    and "electrocardiograms/" in inf.filename.lower().replace("\\", "/")
                    and inf.filename.lower().endswith(".csv")
                ]

                prog.update(phase="importing_routes_ecg", percent=70.0, message=f"正在写入运动轨迹 ({len(gpx_infos)} 条) 与心电图 ({len(ecg_infos)} 份)...")
                gpx_rows = []
                for inf in gpx_infos:
                    fname = Path(inf.filename).name
                    with zf.open(inf, "r") as gs:
                        parsed = parse_gpx_stream(gs, fname)
                        if parsed:
                            gpx_rows.append(tuple(parsed.values()))
                if gpx_rows:
                    conn.executemany(
                        """
                        INSERT OR REPLACE INTO gpx_routes(
                            filename, workout_day, start_ts, end_ts, point_count,
                            distance_km, elevation_gain_m, avg_speed_kmh, max_speed_kmh,
                            min_lat, max_lat, min_lon, max_lon, track_json
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        gpx_rows,
                    )
                    new_records_count += len(gpx_rows)

                ecg_rows = []
                for inf in ecg_infos:
                    fname = Path(inf.filename).name
                    with zf.open(inf, "r") as es:
                        parsed = parse_ecg_bytes(es.read(), fname)
                        if parsed:
                            ecg_rows.append(tuple(parsed.values()))
                if ecg_rows:
                    conn.executemany(
                        """
                        INSERT OR REPLACE INTO ecg_records(
                            filename, recorded_at, day, classification, symptoms,
                            device, sample_rate_hz, avg_bpm, sample_count, samples_json
                        ) VALUES (?,?,?,?,?,?,?,?,?,?)
                        """,
                        ecg_rows,
                    )
                    new_records_count += len(ecg_rows)
        else:
            est_elems = max(int(target_path.stat().st_size / 245), 100_000)
            with open(target_path, "rb") as xstream:
                process_xml_stream(xstream, est_elems)

            assert dir_root is not None
            gpx_dir = dir_root / "workout-routes"
            ecg_dir = dir_root / "electrocardiograms"
            gpx_files = sorted(gpx_dir.glob("*.gpx")) if gpx_dir.is_dir() else []
            ecg_files = sorted(ecg_dir.glob("*.csv")) if ecg_dir.is_dir() else []

            prog.update(phase="importing_routes_ecg", percent=70.0, message=f"正在写入运动轨迹 ({len(gpx_files)} 条) 与心电图 ({len(ecg_files)} 份)...")
            gpx_rows = []
            for gf in gpx_files:
                with open(gf, "rb") as gs:
                    parsed = parse_gpx_stream(gs, gf.name)
                    if parsed:
                        gpx_rows.append(tuple(parsed.values()))
            if gpx_rows:
                conn.executemany(
                    """
                    INSERT OR REPLACE INTO gpx_routes(
                        filename, workout_day, start_ts, end_ts, point_count,
                        distance_km, elevation_gain_m, avg_speed_kmh, max_speed_kmh,
                        min_lat, max_lat, min_lon, max_lon, track_json
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    gpx_rows,
                )
                new_records_count += len(gpx_rows)

            ecg_rows = []
            for ef in ecg_files:
                parsed = parse_ecg_bytes(ef.read_bytes(), ef.name)
                if parsed:
                    ecg_rows.append(tuple(parsed.values()))
            if ecg_rows:
                conn.executemany(
                    """
                    INSERT OR REPLACE INTO ecg_records(
                        filename, recorded_at, day, classification, symptoms,
                        device, sample_rate_hz, avg_bpm, sample_count, samples_json
                    ) VALUES (?,?,?,?,?,?,?,?,?,?)
                    """,
                    ecg_rows,
                )
                new_records_count += len(ecg_rows)

        # Final flush of XML records + remaining heart rate samples
        new_records_count += flush_batches()
        if hr_best:
            hr_list = [(ts, d, bpm, prio) for ts, (prio, d, bpm) in hr_best.items()]
            cur = conn.cursor()
            cur.executemany(
                "INSERT OR IGNORE INTO heart_rate_samples(ts, day, bpm, priority) VALUES (?,?,?,?)",
                hr_list,
            )
            new_records_count += max(cur.rowcount, 0)
            hr_best.clear()

        # Flush 15-min deduplicated activity slots
        prog.update(phase="dedup_slots", percent=78.0, message="正在执行多设备 15 分钟时间槽去重合并...")
        slot_rows = []
        for (metric, slot_ts, day), prio_map in slot_buckets.items():
            best_prio = min(prio_map.keys())
            slot_rows.append((metric, slot_ts, day, best_prio, round(prio_map[best_prio], 4)))
        slot_buckets.clear()

        if slot_rows:
            conn.executemany(
                """
                INSERT INTO slots_15m(metric, slot_ts, day, priority, value) VALUES (?,?,?,?,?)
                ON CONFLICT(metric, slot_ts) DO UPDATE SET
                    value = CASE
                        WHEN excluded.priority < slots_15m.priority THEN excluded.value
                        WHEN excluded.priority = slots_15m.priority AND excluded.value > slots_15m.value THEN excluded.value
                        ELSE slots_15m.value
                    END,
                    priority = MIN(slots_15m.priority, excluded.priority)
                """,
                slot_rows,
            )
            new_records_count += len(slot_rows)

        # Store profile metadata
        for pk, pv in profile_kv.items():
            conn.execute("INSERT OR REPLACE INTO user_profile(key, value) VALUES (?, ?)", (pk, pv))

        # Infer latest height into user_profile
        h_row = conn.execute(
            "SELECT value FROM body_measurements WHERE metric='Height' ORDER BY ts DESC LIMIT 1"
        ).fetchone()
        if h_row:
            conn.execute("INSERT OR REPLACE INTO user_profile(key, value) VALUES ('height_cm', ?)", (str(h_row["value"]),))

        conn.commit()

        # Rebuild materialized analytics tables
        analytics_summary: Dict[str, Any] = {}
        if rebuild_analytics_fn is not None:
            prog.update(phase="analytics", percent=88.0, message="正在重构体成分 EMA、睡眠分期评分与个人压力基线模型...")
            analytics_summary = rebuild_analytics_fn(conn)

        elapsed = round(time.time() - t0, 2)
        imported_at = datetime.now(TZ_SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            """
            INSERT INTO import_batches(imported_at, source_path, file_size_mb, elements_scanned, new_records, duration_sec, status)
            VALUES (?,?,?,?,?,?,?)
            """,
            (imported_at, str(target_path), file_size_mb, elements_scanned, new_records_count, elapsed, "success"),
        )
        conn.commit()

        result = {
            "imported_at": imported_at,
            "source_path": str(target_path),
            "file_size_mb": file_size_mb,
            "elements_scanned": elements_scanned,
            "new_records": new_records_count,
            "duration_sec": elapsed,
            "analytics": analytics_summary,
        }
        prog.update(
            running=False,
            phase="done",
            elements_scanned=elements_scanned,
            percent=100.0,
            message=f"同步完成！扫描 {elements_scanned:,} 个节点，耗时 {elapsed} 秒。",
            last_result=result,
        )
        return result

    except Exception as exc:
        prog.update(
            running=False,
            phase="error",
            message=f"导入失败: {exc}",
            error=str(exc),
        )
        raise
    finally:
        conn.close()
