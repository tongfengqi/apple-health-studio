"""Materialized physiological analytics engine (Body Composition, Sleep, Personal Stress)."""

from __future__ import annotations

import json
import math
import sqlite3
import time
from bisect import bisect_left, bisect_right
from calendar import timegm
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

TZ_SHANGHAI = timezone(timedelta(hours=8))

STAGE_RANK = {
    "Deep": 5,
    "REM": 4,
    "Core": 3,
    "Unspecified": 2,
    "Awake": 1,
    "InBed": 0,
}


def _day_to_midnight_ts(day: str) -> int:
    y = int(day[0:4])
    m = int(day[5:7])
    d = int(day[8:10])
    return timegm((y, m, d, 0, 0, 0, 0, 0, 0)) - 28800


def _ts_to_local_dt(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, tz=TZ_SHANGHAI)


def _fmt_offset_clock(offset_hr: Optional[float]) -> str:
    if offset_hr is None:
        return "--:--"
    tot_min = int(round(offset_hr * 60)) % 1440
    return f"{tot_min // 60:02d}:{tot_min % 60:02d}"


def build_daily_metrics(conn: sqlite3.Connection) -> int:
    """Aggregate 15-min deduplicated slots, vitals, and workouts into daily_metrics."""
    slot_agg: Dict[str, Dict[str, float]] = defaultdict(dict)
    for row in conn.execute(
        "SELECT day, metric, SUM(value) AS total FROM slots_15m GROUP BY day, metric"
    ):
        slot_agg[row["day"]][row["metric"]] = float(row["total"] or 0.0)

    act_agg: Dict[str, sqlite3.Row] = {}
    for row in conn.execute("SELECT * FROM activity_summaries"):
        act_agg[row["day"]] = row

    vitals_agg: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    for row in conn.execute("SELECT day, metric, value FROM vitals_raw"):
        vitals_agg[row["day"]][row["metric"]].append(float(row["value"]))

    w_agg: Dict[str, Tuple[int, float, float]] = {}
    for row in conn.execute(
        "SELECT day, COUNT(*) AS cnt, COALESCE(SUM(duration_min),0) AS dur, COALESCE(SUM(active_kcal),0) AS kcal FROM workouts GROUP BY day"
    ):
        w_agg[row["day"]] = (int(row["cnt"]), float(row["dur"]), float(row["kcal"]))

    all_days = sorted(set(slot_agg.keys()) | set(act_agg.keys()) | set(vitals_agg.keys()) | set(w_agg.keys()))

    rows_out: List[Tuple[Any, ...]] = []
    for day in all_days:
        sm = slot_agg.get(day, {})
        ac = act_agg.get(day)
        vm = vitals_agg.get(day, {})
        wc, wdur, wkcal = w_agg.get(day, (0, 0.0, 0.0))

        steps = sm.get("StepCount")
        dist_km = sm.get("DistanceWalkingRunning")
        active_kcal = sm.get("ActiveEnergyBurned")
        if (active_kcal is None or active_kcal == 0) and ac and ac["active_kcal"]:
            active_kcal = float(ac["active_kcal"])
        basal_kcal = sm.get("BasalEnergyBurned")
        ex_min = sm.get("AppleExerciseTime")
        if (ex_min is None or ex_min == 0) and ac and ac["exercise_min"]:
            ex_min = float(ac["exercise_min"])
        stand_hrs = float(ac["stand_hours"]) if ac and ac["stand_hours"] is not None else (
            round(sm["AppleStandTime"] / 60.0, 1) if "AppleStandTime" in sm else None
        )
        flights = sm.get("FlightsClimbed")

        rhr_list = vm.get("RestingHeartRate")
        rhr = round(float(np.median(rhr_list)), 1) if rhr_list else None

        whr_list = vm.get("WalkingHeartRateAverage")
        walking_hr = round(float(np.median(whr_list)), 1) if whr_list else None

        hrv_list = vm.get("HeartRateVariabilitySDNN")
        hrv_sdnn = round(float(np.median(hrv_list)), 2) if hrv_list else None
        hrv_ln = round(float(math.log(max(hrv_sdnn, 1.0))), 4) if hrv_sdnn and hrv_sdnn > 0 else None

        spo2_list = vm.get("OxygenSaturation")
        spo2_avg = round(float(np.mean(spo2_list)), 2) if spo2_list else None

        resp_list = vm.get("RespiratoryRate")
        resp_rate = round(float(np.median(resp_list)), 2) if resp_list else None

        vo2_list = vm.get("VO2Max")
        vo2max = round(float(np.median(vo2_list)), 2) if vo2_list else None

        dl_list = vm.get("TimeInDaylight")
        daylight_min = round(float(np.sum(dl_list)), 1) if dl_list else None

        hp_list = vm.get("HeadphoneAudioExposure")
        headphone_db = round(float(np.mean(hp_list)), 1) if hp_list else None

        env_list = vm.get("EnvironmentalAudioExposure")
        env_db = round(float(np.mean(env_list)), 1) if env_list else None

        rows_out.append((
            day,
            round(steps, 0) if steps is not None else None,
            round(dist_km, 2) if dist_km is not None else None,
            round(active_kcal, 1) if active_kcal is not None else None,
            round(basal_kcal, 1) if basal_kcal is not None else None,
            round(ex_min, 1) if ex_min is not None else None,
            stand_hrs,
            round(flights, 0) if flights is not None else None,
            rhr, walking_hr, hrv_sdnn, hrv_ln, spo2_avg, resp_rate, vo2max,
            daylight_min, headphone_db, env_db, wc, round(wdur, 1), round(wkcal, 1),
        ))

    conn.execute("DELETE FROM daily_metrics")
    conn.executemany(
        """
        INSERT INTO daily_metrics(
            day, steps, distance_km, active_kcal, basal_kcal, exercise_min, stand_hours,
            flights_climbed, rhr, walking_hr, hrv_sdnn, hrv_ln, spo2_avg, resp_rate, vo2max,
            daylight_min, headphone_db_avg, env_db_avg, workout_count, workout_min, workout_kcal
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        rows_out,
    )
    conn.commit()
    return len(rows_out)


def _body_src_rank(src: str) -> int:
    if src == "米家":
        return 1
    if src == "手动记录":
        return 2
    if src == "派健康":
        return 3
    return 4


def build_body_analytics(conn: sqlite3.Connection) -> int:
    """Materialize body_daily with time-aware 7d/14d EMA, Fat Mass, Lean Mass, BMI, and FFMI."""
    h_row = conn.execute("SELECT value FROM user_profile WHERE key='height_cm'").fetchone()
    height_m = float(h_row["value"]) / 100.0 if h_row else 1.83

    per_day: Dict[str, Dict[str, List[Tuple[int, str, float]]]] = defaultdict(lambda: defaultdict(list))
    for row in conn.execute(
        "SELECT day, ts, metric, value, source FROM body_measurements WHERE metric != 'Height' ORDER BY ts ASC"
    ):
        per_day[row["day"]][row["metric"]].append((_body_src_rank(row["source"]), row["source"], float(row["value"])))

    days = sorted(per_day.keys())
    records: List[Dict[str, Any]] = []
    for day in days:
        m_map = per_day[day]

        def pick(metric: str) -> Tuple[Optional[float], Optional[str]]:
            items = m_map.get(metric)
            if not items:
                return None, None
            best_rank = min(x[0] for x in items)
            best_items = [x for x in items if x[0] == best_rank]
            val = float(np.median([x[2] for x in best_items]))
            return val, best_items[0][1]

        w, w_src = pick("BodyMass")
        if w is None:
            continue
        bf, bf_src = pick("BodyFatPercentage")
        lbm, _ = pick("LeanBodyMass")
        bmi, _ = pick("BodyMassIndex")

        if bf is not None and lbm is None:
            fat_mass = w * (bf / 100.0)
            lbm = w - fat_mass
        elif lbm is not None:
            fat_mass = max(w - lbm, 0.0)
            if bf is None and w > 0:
                bf = (fat_mass / w) * 100.0
        else:
            fat_mass = None

        if bmi is None:
            bmi = w / (height_m * height_m)
        ffmi = (lbm / (height_m * height_m)) if lbm is not None else None

        records.append({
            "day": day,
            "weight_kg": round(w, 2),
            "body_fat_pct": round(bf, 2) if bf is not None else None,
            "lean_mass_kg": round(lbm, 2) if lbm is not None else None,
            "fat_mass_kg": round(fat_mass, 2) if fat_mass is not None else None,
            "bmi": round(bmi, 2),
            "ffmi": round(ffmi, 2) if ffmi is not None else None,
            "source": w_src or bf_src or "未知",
        })

    # Time-aware irregular EMA
    ema7_w = None
    ema14_w = None
    ema7_bf = None
    prev_dt_w = None
    prev_dt_bf = None

    rows_out: List[Tuple[Any, ...]] = []
    for rec in records:
        dt = datetime.strptime(rec["day"], "%Y-%m-%d")
        w = rec["weight_kg"]
        if ema7_w is None:
            ema7_w = w
            ema14_w = w
        else:
            gap = max((dt - prev_dt_w).days, 1)
            a7 = 1.0 - math.exp(-gap / 7.0)
            a14 = 1.0 - math.exp(-gap / 14.0)
            ema7_w = a7 * w + (1.0 - a7) * ema7_w
            ema14_w = a14 * w + (1.0 - a14) * ema14_w
        prev_dt_w = dt

        bf = rec["body_fat_pct"]
        if bf is not None:
            if ema7_bf is None:
                ema7_bf = bf
            else:
                gap_bf = max((dt - prev_dt_bf).days, 1) if prev_dt_bf else 1
                a7_bf = 1.0 - math.exp(-gap_bf / 7.0)
                ema7_bf = a7_bf * bf + (1.0 - a7_bf) * ema7_bf
            prev_dt_bf = dt

        rows_out.append((
            rec["day"],
            rec["weight_kg"],
            round(ema7_w, 2),
            round(ema14_w, 2),
            rec["body_fat_pct"],
            round(ema7_bf, 2) if ema7_bf is not None else None,
            rec["lean_mass_kg"],
            rec["fat_mass_kg"],
            rec["bmi"],
            rec["ffmi"],
            rec["source"],
            0,
        ))

    conn.execute("DELETE FROM body_daily")
    conn.executemany(
        """
        INSERT INTO body_daily(
            day, weight_kg, weight_ema7, weight_ema14, body_fat_pct, body_fat_ema7,
            lean_mass_kg, fat_mass_kg, bmi, ffmi, source, is_interpolated
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        rows_out,
    )
    conn.commit()
    return len(rows_out)


def _sweep_sleep_intervals(segments: List[Tuple[int, int, str]]) -> Tuple[Dict[str, float], int, int, int]:
    """
    Resolve overlapping sleep intervals using stage rank precedence.
    Returns (stage_minutes_dict, awakenings_count, sleep_start_ts, sleep_end_ts).
    """
    if not segments:
        return {}, 0, 0, 0

    pts = sorted({s for s, _, _ in segments} | {e for _, e, _ in segments})
    stage_sec: Dict[str, int] = defaultdict(int)
    timeline: List[Tuple[int, int, str]] = []

    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        if b <= a:
            continue
        best_stage = None
        best_rank = -1
        for s, e, st in segments:
            if s <= a and e >= b:
                r = STAGE_RANK.get(st, -1)
                if r > best_rank:
                    best_rank = r
                    best_stage = st
        if best_stage is not None:
            stage_sec[best_stage] += (b - a)
            if timeline and timeline[-1][2] == best_stage and timeline[-1][1] == a:
                timeline[-1] = (timeline[-1][0], b, best_stage)
            else:
                timeline.append((a, b, best_stage))

    asleep_stages = {"Deep", "REM", "Core", "Unspecified"}
    asleep_blocks = [(s, e) for s, e, st in timeline if st in asleep_stages]
    if asleep_blocks:
        bed_ts = asleep_blocks[0][0]
        wake_ts = asleep_blocks[-1][1]
    else:
        bed_ts = timeline[0][0]
        wake_ts = timeline[-1][1]

    # Count distinct Awake interruptions occurring between first asleep and last asleep
    awakenings = 0
    for s, e, st in timeline:
        if st == "Awake" and bed_ts < s < wake_ts and (e - s) >= 60:
            awakenings += 1

    stage_min = {k: v / 60.0 for k, v in stage_sec.items()}
    return stage_min, awakenings, bed_ts, wake_ts


def build_sleep_analytics(conn: sqlite3.Connection) -> int:
    """Group sleep_segments into overnight sleep_nights + daytime naps + nocturnal vitals + sleep_score."""
    segs = conn.execute(
        "SELECT start_ts, end_ts, stage, source, priority FROM sleep_segments ORDER BY start_ts ASC"
    ).fetchall()
    if not segs:
        conn.execute("DELETE FROM sleep_nights")
        conn.commit()
        return 0

    # Preload HR, RespRate, SpO2, HRV into sorted timestamp arrays for O(log N) nocturnal range lookup
    hr_rows = conn.execute("SELECT ts, bpm FROM heart_rate_samples ORDER BY ts ASC").fetchall()
    hr_ts = [int(r[0]) for r in hr_rows]
    hr_vals = [float(r[1]) for r in hr_rows]

    def load_vital(metric: str) -> Tuple[List[int], List[float]]:
        rows = conn.execute(
            "SELECT ts, value FROM vitals_raw WHERE metric=? ORDER BY ts ASC", (metric,)
        ).fetchall()
        return [int(r[0]) for r in rows], [float(r[1]) for r in rows]

    resp_ts, resp_vals = load_vital("RespiratoryRate")
    spo2_ts, spo2_vals = load_vital("OxygenSaturation")
    hrv_ts, hrv_vals = load_vital("HeartRateVariabilitySDNN")

    def slice_range(ts_arr: List[int], val_arr: List[float], lo: int, hi: int) -> List[float]:
        if not ts_arr or hi <= lo:
            return []
        i0 = bisect_left(ts_arr, lo)
        i1 = bisect_right(ts_arr, hi)
        return val_arr[i0:i1]

    # Classify into overnight nights (cutoff 15:00 local time -> shift +9h) vs daytime naps
    nights_raw: Dict[str, List[Tuple[int, int, str, str, int]]] = defaultdict(list)
    nap_raw: Dict[str, List[Tuple[int, int, str]]] = defaultdict(list)

    for r in segs:
        s_ts, e_ts, stage, src, prio = int(r[0]), int(r[1]), r[2], r[3], int(r[4])
        dur_hr = (e_ts - s_ts) / 3600.0
        dt_start = _ts_to_local_dt(s_ts)
        dt_end = _ts_to_local_dt(e_ts)
        start_hm = dt_start.hour + dt_start.minute / 60.0
        end_hm = dt_end.hour + dt_end.minute / 60.0

        # Daytime nap heuristic: starts 11:30..17:30, ends <= 18:30, duration < 3.5h
        if 11.5 <= start_hm <= 17.5 and end_hm <= 18.5 and dur_hr < 3.5:
            if stage in ("Core", "Deep", "REM", "Unspecified"):
                nap_raw[dt_start.strftime("%Y-%m-%d")].append((s_ts, e_ts, stage))
            continue

        # Assign to wake-up morning date via +9h shift (15:00 local cutoff)
        wake_day = _ts_to_local_dt(e_ts + 9 * 3600).strftime("%Y-%m-%d")
        nights_raw[wake_day].append((s_ts, e_ts, stage, src, prio))

    prelim_nights: List[Dict[str, Any]] = []
    for day in sorted(nights_raw.keys()):
        items = nights_raw[day]
        # Source priority selection: prefer priority 1 with actual Asleep stages
        p1_asleep = [x for x in items if x[4] == 1 and x[2] in ("Core", "Deep", "REM", "Unspecified")]
        if p1_asleep:
            chosen = [x for x in items if x[4] == 1]
            primary_src = chosen[0][3]
        else:
            p2_asleep = [x for x in items if x[4] == 2 and x[2] in ("Core", "Deep", "REM", "Unspecified")]
            if p2_asleep:
                chosen = [x for x in items if x[4] == 2]
                primary_src = chosen[0][3]
            else:
                best_p = min(x[4] for x in items)
                chosen = [x for x in items if x[4] == best_p]
                primary_src = f"{chosen[0][3]}(估算)"

        stage_min, awakenings, bed_ts, wake_ts = _sweep_sleep_intervals(
            [(x[0], x[1], x[2]) for x in chosen]
        )
        deep_m = stage_min.get("Deep", 0.0)
        core_m = stage_min.get("Core", 0.0)
        rem_m = stage_min.get("REM", 0.0)
        unspec_m = stage_min.get("Unspecified", 0.0)
        awake_m = stage_min.get("Awake", 0.0)
        in_bed_only_m = stage_min.get("InBed", 0.0)

        total_sleep = deep_m + core_m + rem_m + unspec_m
        # If only InBed exists (e.g. old iPhone Bedtime), skip polluting sleep stage stats or record as unspecified estimate?
        # Keep only nights with >= 60 min actual sleep OR >= 120 min InBed
        if total_sleep < 45.0 and in_bed_only_m < 120.0:
            continue

        if total_sleep == 0 and in_bed_only_m >= 120.0:
            # Pure InBed legacy estimate
            total_sleep = in_bed_only_m * 0.90
            unspec_m = total_sleep
            in_bed_total = in_bed_only_m
        else:
            in_bed_total = max((wake_ts - bed_ts) / 60.0, total_sleep + awake_m)

        eff = min(100.0, (total_sleep / max(in_bed_total, 1.0)) * 100.0)
        midnight_ts = _day_to_midnight_ts(day)
        bed_off = (bed_ts - midnight_ts) / 3600.0
        wake_off = (wake_ts - midnight_ts) / 3600.0

        # Nocturnal vitals overlay
        nhr = slice_range(hr_ts, hr_vals, bed_ts, wake_ts)
        nresp = slice_range(resp_ts, resp_vals, bed_ts, wake_ts)
        nspo2 = slice_range(spo2_ts, spo2_vals, bed_ts, wake_ts)
        nhrv = slice_range(hrv_ts, hrv_vals, bed_ts, wake_ts)

        nap_m = 0.0
        if day in nap_raw:
            nap_stages, _, _, _ = _sweep_sleep_intervals(nap_raw[day])
            nap_m = sum(nap_stages.values())

        prelim_nights.append({
            "day": day,
            "bedtime_ts": bed_ts,
            "wake_ts": wake_ts,
            "bedtime_offset_hr": round(bed_off, 2),
            "wake_offset_hr": round(wake_off, 2),
            "in_bed_min": round(in_bed_total, 1),
            "total_sleep_min": round(total_sleep, 1),
            "deep_min": round(deep_m, 1),
            "core_min": round(core_m, 1),
            "rem_min": round(rem_m, 1),
            "unspecified_min": round(unspec_m, 1),
            "awake_min": round(awake_m, 1),
            "awakenings": awakenings,
            "efficiency_pct": round(eff, 1),
            "sleeping_hr_min": round(float(np.percentile(nhr, 5)), 1) if nhr else None,
            "sleeping_hr_avg": round(float(np.mean(nhr)), 1) if nhr else None,
            "resp_rate_avg": round(float(np.median(nresp)), 2) if nresp else None,
            "spo2_avg": round(float(np.mean(nspo2)), 2) if nspo2 else None,
            "spo2_min": round(float(np.min(nspo2)), 1) if nspo2 else None,
            "nocturnal_hrv": round(float(np.median(nhrv)), 2) if nhrv else None,
            "nap_min": round(nap_m, 1),
            "primary_source": primary_src,
        })

    # Compute Sleep Score with rolling 14-day circadian regularity
    rows_out: List[Tuple[Any, ...]] = []
    bed_history: List[float] = []
    for n in prelim_nights:
        hrs = n["total_sleep_min"] / 60.0
        # 1. Duration (0..35)
        if hrs >= 7.5:
            dur_pts = max(27.0, 35.0 - max(0.0, hrs - 8.8) * 3.5)
        elif hrs >= 6.0:
            dur_pts = 22.0 + ((hrs - 6.0) / 1.5) * 13.0
        elif hrs >= 4.5:
            dur_pts = 10.0 + ((hrs - 4.5) / 1.5) * 12.0
        else:
            dur_pts = max(3.0, (hrs / 4.5) * 10.0)

        # 2. Restorative stages (0..25)
        if (n["deep_min"] + n["rem_min"]) > 0 and n["total_sleep_min"] > 0:
            deep_pct = (n["deep_min"] / n["total_sleep_min"]) * 100.0
            rem_pct = (n["rem_min"] / n["total_sleep_min"]) * 100.0
            stage_pts = min(13.0, (deep_pct / 16.0) * 12.5) + min(12.5, (rem_pct / 22.0) * 12.5)
            stage_pts = min(25.0, stage_pts)
        else:
            stage_pts = 17.5 * (n["efficiency_pct"] / 90.0)
            stage_pts = min(22.0, max(10.0, stage_pts))

        # 3. Efficiency & continuity (0..20)
        eff = n["efficiency_pct"]
        eff_pts = max(4.0, min(20.0, ((eff - 70.0) / 23.0) * 16.0 + 4.0))
        eff_pts = max(2.0, eff_pts - max(0, n["awakenings"] - 4) * 1.0)

        # 4. Circadian regularity (0..20)
        if len(bed_history) >= 3:
            med_bed = float(np.median(bed_history[-14:]))
            dev = abs(n["bedtime_offset_hr"] - med_bed)
            if dev <= 0.4:
                reg_pts = 20.0
            elif dev >= 2.5:
                reg_pts = 4.0
            else:
                reg_pts = 20.0 - ((dev - 0.4) / 2.1) * 16.0
        else:
            reg_pts = 15.0
        bed_history.append(n["bedtime_offset_hr"])

        score = round(min(100.0, max(10.0, dur_pts + stage_pts + eff_pts + reg_pts)), 1)

        rows_out.append((
            n["day"], n["bedtime_ts"], n["wake_ts"], n["bedtime_offset_hr"], n["wake_offset_hr"],
            n["in_bed_min"], n["total_sleep_min"], n["deep_min"], n["core_min"], n["rem_min"],
            n["unspecified_min"], n["awake_min"], n["awakenings"], n["efficiency_pct"], score,
            n["sleeping_hr_min"], n["sleeping_hr_avg"], n["resp_rate_avg"],
            n["spo2_avg"], n["spo2_min"], n["nocturnal_hrv"], n["nap_min"], n["primary_source"],
        ))

    conn.execute("DELETE FROM sleep_nights")
    conn.executemany(
        """
        INSERT INTO sleep_nights(
            day, bedtime_ts, wake_ts, bedtime_offset_hr, wake_offset_hr,
            in_bed_min, total_sleep_min, deep_min, core_min, rem_min,
            unspecified_min, awake_min, awakenings, efficiency_pct, sleep_score,
            sleeping_hr_min, sleeping_hr_avg, resp_rate_avg,
            spo2_avg, spo2_min, nocturnal_hrv, nap_min, primary_source
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        rows_out,
    )
    conn.commit()
    return len(rows_out)


def build_stress_analytics(conn: sqlite3.Connection) -> int:
    """
    Personal Physiological Stress & Autonomic Recovery Engine:
    Uses causal 60-day rolling individual baselines on ln(HRV), RHR, Sleep Debt/Shift,
    Respiratory Rate, ACWR training load, and Daytime Non-Workout HR Arousal.
    """
    dm_rows = conn.execute(
        "SELECT day, rhr, hrv_sdnn, hrv_ln, resp_rate, active_kcal FROM daily_metrics ORDER BY day ASC"
    ).fetchall()
    sleep_map = {
        r["day"]: r
        for r in conn.execute(
            "SELECT day, total_sleep_min, bedtime_offset_hr, resp_rate_avg, nocturnal_hrv FROM sleep_nights"
        ).fetchall()
    }

    # Preload workouts & active walking slots per day to isolate daytime non-workout HR
    workouts_by_day: Dict[str, List[Tuple[int, int]]] = defaultdict(list)
    for r in conn.execute("SELECT day, start_ts, end_ts FROM workouts"):
        workouts_by_day[r["day"]].append((int(r["start_ts"]) - 300, int(r["end_ts"]) + 1200))

    active_walk_slots: Dict[str, List[Tuple[int, int]]] = defaultdict(list)
    for r in conn.execute(
        "SELECT day, slot_ts FROM slots_15m WHERE metric='StepCount' AND value > 380"
    ):
        st = int(r["slot_ts"])
        active_walk_slots[r["day"]].append((st, st + 900))

    # Load all HR samples grouped by day in one sequential scan (much faster than 1100 SQL queries)
    hr_by_day: Dict[str, List[Tuple[int, float]]] = defaultdict(list)
    for r in conn.execute("SELECT day, ts, bpm FROM heart_rate_samples ORDER BY ts ASC"):
        hr_by_day[r["day"]].append((int(r["ts"]), float(r["bpm"])))

    hrv_hist: List[float] = []
    rhr_hist: List[float] = []
    resp_hist: List[float] = []
    bed_hist: List[float] = []
    kcal_hist: List[float] = []

    rows_out: List[Tuple[Any, ...]] = []
    for row in dm_rows:
        day = row["day"]
        sl = sleep_map.get(day)

        hrv_val = float(sl["nocturnal_hrv"]) if (sl and sl["nocturnal_hrv"]) else (
            float(row["hrv_sdnn"]) if row["hrv_sdnn"] else None
        )
        hrv_ln = math.log(max(hrv_val, 1.0)) if hrv_val and hrv_val > 0 else None
        rhr = float(row["rhr"]) if row["rhr"] is not None else None
        resp = float(sl["resp_rate_avg"]) if (sl and sl["resp_rate_avg"]) else (
            float(row["resp_rate"]) if row["resp_rate"] is not None else None
        )
        kcal = float(row["active_kcal"]) if row["active_kcal"] is not None else 0.0

        kcal_hist.append(kcal)

        if hrv_ln is None and rhr is None:
            continue

        # Causal trailing 60-sample baselines (prior days before today if >= 10, else fallback including today)
        def baseline(hist: List[float], min_sd: float, cur: Optional[float]) -> Tuple[Optional[float], float]:
            win = hist[-60:]
            if len(win) >= 10:
                return float(np.mean(win)), max(float(np.std(win)), min_sd)
            if len(win) >= 3:
                return float(np.mean(win)), max(float(np.std(win)), min_sd)
            return cur, min_sd

        hrv_mean, hrv_sd = baseline(hrv_hist, 0.10, hrv_ln)
        rhr_mean, rhr_sd = baseline(rhr_hist, 2.0, rhr)
        resp_mean, resp_sd = baseline(resp_hist, 0.55, resp)

        factors: List[Dict[str, Any]] = []
        z_parts: List[Tuple[float, float]] = []

        hrv_z = None
        if hrv_ln is not None and hrv_mean is not None:
            hrv_z = float(np.clip((hrv_mean - hrv_ln) / hrv_sd, -2.5, 3.0))
            z_parts.append((0.40, hrv_z))
            base_ms = math.exp(hrv_mean)
            diff_ms = hrv_val - base_ms
            impact = round(hrv_z * 0.40 * 17.5, 1)
            factors.append({
                "key": "hrv",
                "label": "HRV 自主神经压力" if hrv_z > 0.15 else "HRV 恢复良好",
                "detail": f"{hrv_val:.1f} ms（个人基线 {base_ms:.1f} ms，{diff_ms:+.1f}）",
                "impact": impact,
            })

        rhr_z = None
        if rhr is not None and rhr_mean is not None:
            rhr_z = float(np.clip((rhr - rhr_mean) / rhr_sd, -2.5, 3.0))
            z_parts.append((0.30, rhr_z))
            impact = round(rhr_z * 0.30 * 17.5, 1)
            factors.append({
                "key": "rhr",
                "label": "静息心率抬升" if rhr_z > 0.2 else "静息心率平稳",
                "detail": f"{rhr:.0f} bpm（个人基线 {rhr_mean:.1f} bpm，{rhr - rhr_mean:+.1f}）",
                "impact": impact,
            })

        sleep_z = None
        if sl and sl["total_sleep_min"]:
            shrs = float(sl["total_sleep_min"]) / 60.0
            deficit_z = float(np.clip((7.3 - shrs) / 1.2, -1.0, 2.5))
            shift_z = 0.0
            if len(bed_hist) >= 5 and sl["bedtime_offset_hr"] is not None:
                med_bed = float(np.median(bed_hist[-14:]))
                shift_z = float(np.clip((float(sl["bedtime_offset_hr"]) - med_bed) / 1.5, 0.0, 2.0))
            sleep_z = 0.72 * deficit_z + 0.28 * shift_z
            z_parts.append((0.18, sleep_z))
            impact = round(sleep_z * 0.18 * 17.5, 1)
            factors.append({
                "key": "sleep",
                "label": "睡眠不足/晚睡负荷" if sleep_z > 0.2 else "睡眠恢复充足",
                "detail": f"睡 {shrs:.1f}h · 入睡 {_fmt_offset_clock(sl['bedtime_offset_hr'])}",
                "impact": impact,
            })

        resp_acwr_z = None
        resp_z_val = 0.0
        acwr_z_val = 0.0
        has_ra = False
        if resp is not None and resp_mean is not None:
            resp_z_val = float(np.clip((resp - resp_mean) / resp_sd, -1.5, 2.5))
            has_ra = True
        if len(kcal_hist) >= 14:
            acute = float(np.mean(kcal_hist[-7:]))
            chronic = max(float(np.mean(kcal_hist[-28:])), 150.0)
            acwr = acute / chronic
            acwr_z_val = float(np.clip((acwr - 1.25) / 0.45, -0.5, 2.0))
            has_ra = True
        if has_ra:
            resp_acwr_z = 0.65 * resp_z_val + 0.35 * acwr_z_val
            z_parts.append((0.12, resp_acwr_z))
            if abs(resp_acwr_z) > 0.25:
                impact = round(resp_acwr_z * 0.12 * 17.5, 1)
                factors.append({
                    "key": "resp_load",
                    "label": "呼吸/训练负荷偏高" if resp_acwr_z > 0 else "呼吸与负荷平稳",
                    "detail": f"呼吸 {resp:.1f} 次/分" if resp else "近期运动负荷变化",
                    "impact": impact,
                })

        total_w = sum(w for w, _ in z_parts)
        comp_z = sum(w * z for w, z in z_parts) / total_w if total_w > 0 else 0.0
        stress_score = round(float(np.clip(44.0 + 17.5 * comp_z, 5.0, 98.0)), 1)
        recovery_score = round(100.0 - stress_score, 1)

        if stress_score < 30.0:
            level = "放松恢复"
        elif stress_score < 55.0:
            level = "平稳均衡"
        elif stress_score < 75.0:
            level = "压力偏高"
        else:
            level = "高压透支"

        # Daytime non-workout HR arousal (08:30 ~ 23:30)
        midnight_ts = _day_to_midnight_ts(day)
        day_lo = midnight_ts + int(8.5 * 3600)
        day_hi = midnight_ts + int(23.5 * 3600)
        excl = workouts_by_day.get(day, []) + active_walk_slots.get(day, [])
        nonwork_hrs: List[float] = []
        arousal_hits = 0
        thr_bpm = (rhr_mean if rhr_mean else 62.0) + 22.0

        for ts_h, bpm in hr_by_day.get(day, []):
            if ts_h < day_lo or ts_h > day_hi:
                continue
            in_excl = False
            for a, b in excl:
                if a <= ts_h <= b:
                    in_excl = True
                    break
            if not in_excl:
                nonwork_hrs.append(bpm)
                if bpm > thr_bpm:
                    arousal_hits += 1

        daytime_avg = round(float(np.mean(nonwork_hrs)), 1) if nonwork_hrs else None
        # Each Watch background HR sample roughly reflects a ~5-10 min window
        arousal_min = round(arousal_hits * 5.0, 0) if nonwork_hrs else None

        if daytime_avg is not None and rhr_mean is not None and (daytime_avg - rhr_mean) > 25:
            factors.append({
                "key": "daytime_hr",
                "label": "日间非运动心率唤醒高",
                "detail": f"日间静坐均值 {daytime_avg:.0f} bpm（高出基线 {daytime_avg - rhr_mean:.0f} bpm）",
                "impact": round(min(8.0, (daytime_avg - rhr_mean - 20) * 0.4), 1),
            })

        factors.sort(key=lambda f: abs(f["impact"]), reverse=True)

        rows_out.append((
            day, stress_score, recovery_score, level,
            round(hrv_z, 3) if hrv_z is not None else None,
            round(rhr_z, 3) if rhr_z is not None else None,
            round(sleep_z, 3) if sleep_z is not None else None,
            round(resp_acwr_z, 3) if resp_acwr_z is not None else None,
            round(math.exp(hrv_mean), 2) if hrv_mean is not None else None,
            round(hrv_sd, 3) if hrv_sd is not None else None,
            round(rhr_mean, 2) if rhr_mean is not None else None,
            round(rhr_sd, 2) if rhr_sd is not None else None,
            daytime_avg, arousal_min,
            json.dumps(factors[:4], ensure_ascii=False, separators=(",", ":")),
        ))

        # Update causal baselines AFTER evaluating today
        if hrv_ln is not None:
            hrv_hist.append(hrv_ln)
        if rhr is not None:
            rhr_hist.append(rhr)
        if resp is not None:
            resp_hist.append(resp)
        if sl and sl["bedtime_offset_hr"] is not None:
            bed_hist.append(float(sl["bedtime_offset_hr"]))

    conn.execute("DELETE FROM stress_daily")
    conn.executemany(
        """
        INSERT INTO stress_daily(
            day, stress_score, recovery_score, stress_level,
            hrv_z, rhr_z, sleep_strain_z, resp_acwr_z,
            hrv_baseline_mean, hrv_baseline_sd, rhr_baseline_mean, rhr_baseline_sd,
            daytime_nonworkout_hr_avg, daytime_arousal_min, factors_json
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        rows_out,
    )
    conn.commit()
    return len(rows_out)


def rebuild_materialized_analytics(conn: sqlite3.Connection) -> Dict[str, Any]:
    t0 = time.time()
    n_daily = build_daily_metrics(conn)
    n_body = build_body_analytics(conn)
    n_sleep = build_sleep_analytics(conn)
    n_stress = build_stress_analytics(conn)
    return {
        "daily_metrics_days": n_daily,
        "body_daily_days": n_body,
        "sleep_nights": n_sleep,
        "stress_days": n_stress,
        "analytics_sec": round(time.time() - t0, 2),
    }
