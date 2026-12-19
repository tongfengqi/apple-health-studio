"""FastAPI local analytics & data server for Vitalis."""

from __future__ import annotations

import csv
import io
import json
import os
import shutil
import sqlite3
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .analytics import (
    build_body_analytics,
    rebuild_materialized_analytics,
)
from .db import get_connection, get_db_path, init_db
from .importer import PROGRESS, run_import

TZ_SHANGHAI = timezone(timedelta(hours=8))
FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"

WORKOUT_CN_NAMES = {
    "Walking": "户外健走",
    "Cycling": "骑行",
    "TraditionalStrengthTraining": "传统力量训练",
    "StairClimbing": "爬楼梯",
    "Stairs": "楼梯机",
    "Running": "跑步",
    "HighIntensityIntervalTraining": "HIIT 高强度间歇",
    "FunctionalStrengthTraining": "功能性力量训练",
    "MixedCardio": "混合有氧",
    "TableTennis": "乒乓球",
    "Basketball": "篮球",
    "JumpRope": "跳绳",
    "Hiking": "徒步登山",
    "Cooldown": "训练后放松",
}

app = FastAPI(title="脉迹 Vitalis API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


_DB_INITIALIZED = False


def _db() -> sqlite3.Connection:
    global _DB_INITIALIZED
    conn = get_connection(readonly=False)
    if not _DB_INITIALIZED:
        init_db(conn)
        _DB_INITIALIZED = True
    return conn


def _latest_anchor_day(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        """
        SELECT MAX(d) AS m FROM (
            SELECT MAX(day) AS d FROM daily_metrics
            UNION ALL SELECT MAX(day) FROM body_daily
            UNION ALL SELECT MAX(day) FROM sleep_nights
            UNION ALL SELECT MAX(day) FROM stress_daily
        )
        """
    ).fetchone()
    if row and row["m"]:
        return row["m"]
    return datetime.now(TZ_SHANGHAI).strftime("%Y-%m-%d")


def _earliest_day(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        """
        SELECT MIN(d) AS m FROM (
            SELECT MIN(day) AS d FROM daily_metrics
            UNION ALL SELECT MIN(day) AS d FROM body_daily
            UNION ALL SELECT MIN(day) FROM sleep_nights
            UNION ALL SELECT MIN(day) AS d FROM stress_daily
        ) WHERE d IS NOT NULL
        """
    ).fetchone()
    return row["m"] if (row and row["m"]) else "2018-01-01"


def _resolve_range(
    conn: sqlite3.Connection,
    range_key: str = "1y",
    start: Optional[str] = None,
    end: Optional[str] = None,
) -> Tuple[str, str]:
    anchor = _latest_anchor_day(conn)
    end_d = end or anchor
    if start:
        return start, end_d
    rk = (range_key or "1y").lower()
    anchor_dt = datetime.strptime(end_d, "%Y-%m-%d")
    if rk == "30d":
        start_d = (anchor_dt - timedelta(days=29)).strftime("%Y-%m-%d")
    elif rk == "90d":
        start_d = (anchor_dt - timedelta(days=89)).strftime("%Y-%m-%d")
    elif rk == "1y":
        start_d = (anchor_dt - timedelta(days=364)).strftime("%Y-%m-%d")
    else:
        start_d = _earliest_day(conn)
    return start_d, end_d


def _rows_to_dicts(rows: List[sqlite3.Row]) -> List[Dict[str, Any]]:
    return [dict(r) for r in rows]


class ManualBodyPayload(BaseModel):
    day: str
    weight_kg: float
    body_fat_pct: Optional[float] = None


class NotePayload(BaseModel):
    subjective_stress: Optional[int] = None
    mood: Optional[str] = None
    tags: List[str] = []
    note: Optional[str] = ""


class LocalPathPayload(BaseModel):
    path: str


@app.get("/api/bootstrap")
def api_bootstrap() -> Dict[str, Any]:
    conn = _db()
    try:
        profile = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM user_profile")}
        anchor = _latest_anchor_day(conn)
        earliest = _earliest_day(conn)

        counts = {
            "body_days": conn.execute("SELECT COUNT(*) FROM body_daily").fetchone()[0],
            "sleep_nights": conn.execute("SELECT COUNT(*) FROM sleep_nights").fetchone()[0],
            "stress_days": conn.execute("SELECT COUNT(*) FROM stress_daily").fetchone()[0],
            "daily_days": conn.execute("SELECT COUNT(*) FROM daily_metrics").fetchone()[0],
            "workouts": conn.execute("SELECT COUNT(*) FROM workouts").fetchone()[0],
            "gpx_routes": conn.execute("SELECT COUNT(*) FROM gpx_routes").fetchone()[0],
            "ecg_records": conn.execute("SELECT COUNT(*) FROM ecg_records").fetchone()[0],
            "hr_samples": conn.execute("SELECT COUNT(*) FROM heart_rate_samples").fetchone()[0],
        }
        latest_batch = conn.execute(
            "SELECT * FROM import_batches ORDER BY id DESC LIMIT 1"
        ).fetchone()
        latest_body = conn.execute("SELECT * FROM body_daily ORDER BY day DESC LIMIT 1").fetchone()
        latest_sleep = conn.execute("SELECT * FROM sleep_nights ORDER BY day DESC LIMIT 1").fetchone()
        latest_stress = conn.execute("SELECT * FROM stress_daily ORDER BY day DESC LIMIT 1").fetchone()

        return {
            "app_name": "脉迹 Vitalis",
            "profile": profile,
            "date_bounds": {"min_day": earliest, "max_day": anchor},
            "counts": counts,
            "latest_import": dict(latest_batch) if latest_batch else None,
            "latest_pillars": {
                "body": dict(latest_body) if latest_body else None,
                "sleep": dict(latest_sleep) if latest_sleep else None,
                "stress": dict(latest_stress) if latest_stress else None,
            },
        }
    finally:
        conn.close()


@app.get("/api/overview")
def api_overview(
    range: str = Query("1y"),
    start: Optional[str] = Query(None),
    end: Optional[str] = Query(None),
) -> Dict[str, Any]:
    conn = _db()
    try:
        s_day, e_day = _resolve_range(conn, range, start, end)

        # Body summary in range
        body_rows = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM body_daily WHERE day BETWEEN ? AND ? ORDER BY day ASC", (s_day, e_day)
            ).fetchall()
        )
        body_latest = body_rows[-1] if body_rows else (
            dict(r) if (r := conn.execute("SELECT * FROM body_daily ORDER BY day DESC LIMIT 1").fetchone()) else None
        )
        body_first = body_rows[0] if body_rows else None

        # Sleep summary in range
        sleep_rows = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM sleep_nights WHERE day BETWEEN ? AND ? ORDER BY day ASC", (s_day, e_day)
            ).fetchall()
        )
        sleep_avg_min = float(np.mean([r["total_sleep_min"] for r in sleep_rows])) if sleep_rows else 0.0
        sleep_avg_score = float(np.mean([r["sleep_score"] for r in sleep_rows])) if sleep_rows else 0.0
        sleep_avg_eff = float(np.mean([r["efficiency_pct"] for r in sleep_rows])) if sleep_rows else 0.0
        sleep_latest = sleep_rows[-1] if sleep_rows else None

        # Stress summary in range
        stress_rows = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM stress_daily WHERE day BETWEEN ? AND ? ORDER BY day ASC", (s_day, e_day)
            ).fetchall()
        )
        stress_avg = float(np.mean([r["stress_score"] for r in stress_rows])) if stress_rows else 0.0
        stress_latest = stress_rows[-1] if stress_rows else None

        # Daily metrics in range
        dm_rows = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM daily_metrics WHERE day BETWEEN ? AND ? ORDER BY day ASC", (s_day, e_day)
            ).fetchall()
        )

        # Synchronized timeline merged by day
        body_map = {r["day"]: r for r in body_rows}
        sleep_map = {r["day"]: r for r in sleep_rows}
        stress_map = {r["day"]: r for r in stress_rows}
        dm_map = {r["day"]: r for r in dm_rows}
        all_days = sorted(set(body_map) | set(sleep_map) | set(stress_map) | set(dm_map))

        timeline = []
        for d in all_days:
            b = body_map.get(d)
            sl = sleep_map.get(d)
            st = stress_map.get(d)
            dm = dm_map.get(d)
            timeline.append({
                "day": d,
                "weight_kg": b["weight_kg"] if b else None,
                "weight_ema7": b["weight_ema7"] if b else None,
                "body_fat_pct": b["body_fat_pct"] if b else None,
                "sleep_hours": round(sl["total_sleep_min"] / 60.0, 2) if sl else None,
                "sleep_score": sl["sleep_score"] if sl else None,
                "stress_score": st["stress_score"] if st else None,
                "recovery_score": st["recovery_score"] if st else None,
                "hrv_sdnn": dm["hrv_sdnn"] if dm else None,
                "rhr": dm["rhr"] if dm else None,
                "active_kcal": dm["active_kcal"] if dm else None,
                "steps": dm["steps"] if dm else None,
            })

        # Health alerts
        events = _rows_to_dicts(
            conn.execute(
                """
                SELECT event_type, day, start_ts, end_ts, source, detail
                FROM health_events
                WHERE event_type IN ('HighHeartRateEvent', 'LowCardioFitnessEvent')
                ORDER BY start_ts DESC LIMIT 20
                """
            ).fetchall()
        )
        audio_events_cnt = conn.execute(
            "SELECT COUNT(*) FROM health_events WHERE event_type='AudioExposureEvent' AND day BETWEEN ? AND ?",
            (s_day, e_day),
        ).fetchone()[0]

        # Build concise executive insights
        insights: List[Dict[str, Any]] = []
        if body_first and body_latest and body_first["day"] != body_latest["day"]:
            dw = round((body_latest["weight_ema7"] or body_latest["weight_kg"]) - (body_first["weight_ema7"] or body_first["weight_kg"]), 2)
            df = (
                round(body_latest["fat_mass_kg"] - body_first["fat_mass_kg"], 2)
                if (body_latest["fat_mass_kg"] is not None and body_first["fat_mass_kg"] is not None)
                else None
            )
            dl = (
                round(body_latest["lean_mass_kg"] - body_first["lean_mass_kg"], 2)
                if (body_latest["lean_mass_kg"] is not None and body_first["lean_mass_kg"] is not None)
                else None
            )
            fat_ratio_txt = ""
            if df is not None and dw < -0.5:
                ratio = min(100.0, max(0.0, (df / dw) * 100.0))
                fat_ratio_txt = f"，其中纯脂肪变化 {df:+.2f} kg（减脂占比 {ratio:.0f}%），去脂体重 {dl:+.2f} kg" if dl is not None else ""
            insights.append({
                "category": "体成分走势",
                "tone": "positive" if dw < 0 else "neutral",
                "title": f"区间平滑体重 {dw:+.2f} kg（{body_first['day']} → {body_latest['day']}）",
                "detail": f"当前体重 {body_latest['weight_kg']:.2f} kg（体脂 {body_latest['body_fat_pct'] or '--'}%）{fat_ratio_txt}。",
            })

        if sleep_rows:
            late_cnt = sum(1 for r in sleep_rows if r["bedtime_offset_hr"] >= 1.0)
            short_cnt = sum(1 for r in sleep_rows if r["total_sleep_min"] < 360)
            insights.append({
                "category": "睡眠节律",
                "tone": "warning" if (late_cnt / len(sleep_rows)) > 0.35 else "positive",
                "title": f"区间平均每晚睡眠 {sleep_avg_min / 60.0:.2f} 小时 · 均分 {sleep_avg_score:.0f}",
                "detail": f"共统计 {len(sleep_rows)} 晚：凌晨 1 点后入睡占 {late_cnt / len(sleep_rows) * 100:.0f}%，不足 6 小时占 {short_cnt / len(sleep_rows) * 100:.0f}%，睡眠效率 {sleep_avg_eff:.1f}%。",
            })

        if stress_rows:
            high_days = [r for r in stress_rows if r["stress_score"] >= 65.0]
            insights.append({
                "category": "压力与自主神经",
                "tone": "warning" if stress_avg >= 55 else "positive",
                "title": f"近期生理压力指数均值 {stress_avg:.1f} / 100",
                "detail": f"基于个人 60 日 HRV 与静息心率动态基线，区间内共有 {len(high_days)} 天处于明显高压负荷（>=65 分），最新恢复度 {stress_latest['recovery_score']:.0f}%。" if stress_latest else "",
            })

        if events:
            hhr = [e for e in events if e["event_type"] == "HighHeartRateEvent"]
            if hhr:
                insights.append({
                    "category": "心率预警复盘",
                    "tone": "alert",
                    "title": f"历史记录到 {len(hhr)} 次静息高心率事件",
                    "detail": f"最近一次发生于 {hhr[0]['day']}，可前往「压力与恢复」页面查看当天 24 小时心率与自主神经波形复盘。",
                })

        # Latest 7-day trend KPIs & secondary vitals for Overview
        recent_hrvs = [r["hrv_sdnn"] for r in dm_rows[-7:] if r["hrv_sdnn"] is not None]
        recent_rhrs = [r["rhr"] for r in dm_rows[-7:] if r["rhr"] is not None]
        recent_kcal = [r["active_kcal"] for r in dm_rows[-7:] if r["active_kcal"] is not None]

        steps_valid = [r["steps"] for r in dm_rows if r["steps"] is not None]
        stand_valid = [r["stand_hours"] for r in dm_rows if r["stand_hours"] is not None]
        spo2_valid = [r["spo2_avg"] for r in dm_rows if r["spo2_avg"] is not None]
        whr_valid = [r["walking_hr"] for r in dm_rows if r["walking_hr"] is not None]
        spo2_u90 = conn.execute(
            "SELECT COUNT(*) FROM vitals_raw WHERE metric='OxygenSaturation' AND value < 90.0 AND day BETWEEN ? AND ?",
            (s_day, e_day),
        ).fetchone()[0]
        vo2_latest_row = conn.execute(
            "SELECT value, day FROM vitals_raw WHERE metric='VO2Max' ORDER BY ts DESC LIMIT 1"
        ).fetchone()
        late_pct = round(
            sum(1 for r in sleep_rows if r["bedtime_offset_hr"] >= 1.0) / max(len(sleep_rows), 1) * 100.0, 0
        ) if sleep_rows else None
        short_pct = round(
            sum(1 for r in sleep_rows if r["total_sleep_min"] < 360) / max(len(sleep_rows), 1) * 100.0, 0
        ) if sleep_rows else None
        df_kg = None
        fat_ratio_pct = None
        if body_first and body_latest and body_first["day"] != body_latest["day"]:
            dw_span = (body_latest["weight_ema7"] or body_latest["weight_kg"]) - (body_first["weight_ema7"] or body_first["weight_kg"])
            if body_latest["fat_mass_kg"] is not None and body_first["fat_mass_kg"] is not None:
                df_kg = round(body_latest["fat_mass_kg"] - body_first["fat_mass_kg"], 2)
                if dw_span < -0.5:
                    fat_ratio_pct = round(min(100.0, max(0.0, (df_kg / dw_span) * 100.0)), 0)

        vitals_strip = {
            "avg_steps": round(float(np.mean(steps_valid)), 0) if steps_valid else None,
            "pct_under_5k": round(sum(1 for x in steps_valid if x < 5000) / max(len(steps_valid), 1) * 100.0, 0) if steps_valid else None,
            "avg_stand_hours": round(float(np.mean(stand_valid)), 1) if stand_valid else None,
            "avg_spo2": round(float(np.mean(spo2_valid)), 2) if spo2_valid else None,
            "spo2_under_90": spo2_u90,
            "recent_walking_hr": round(float(np.mean(whr_valid[-30:])), 1) if whr_valid else None,
            "delta_walking_hr": round(float(np.mean(whr_valid[-30:])) - float(np.mean(whr_valid[:30])), 1) if len(whr_valid) >= 2 else None,
            "latest_vo2max": round(float(vo2_latest_row["value"]), 1) if vo2_latest_row else None,
            "late_sleep_pct": late_pct,
            "short_sleep_pct": short_pct,
            "delta_fat_kg": df_kg,
            "fat_ratio_pct": fat_ratio_pct,
        }

        return {
            "range": {"start": s_day, "end": e_day},
            "pillars": {
                "body": {
                    "latest": body_latest,
                    "first_in_range": body_first,
                    "weigh_ins_in_range": len(body_rows),
                },
                "sleep": {
                    "latest": sleep_latest,
                    "avg_hours": round(sleep_avg_min / 60.0, 2),
                    "avg_score": round(sleep_avg_score, 1),
                    "avg_efficiency": round(sleep_avg_eff, 1),
                    "nights_count": len(sleep_rows),
                },
                "stress": {
                    "latest": stress_latest,
                    "avg_score": round(stress_avg, 1),
                    "high_stress_days": sum(1 for r in stress_rows if r["stress_score"] >= 65),
                    "recent_7d_hrv": round(float(np.mean(recent_hrvs)), 1) if recent_hrvs else None,
                    "recent_7d_rhr": round(float(np.mean(recent_rhrs)), 1) if recent_rhrs else None,
                    "recent_7d_kcal": round(float(np.mean(recent_kcal)), 0) if recent_kcal else None,
                },
            },
            "vitals": vitals_strip,
            "timeline": timeline,
            "insights": insights,
            "events": events,
            "audio_events_count": audio_events_cnt,
        }
    finally:
        conn.close()


@app.get("/api/body")
def api_body(
    range: str = Query("1y"),
    start: Optional[str] = Query(None),
    end: Optional[str] = Query(None),
) -> Dict[str, Any]:
    conn = _db()
    try:
        s_day, e_day = _resolve_range(conn, range, start, end)
        series = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM body_daily WHERE day BETWEEN ? AND ? ORDER BY day ASC", (s_day, e_day)
            ).fetchall()
        )
        all_count = conn.execute("SELECT COUNT(*) FROM body_daily").fetchone()[0]
        latest = conn.execute("SELECT * FROM body_daily ORDER BY day DESC LIMIT 1").fetchone()
        h_row = conn.execute("SELECT value FROM user_profile WHERE key='height_cm'").fetchone()
        height_cm = float(h_row["value"]) if h_row else 183.0

        decomposition = None
        if len(series) >= 2:
            a, b = series[0], series[-1]
            days_span = max((datetime.strptime(b["day"], "%Y-%m-%d") - datetime.strptime(a["day"], "%Y-%m-%d")).days, 1)
            dw_raw = round(b["weight_kg"] - a["weight_kg"], 2)
            dw_ema = round((b["weight_ema7"] or b["weight_kg"]) - (a["weight_ema7"] or a["weight_kg"]), 2)
            weekly_rate = round(dw_ema / (days_span / 7.0), 2)

            # Find earliest & latest records with fat_mass_kg
            fat_pts = [r for r in series if r["fat_mass_kg"] is not None and r["lean_mass_kg"] is not None]
            df = round(fat_pts[-1]["fat_mass_kg"] - fat_pts[0]["fat_mass_kg"], 2) if len(fat_pts) >= 2 else None
            dl = round(fat_pts[-1]["lean_mass_kg"] - fat_pts[0]["lean_mass_kg"], 2) if len(fat_pts) >= 2 else None
            dbf = round(fat_pts[-1]["body_fat_pct"] - fat_pts[0]["body_fat_pct"], 2) if len(fat_pts) >= 2 else None
            dw_fat_span = round(fat_pts[-1]["weight_kg"] - fat_pts[0]["weight_kg"], 2) if len(fat_pts) >= 2 else None
            fat_loss_quality = None
            if df is not None and dw_fat_span is not None and dw_fat_span < -0.5:
                fat_loss_quality = round(min(110.0, max(0.0, (df / dw_fat_span) * 100.0)), 1)

            decomposition = {
                "start_day": a["day"],
                "end_day": b["day"],
                "days_span": days_span,
                "delta_weight_raw": dw_raw,
                "delta_weight_ema": dw_ema,
                "weekly_rate_kg": weekly_rate,
                "fat_span_start": fat_pts[0]["day"] if len(fat_pts) >= 2 else None,
                "fat_span_end": fat_pts[-1]["day"] if len(fat_pts) >= 2 else None,
                "delta_fat_kg": df,
                "delta_lean_kg": dl,
                "delta_body_fat_pct": dbf,
                "fat_loss_quality_pct": fat_loss_quality,
            }

        # Weekly activity vs weight change correlation
        dm_rows = _rows_to_dicts(
            conn.execute(
                "SELECT day, active_kcal, steps, workout_min FROM daily_metrics WHERE day BETWEEN ? AND ? ORDER BY day ASC",
                (s_day, e_day),
            ).fetchall()
        )
        weekly_map: Dict[str, Dict[str, Any]] = {}
        for r in dm_rows:
            dt = datetime.strptime(r["day"], "%Y-%m-%d")
            wk = f"{dt.isocalendar().year}-W{dt.isocalendar().week:02d}"
            entry = weekly_map.setdefault(wk, {"week": wk, "kcal": [], "steps": [], "wmin": 0.0, "weights": []})
            if r["active_kcal"] is not None:
                entry["kcal"].append(r["active_kcal"])
            if r["steps"] is not None:
                entry["steps"].append(r["steps"])
            entry["wmin"] += r["workout_min"] or 0.0
        for r in series:
            dt = datetime.strptime(r["day"], "%Y-%m-%d")
            wk = f"{dt.isocalendar().year}-W{dt.isocalendar().week:02d}"
            if wk in weekly_map:
                weekly_map[wk]["weights"].append(r["weight_ema7"] or r["weight_kg"])

        weekly_corr = []
        for wk in sorted(weekly_map.keys()):
            e = weekly_map[wk]
            weekly_corr.append({
                "week": wk,
                "avg_active_kcal": round(float(np.mean(e["kcal"])), 0) if e["kcal"] else None,
                "avg_steps": round(float(np.mean(e["steps"])), 0) if e["steps"] else None,
                "workout_min": round(e["wmin"], 0),
                "weight_ema7": round(float(np.mean(e["weights"])), 2) if e["weights"] else None,
            })

        return {
            "range": {"start": s_day, "end": e_day},
            "height_cm": height_cm,
            "total_weigh_ins": all_count,
            "latest": dict(latest) if latest else None,
            "decomposition": decomposition,
            "series": series,
            "weekly_activity": weekly_corr,
        }
    finally:
        conn.close()


@app.post("/api/body/manual")
def api_body_manual(payload: ManualBodyPayload) -> Dict[str, Any]:
    if payload.weight_kg < 30 or payload.weight_kg > 250:
        raise HTTPException(status_code=400, detail="体重数值超出合理范围 (30-250 kg)")
    if payload.body_fat_pct is not None and not (3.0 <= payload.body_fat_pct <= 60.0):
        raise HTTPException(status_code=400, detail="体脂率数值超出合理范围 (3-60%)")

    dt = datetime.strptime(payload.day, "%Y-%m-%d").replace(hour=8, minute=0, tzinfo=TZ_SHANGHAI)
    ts = int(dt.timestamp())
    conn = _db()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO body_measurements(ts, day, metric, value, source) VALUES (?,?,?,?,?)",
            (ts, payload.day, "BodyMass", round(payload.weight_kg, 2), "手动记录"),
        )
        if payload.body_fat_pct is not None:
            conn.execute(
                "INSERT OR REPLACE INTO body_measurements(ts, day, metric, value, source) VALUES (?,?,?,?,?)",
                (ts, payload.day, "BodyFatPercentage", round(payload.body_fat_pct, 2), "手动记录"),
            )
        conn.commit()
        n = build_body_analytics(conn)
        latest = conn.execute("SELECT * FROM body_daily WHERE day=?", (payload.day,)).fetchone()
        return {"ok": True, "body_daily_days": n, "record": dict(latest) if latest else None}
    finally:
        conn.close()


@app.get("/api/sleep")
def api_sleep(
    range: str = Query("1y"),
    start: Optional[str] = Query(None),
    end: Optional[str] = Query(None),
) -> Dict[str, Any]:
    conn = _db()
    try:
        s_day, e_day = _resolve_range(conn, range, start, end)
        nights = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM sleep_nights WHERE day BETWEEN ? AND ? ORDER BY day ASC", (s_day, e_day)
            ).fetchall()
        )

        # Rolling 7-day sleep debt relative to 7.5h (450m) target
        debt_win: List[float] = []
        weekday_beds, weekend_beds = [], []
        weekday_durs, weekend_durs = [], []
        staged_nights = []

        for n in nights:
            debt = max(0.0, (450.0 - n["total_sleep_min"]) / 60.0)
            debt_win.append(debt)
            n["sleep_debt_7d_hr"] = round(sum(debt_win[-7:]), 2)
            n["total_sleep_hr"] = round(n["total_sleep_min"] / 60.0, 2)

            dt = datetime.strptime(n["day"], "%Y-%m-%d")
            # Wake up on Sat/Sun (weekday 5,6) reflects Fri/Sat night sleep
            if dt.weekday() in (5, 6):
                weekend_beds.append(n["bedtime_offset_hr"])
                weekend_durs.append(n["total_sleep_min"] / 60.0)
            else:
                weekday_beds.append(n["bedtime_offset_hr"])
                weekday_durs.append(n["total_sleep_min"] / 60.0)

            if (n["deep_min"] + n["rem_min"] + n["core_min"]) > 0:
                staged_nights.append(n)

        summary = {
            "nights_count": len(nights),
            "avg_sleep_hr": round(float(np.mean([n["total_sleep_hr"] for n in nights])), 2) if nights else 0.0,
            "avg_score": round(float(np.mean([n["sleep_score"] for n in nights])), 1) if nights else 0.0,
            "avg_efficiency": round(float(np.mean([n["efficiency_pct"] for n in nights])), 1) if nights else 0.0,
            "avg_bedtime_offset": round(float(np.median([n["bedtime_offset_hr"] for n in nights])), 2) if nights else 0.0,
            "avg_wake_offset": round(float(np.median([n["wake_offset_hr"] for n in nights])), 2) if nights else 0.0,
            "bedtime_std_hr": round(float(np.std([n["bedtime_offset_hr"] for n in nights])), 2) if nights else 0.0,
            "avg_deep_min": round(float(np.mean([n["deep_min"] for n in staged_nights])), 1) if staged_nights else 0.0,
            "avg_rem_min": round(float(np.mean([n["rem_min"] for n in staged_nights])), 1) if staged_nights else 0.0,
            "avg_core_min": round(float(np.mean([n["core_min"] for n in staged_nights])), 1) if staged_nights else 0.0,
            "social_jetlag": {
                "weekday_bedtime_offset": round(float(np.median(weekday_beds)), 2) if weekday_beds else None,
                "weekend_bedtime_offset": round(float(np.median(weekend_beds)), 2) if weekend_beds else None,
                "weekday_sleep_hr": round(float(np.mean(weekday_durs)), 2) if weekday_durs else None,
                "weekend_sleep_hr": round(float(np.mean(weekend_durs)), 2) if weekend_durs else None,
                "jetlag_min": round(
                    abs(float(np.median(weekend_beds)) - float(np.median(weekday_beds))) * 60.0, 0
                ) if (weekday_beds and weekend_beds) else 0,
            },
        }
        return {"range": {"start": s_day, "end": e_day}, "summary": summary, "nights": nights}
    finally:
        conn.close()


@app.get("/api/sleep/night/{day}")
def api_sleep_night(day: str) -> Dict[str, Any]:
    conn = _db()
    try:
        night = conn.execute("SELECT * FROM sleep_nights WHERE day=?", (day,)).fetchone()
        if not night:
            raise HTTPException(status_code=404, detail=f"未找到 {day} 的睡眠记录")
        n_dict = dict(night)
        bed_ts = int(n_dict["bedtime_ts"])
        wake_ts = int(n_dict["wake_ts"])

        raw_segs = conn.execute(
            """
            SELECT start_ts, end_ts, stage, source, priority
            FROM sleep_segments
            WHERE end_ts >= ? AND start_ts <= ?
            ORDER BY priority ASC, start_ts ASC
            """,
            (bed_ts - 1800, wake_ts + 1800),
        ).fetchall()

        # Filter to primary priority present with asleep stages
        segs_list = [dict(r) for r in raw_segs]
        best_p = min((s["priority"] for s in segs_list if s["stage"] != "InBed"), default=3)
        filtered = [s for s in segs_list if s["priority"] == best_p and s["stage"] != "InBed"]
        if not filtered:
            filtered = segs_list

        hr_rows = _rows_to_dicts(
            conn.execute(
                "SELECT ts, bpm FROM heart_rate_samples WHERE ts BETWEEN ? AND ? ORDER BY ts ASC",
                (bed_ts - 600, wake_ts + 600),
            ).fetchall()
        )
        return {
            "night": n_dict,
            "segments": filtered,
            "heart_rate": hr_rows,
        }
    finally:
        conn.close()


@app.get("/api/stress")
def api_stress(
    range: str = Query("1y"),
    start: Optional[str] = Query(None),
    end: Optional[str] = Query(None),
) -> Dict[str, Any]:
    conn = _db()
    try:
        s_day, e_day = _resolve_range(conn, range, start, end)
        series = _rows_to_dicts(
            conn.execute(
                """
                SELECT st.*, dm.hrv_sdnn, dm.rhr, dm.active_kcal, dm.daylight_min,
                       sl.total_sleep_min, sl.sleep_score, sl.bedtime_offset_hr
                FROM stress_daily st
                LEFT JOIN daily_metrics dm ON dm.day = st.day
                LEFT JOIN sleep_nights sl ON sl.day = st.day
                WHERE st.day BETWEEN ? AND ?
                ORDER BY st.day ASC
                """,
                (s_day, e_day),
            ).fetchall()
        )
        for r in series:
            r["factors"] = json.loads(r.pop("factors_json") or "[]")

        # Full recent 365 days heatmap ending at anchor
        anchor = _latest_anchor_day(conn)
        hm_start = (datetime.strptime(anchor, "%Y-%m-%d") - timedelta(days=364)).strftime("%Y-%m-%d")
        heatmap = _rows_to_dicts(
            conn.execute(
                "SELECT day, stress_score, recovery_score, stress_level FROM stress_daily WHERE day BETWEEN ? AND ? ORDER BY day ASC",
                (hm_start, anchor),
            ).fetchall()
        )

        # Distribution counts in selected range
        dist = {"放松恢复": 0, "平稳均衡": 0, "压力偏高": 0, "高压透支": 0}
        for r in series:
            lvl = r["stress_level"]
            if lvl in dist:
                dist[lvl] += 1

        notable_events = _rows_to_dicts(
            conn.execute(
                "SELECT event_type, day, start_ts, detail FROM health_events WHERE event_type IN ('HighHeartRateEvent','LowCardioFitnessEvent') ORDER BY start_ts DESC"
            ).fetchall()
        )
        notes = {
            r["day"]: {
                "subjective_stress": r["subjective_stress"],
                "mood": r["mood"],
                "tags": json.loads(r["tags_json"] or "[]"),
                "note": r["note"],
            }
            for r in conn.execute("SELECT * FROM user_notes")
        }

        return {
            "range": {"start": s_day, "end": e_day},
            "latest": series[-1] if series else None,
            "avg_stress": round(float(np.mean([r["stress_score"] for r in series])), 1) if series else 0.0,
            "avg_recovery": round(float(np.mean([r["recovery_score"] for r in series])), 1) if series else 0.0,
            "distribution": dist,
            "series": series,
            "heatmap_365d": heatmap,
            "notable_events": notable_events,
            "notes": notes,
        }
    finally:
        conn.close()


@app.get("/api/stress/day/{day}")
def api_stress_day(day: str) -> Dict[str, Any]:
    conn = _db()
    try:
        st = conn.execute(
            """
            SELECT st.*, dm.hrv_sdnn, dm.rhr, dm.active_kcal, dm.steps, dm.daylight_min,
                   sl.total_sleep_min, sl.sleep_score, sl.bedtime_offset_hr, sl.bedtime_ts, sl.wake_ts
            FROM stress_daily st
            LEFT JOIN daily_metrics dm ON dm.day = st.day
            LEFT JOIN sleep_nights sl ON sl.day = st.day
            WHERE st.day = ?
            """,
            (day,),
        ).fetchone()
        st_dict = dict(st) if st else {"day": day, "stress_score": None, "factors_json": "[]"}
        st_dict["factors"] = json.loads(st_dict.pop("factors_json", "[]") or "[]")

        hr_samples = _rows_to_dicts(
            conn.execute("SELECT ts, bpm FROM heart_rate_samples WHERE day=? ORDER BY ts ASC", (day,)).fetchall()
        )
        workouts = _rows_to_dicts(
            conn.execute(
                "SELECT activity_type, start_ts, end_ts, duration_min, active_kcal, avg_hr FROM workouts WHERE day=? ORDER BY start_ts ASC",
                (day,),
            ).fetchall()
        )
        for w in workouts:
            w["activity_cn"] = WORKOUT_CN_NAMES.get(w["activity_type"], w["activity_type"])

        events = _rows_to_dicts(
            conn.execute("SELECT event_type, start_ts, end_ts, detail FROM health_events WHERE day=?", (day,)).fetchall()
        )
        note_row = conn.execute("SELECT * FROM user_notes WHERE day=?", (day,)).fetchone()
        note = None
        if note_row:
            note = {
                "subjective_stress": note_row["subjective_stress"],
                "mood": note_row["mood"],
                "tags": json.loads(note_row["tags_json"] or "[]"),
                "note": note_row["note"],
                "updated_at": note_row["updated_at"],
            }

        return {
            "summary": st_dict,
            "heart_rate": hr_samples,
            "workouts": workouts,
            "events": events,
            "user_note": note,
        }
    finally:
        conn.close()


@app.get("/api/stress/insights")
def api_stress_insights() -> Dict[str, Any]:
    """Mine real personal triggers across 1,000+ paired days."""
    conn = _db()
    try:
        rows = _rows_to_dicts(
            conn.execute(
                """
                SELECT st.day, st.stress_score, st.recovery_score,
                       dm.rhr, dm.hrv_sdnn, dm.active_kcal, dm.daylight_min,
                       sl.total_sleep_min, sl.deep_min, sl.sleep_score, sl.bedtime_offset_hr
                FROM stress_daily st
                JOIN daily_metrics dm ON dm.day = st.day
                LEFT JOIN sleep_nights sl ON sl.day = st.day
                ORDER BY st.day ASC
                """
            ).fetchall()
        )
        by_day = {r["day"]: r for r in rows}

        def cmp_stats(grp_a: List[Dict[str, Any]], grp_b: List[Dict[str, Any]], key: str) -> Optional[Tuple[float, float, int, int]]:
            va = [r[key] for r in grp_a if r.get(key) is not None]
            vb = [r[key] for r in grp_b if r.get(key) is not None]
            if len(va) < 10 or len(vb) < 10:
                return None
            return round(float(np.mean(va)), 1), round(float(np.mean(vb)), 1), len(va), len(vb)

        triggers: List[Dict[str, Any]] = []

        # 1. Late bedtime (>01:00 vs <=23:45)
        late = [r for r in rows if r["bedtime_offset_hr"] is not None and r["bedtime_offset_hr"] >= 1.0]
        early = [r for r in rows if r["bedtime_offset_hr"] is not None and r["bedtime_offset_hr"] <= -0.25]
        s_res = cmp_stats(late, early, "stress_score")
        rhr_res = cmp_stats(late, early, "rhr")
        hrv_res = cmp_stats(late, early, "hrv_sdnn")
        if s_res:
            triggers.append({
                "id": "late_bedtime",
                "title": "熬夜入睡效应（凌晨 01:00 后 vs 23:45 前）",
                "impact_score": round(s_res[0] - s_res[1], 1),
                "sample_counts": f"晚睡 {s_res[2]} 晚 vs 早睡 {s_res[3]} 晚",
                "metrics": [
                    {"name": "次日压力指数", "a": s_res[0], "b": s_res[1], "unit": "分"},
                    {"name": "静息心率", "a": rhr_res[0], "b": rhr_res[1], "unit": "bpm"} if rhr_res else None,
                    {"name": "HRV SDNN", "a": hrv_res[0], "b": hrv_res[1], "unit": "ms"} if hrv_res else None,
                ],
                "conclusion": f"当你凌晨 1 点后才入睡时，次日生理压力平均升高 {s_res[0] - s_res[1]:+.1f} 分" + (
                    f"，静息心率上升 {rhr_res[0] - rhr_res[1]:+.1f} bpm。" if rhr_res else "。"
                ),
            })

        # 2. Short sleep (<6h vs >=7.5h)
        short_s = [r for r in rows if r["total_sleep_min"] is not None and r["total_sleep_min"] < 360]
        full_s = [r for r in rows if r["total_sleep_min"] is not None and r["total_sleep_min"] >= 450]
        ss_res = cmp_stats(short_s, full_s, "stress_score")
        ss_hrv = cmp_stats(short_s, full_s, "hrv_sdnn")
        if ss_res:
            triggers.append({
                "id": "short_sleep",
                "title": "睡眠不足阈值（< 6 小时 vs ≥ 7.5 小时）",
                "impact_score": round(ss_res[0] - ss_res[1], 1),
                "sample_counts": f"缺觉 {ss_res[2]} 晚 vs 睡足 {ss_res[3]} 晚",
                "metrics": [
                    {"name": "次日压力指数", "a": ss_res[0], "b": ss_res[1], "unit": "分"},
                    {"name": "HRV SDNN", "a": ss_hrv[0], "b": ss_hrv[1], "unit": "ms"} if ss_hrv else None,
                ],
                "conclusion": f"睡眠不足 6 小时会导致次日压力上升 {ss_res[0] - ss_res[1]:+.1f} 分" + (
                    (f"，HRV 降低 {abs(ss_hrv[0] - ss_hrv[1]):.1f} ms。" if (ss_hrv[0] - ss_hrv[1]) < 0 else f"，HRV 变化 {ss_hrv[0] - ss_hrv[1]:+.1f} ms。")
                    if ss_hrv
                    else "。"
                ),
            })

        # 3. Previous-day daylight protection (>=30m vs <15m)
        sun_hi, sun_lo = [], []
        act_mod, act_sed = [], []
        for r in rows:
            prev_day = (datetime.strptime(r["day"], "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
            pr = by_day.get(prev_day)
            if not pr:
                continue
            if pr["daylight_min"] is not None:
                if pr["daylight_min"] >= 30:
                    sun_hi.append(r)
                elif pr["daylight_min"] < 15:
                    sun_lo.append(r)
            if pr["active_kcal"] is not None:
                if 300 <= pr["active_kcal"] <= 650:
                    act_mod.append(r)
                elif pr["active_kcal"] < 200:
                    act_sed.append(r)

        dl_res = cmp_stats(sun_hi, sun_lo, "stress_score")
        dl_slp = cmp_stats(sun_hi, sun_lo, "sleep_score")
        if dl_res:
            triggers.append({
                "id": "daylight_shield",
                "title": "户外日照调节效应（前日 ≥ 30 分钟 vs < 15 分钟）",
                "impact_score": round(dl_res[0] - dl_res[1], 1),
                "sample_counts": f"足日照 {dl_res[2]} 天 vs 少日照 {dl_res[3]} 天",
                "metrics": [
                    {"name": "次日压力指数", "a": dl_res[0], "b": dl_res[1], "unit": "分"},
                    {"name": "夜间睡眠评分", "a": dl_slp[0], "b": dl_slp[1], "unit": "分"} if dl_slp else None,
                ],
                "conclusion": f"前一天接触 ≥30 分钟户外日照，当晚睡眠评分变化 {dl_slp[0] - dl_slp[1]:+.1f} 分，次日压力变化 {dl_res[0] - dl_res[1]:+.1f} 分。" if dl_slp else "",
            })

        # 4. Moderate exercise vs sedentary
        ex_res = cmp_stats(act_mod, act_sed, "deep_min")
        ex_rec = cmp_stats(act_mod, act_sed, "recovery_score")
        if ex_res and ex_rec:
            triggers.append({
                "id": "exercise_recovery",
                "title": "中度运动消耗收益（前日 300-650 kcal vs < 200 kcal）",
                "impact_score": round(ex_rec[0] - ex_rec[1], 1),
                "sample_counts": f"中度运动 {ex_res[2]} 天 vs 少动 {ex_res[3]} 天",
                "metrics": [
                    {"name": "深度睡眠时长", "a": ex_res[0], "b": ex_res[1], "unit": "分"},
                    {"name": "次日恢复度", "a": ex_rec[0], "b": ex_rec[1], "unit": "%"},
                ],
                "conclusion": f"前一日保持 300–650 kcal 中度活动时，当晚深睡时长变化 {ex_res[0] - ex_res[1]:+.1f} 分钟，次日恢复度变化 {ex_rec[0] - ex_rec[1]:+.1f}%。",
            })

        for t in triggers:
            t["metrics"] = [m for m in t["metrics"] if m is not None]

        # Sample up to 360 recent paired points for scatter plots
        scatter = [
            {
                "day": r["day"],
                "sleep_hr": round(r["total_sleep_min"] / 60.0, 2) if r["total_sleep_min"] else None,
                "bedtime_offset_hr": r["bedtime_offset_hr"],
                "stress_score": r["stress_score"],
                "hrv_sdnn": r["hrv_sdnn"],
                "rhr": r["rhr"],
            }
            for r in rows[-365:]
            if r["total_sleep_min"] is not None
        ]
        return {"triggers": triggers, "scatter": scatter}
    finally:
        conn.close()


@app.post("/api/notes/{day}")
def api_save_note(day: str, payload: NotePayload) -> Dict[str, Any]:
    conn = _db()
    try:
        now_s = datetime.now(TZ_SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            """
            INSERT INTO user_notes(day, subjective_stress, mood, tags_json, note, updated_at)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(day) DO UPDATE SET
                subjective_stress=excluded.subjective_stress,
                mood=excluded.mood,
                tags_json=excluded.tags_json,
                note=excluded.note,
                updated_at=excluded.updated_at
            """,
            (
                day,
                payload.subjective_stress,
                payload.mood,
                json.dumps(payload.tags, ensure_ascii=False),
                payload.note or "",
                now_s,
            ),
        )
        conn.commit()
        return {"ok": True, "day": day, "updated_at": now_s}
    finally:
        conn.close()


@app.get("/api/fitness")
def api_fitness(
    range: str = Query("1y"),
    start: Optional[str] = Query(None),
    end: Optional[str] = Query(None),
) -> Dict[str, Any]:
    conn = _db()
    try:
        s_day, e_day = _resolve_range(conn, range, start, end)
        workouts = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM workouts WHERE day BETWEEN ? AND ? ORDER BY start_ts DESC", (s_day, e_day)
            ).fetchall()
        )
        for w in workouts:
            w["activity_cn"] = WORKOUT_CN_NAMES.get(w["activity_type"], w["activity_type"])

        # Sport breakdown
        breakdown_map: Dict[str, Dict[str, Any]] = {}
        for w in workouts:
            t = w["activity_type"]
            ent = breakdown_map.setdefault(
                t,
                {"activity_type": t, "activity_cn": w["activity_cn"], "sessions": 0, "duration_min": 0.0, "active_kcal": 0.0, "distance_km": 0.0},
            )
            ent["sessions"] += 1
            ent["duration_min"] += w["duration_min"] or 0.0
            ent["active_kcal"] += w["active_kcal"] or 0.0
            ent["distance_km"] += w["distance_km"] or 0.0
        breakdown = sorted(
            [
                {
                    **v,
                    "duration_hr": round(v["duration_min"] / 60.0, 1),
                    "active_kcal": round(v["active_kcal"], 0),
                    "distance_km": round(v["distance_km"], 1),
                }
                for v in breakdown_map.values()
            ],
            key=lambda x: x["duration_min"],
            reverse=True,
        )

        # VO2Max & HRR series (always show all or in range; let's return both in-range & full VO2Max trend)
        vo2_rows = _rows_to_dicts(
            conn.execute(
                "SELECT day, value FROM vitals_raw WHERE metric='VO2Max' AND day BETWEEN ? AND ? ORDER BY ts ASC",
                (s_day, e_day),
            ).fetchall()
        )
        hrr_rows = _rows_to_dicts(
            conn.execute(
                "SELECT day, value FROM vitals_raw WHERE metric='HeartRateRecoveryOneMinute' AND day BETWEEN ? AND ? ORDER BY ts ASC",
                (s_day, e_day),
            ).fetchall()
        )
        rings = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM activity_summaries WHERE day BETWEEN ? AND ? ORDER BY day ASC",
                (s_day, e_day),
            ).fetchall()
        )

        valid_rings = [r for r in rings if (r["active_goal"] or 0) > 0]
        move_closed = sum(1 for r in valid_rings if r["active_kcal"] >= r["active_goal"])
        ex_closed = sum(1 for r in valid_rings if (r["exercise_goal"] or 0) > 0 and r["exercise_min"] >= r["exercise_goal"])
        stand_closed = sum(1 for r in valid_rings if (r["stand_goal"] or 0) > 0 and r["stand_hours"] >= r["stand_goal"])
        all_closed = sum(
            1
            for r in valid_rings
            if r["active_kcal"] >= r["active_goal"]
            and ((r["exercise_goal"] or 0) <= 0 or r["exercise_min"] >= r["exercise_goal"])
            and ((r["stand_goal"] or 0) <= 0 or r["stand_hours"] >= r["stand_goal"])
        )

        return {
            "range": {"start": s_day, "end": e_day},
            "summary": {
                "total_sessions": len(workouts),
                "total_hours": round(sum((w["duration_min"] or 0) for w in workouts) / 60.0, 1),
                "total_kcal": round(sum((w["active_kcal"] or 0) for w in workouts), 0),
                "latest_vo2max": vo2_rows[-1]["value"] if vo2_rows else None,
                "latest_hrr": hrr_rows[-1]["value"] if hrr_rows else None,
                "ring_days": len(valid_rings),
                "move_closed": move_closed,
                "exercise_closed": ex_closed,
                "stand_closed": stand_closed,
                "all_three_closed": all_closed,
            },
            "breakdown": breakdown,
            "vo2max": vo2_rows,
            "hrr": hrr_rows,
            "rings": rings[-120:],
            "workouts": workouts[:300],
        }
    finally:
        conn.close()


@app.get("/api/routes")
def api_routes() -> Dict[str, Any]:
    conn = _db()
    try:
        rows = _rows_to_dicts(
            conn.execute(
                """
                SELECT g.filename, g.workout_day, g.start_ts, g.end_ts, g.point_count,
                       g.distance_km, g.elevation_gain_m, g.avg_speed_kmh, g.max_speed_kmh,
                       w.activity_type, w.duration_min, w.avg_hr, w.active_kcal
                FROM gpx_routes g
                LEFT JOIN workouts w ON w.route_file = g.filename
                ORDER BY g.start_ts DESC
                """
            ).fetchall()
        )
        for r in rows:
            r["activity_cn"] = WORKOUT_CN_NAMES.get(r.get("activity_type") or "", r.get("activity_type") or "户外运动")
        return {"count": len(rows), "routes": rows}
    finally:
        conn.close()


@app.get("/api/routes/{filename}")
def api_route_detail(filename: str) -> Dict[str, Any]:
    conn = _db()
    try:
        row = conn.execute("SELECT * FROM gpx_routes WHERE filename=?", (filename,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="未找到指定 GPS 轨迹")
        d = dict(row)
        d["track"] = json.loads(d.pop("track_json") or "[]")
        return d
    finally:
        conn.close()


@app.get("/api/ecg")
def api_ecg_list() -> Dict[str, Any]:
    conn = _db()
    try:
        rows = _rows_to_dicts(
            conn.execute(
                "SELECT filename, recorded_at, day, classification, symptoms, device, sample_rate_hz, avg_bpm, sample_count FROM ecg_records ORDER BY recorded_at DESC"
            ).fetchall()
        )
        return {"count": len(rows), "records": rows}
    finally:
        conn.close()


@app.get("/api/ecg/{filename}")
def api_ecg_detail(filename: str) -> Dict[str, Any]:
    conn = _db()
    try:
        row = conn.execute("SELECT * FROM ecg_records WHERE filename=?", (filename,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="未找到指定心电图记录")
        d = dict(row)
        d["samples"] = json.loads(d.pop("samples_json") or "[]")
        return d
    finally:
        conn.close()


@app.get("/api/radar")
def api_radar(
    range_key: str = Query("1y", alias="range"),
    start: Optional[str] = Query(None),
    end: Optional[str] = Query(None),
) -> Dict[str, Any]:
    """Blind-spot health audit: NEAT/sedentary, hearing/noise, SpO2 dips, walking HR efficiency, gait & daylight."""
    conn = _db()
    try:
        s_day, e_day = _resolve_range(conn, range_key, start, end)

        dm_rows = _rows_to_dicts(
            conn.execute(
                """
                SELECT dm.day, dm.steps, dm.stand_hours, dm.walking_hr, dm.spo2_avg,
                       dm.resp_rate, dm.daylight_min, dm.headphone_db_avg, dm.env_db_avg,
                       b.weight_ema7
                FROM daily_metrics dm
                LEFT JOIN body_daily b ON b.day = dm.day
                WHERE dm.day BETWEEN ? AND ?
                ORDER BY dm.day ASC
                """,
                (s_day, e_day),
            ).fetchall()
        )

        # 1. Sedentary / NEAT summary & weekday profile
        steps_valid = [r["steps"] for r in dm_rows if r["steps"] is not None]
        stand_valid = [r["stand_hours"] for r in dm_rows if r["stand_hours"] is not None]
        wk_buckets: List[List[float]] = [[] for _ in range(7)]
        for r in dm_rows:
            if r["steps"] is not None:
                wd = datetime.strptime(r["day"], "%Y-%m-%d").weekday()
                wk_buckets[wd].append(float(r["steps"]))
        wk_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        weekday_steps = [
            {"weekday": wk_names[i], "avg_steps": round(float(np.mean(wk_buckets[i])), 0) if wk_buckets[i] else 0}
            for i in range(7)
        ]

        sedentary = {
            "days": len(steps_valid),
            "avg_steps": round(float(np.mean(steps_valid)), 0) if steps_valid else 0,
            "days_under_5k": sum(1 for x in steps_valid if x < 5000),
            "pct_under_5k": round(sum(1 for x in steps_valid if x < 5000) / max(len(steps_valid), 1) * 100, 1),
            "days_over_8k": sum(1 for x in steps_valid if x >= 8000),
            "avg_stand_hours": round(float(np.mean(stand_valid)), 1) if stand_valid else 0.0,
            "days_under_8h_stand": sum(1 for x in stand_valid if x < 8),
            "weekday_steps": weekday_steps,
        }

        # 2. Hearing & AudioExposureEvent 24h distribution
        hp_vals = [r["headphone_db_avg"] for r in dm_rows if r["headphone_db_avg"] is not None]
        env_vals = [r["env_db_avg"] for r in dm_rows if r["env_db_avg"] is not None]
        aud_rows = conn.execute(
            "SELECT day, start_ts FROM health_events WHERE event_type='AudioExposureEvent' AND day BETWEEN ? AND ? ORDER BY start_ts DESC",
            (s_day, e_day),
        ).fetchall()
        hour_hist = [0] * 24
        for ar in aud_rows:
            hr = datetime.fromtimestamp(int(ar["start_ts"]), tz=TZ_SHANGHAI).hour
            hour_hist[hr] += 1
        hearing = {
            "headphone_avg_db": round(float(np.mean(hp_vals)), 1) if hp_vals else None,
            "env_avg_db": round(float(np.mean(env_vals)), 1) if env_vals else None,
            "audio_event_count": len(aud_rows),
            "audio_event_days": len({ar["day"] for ar in aud_rows}),
            "hourly_events": [{"hour": f"{h:02d}:00", "count": hour_hist[h]} for h in range(24)],
        }

        # 3. SpO2 dips (<90% / <92%)
        spo2_vals = [r["spo2_avg"] for r in dm_rows if r["spo2_avg"] is not None]
        low_spo2_rows = _rows_to_dicts(
            conn.execute(
                """
                SELECT day, ts, value, source
                FROM vitals_raw
                WHERE metric='OxygenSaturation' AND value < 92.0 AND day BETWEEN ? AND ?
                ORDER BY ts DESC LIMIT 80
                """,
                (s_day, e_day),
            ).fetchall()
        )
        for lr in low_spo2_rows:
            lr["time_str"] = datetime.fromtimestamp(int(lr["ts"]), tz=TZ_SHANGHAI).strftime("%H:%M")
        spo2_under_90 = sum(1 for lr in low_spo2_rows if lr["value"] < 90.0)
        spo2_summary = {
            "avg_pct": round(float(np.mean(spo2_vals)), 2) if spo2_vals else None,
            "under_90_count": spo2_under_90,
            "under_92_count": len(low_spo2_rows),
            "low_events": low_spo2_rows[:30],
        }

        # 4. Walking HR efficiency
        whr_pts = [r["walking_hr"] for r in dm_rows if r["walking_hr"] is not None]
        whr_first30 = whr_pts[:30]
        whr_last30 = whr_pts[-30:]
        cardio_eff = {
            "avg_walking_hr": round(float(np.mean(whr_pts)), 1) if whr_pts else None,
            "early_30d_walking_hr": round(float(np.mean(whr_first30)), 1) if whr_first30 else None,
            "recent_30d_walking_hr": round(float(np.mean(whr_last30)), 1) if whr_last30 else None,
            "delta_walking_hr": round(float(np.mean(whr_last30)) - float(np.mean(whr_first30)), 1)
            if (whr_first30 and whr_last30)
            else None,
        }

        # 5. Gait biomechanics summary
        def _gait_stat(metric: str, pct_scale: bool = False) -> Optional[float]:
            vals = [
                float(r[0])
                for r in conn.execute(
                    "SELECT value FROM vitals_raw WHERE metric=? AND day BETWEEN ? AND ?",
                    (metric, s_day, e_day),
                )
            ]
            if not vals:
                return None
            m = float(np.mean(vals))
            if pct_scale and m <= 1.0:
                m *= 100.0
            return round(m, 2)

        gait = {
            "walking_speed_kmh": _gait_stat("WalkingSpeed"),
            "step_length_cm": _gait_stat("WalkingStepLength"),
            "asymmetry_pct": _gait_stat("WalkingAsymmetryPercentage", pct_scale=True),
            "double_support_pct": _gait_stat("WalkingDoubleSupportPercentage", pct_scale=True),
            "steadiness_pct": _gait_stat("AppleWalkingSteadiness", pct_scale=True),
        }

        # 6. Monthly daylight summary (with seasonal sleeve caveat)
        month_dl: Dict[str, List[float]] = {}
        for r in dm_rows:
            if r["daylight_min"] is not None:
                ym = r["day"][:7]
                month_dl.setdefault(ym, []).append(float(r["daylight_min"]))
        daylight_monthly = [
            {
                "month": ym,
                "median_min": round(float(np.median(vals)), 1),
                "mean_min": round(float(np.mean(vals)), 1),
            }
            for ym, vals in sorted(month_dl.items())
        ]
        all_dl = [r["daylight_min"] for r in dm_rows if r["daylight_min"] is not None]
        daylight = {
            "days": len(all_dl),
            "median_min": round(float(np.median(all_dl)), 1) if all_dl else None,
            "monthly": daylight_monthly,
            "caveat": "Apple Watch 光学传感器位于表盘正面，秋冬季穿着长袖外套遮挡表盘会导致户外光照时长明显低估，建议重点对比春夏短袖期趋势。",
        }

        return {
            "range": {"start": s_day, "end": e_day},
            "sedentary": sedentary,
            "hearing": hearing,
            "spo2": spo2_summary,
            "cardio_efficiency": cardio_eff,
            "gait": gait,
            "daylight": daylight,
            "timeline": dm_rows,
        }
    finally:
        conn.close()


@app.get("/api/datahub/summary")
def api_datahub_summary() -> Dict[str, Any]:
    conn = _db()
    try:
        db_file = get_db_path()
        db_size_mb = round(db_file.stat().st_size / (1024**2), 2) if db_file.exists() else 0.0
        batches = _rows_to_dicts(conn.execute("SELECT * FROM import_batches ORDER BY id DESC LIMIT 20").fetchall())
        tables = [
            ("body_daily", "体重与体成分日序列"),
            ("sleep_nights", "睡眠分期与夜间生理"),
            ("stress_daily", "个人压力与恢复评分"),
            ("daily_metrics", "全维度日汇总指标"),
            ("heart_rate_samples", "心率高频原始采样"),
            ("workouts", "体能训练记录"),
            ("gpx_routes", "户外 GPS 轨迹"),
            ("ecg_records", "心电图 ECG 波形"),
            ("user_notes", "个人主观标签与日记"),
        ]
        inventory = []
        for tbl, label in tables:
            cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            inventory.append({"table": tbl, "label": label, "rows": cnt})

        return {
            "db_path": str(db_file),
            "db_size_mb": db_size_mb,
            "inventory": inventory,
            "batches": batches,
        }
    finally:
        conn.close()


def _start_background_import(path_str: str, cleanup_after: bool = False) -> None:
    def worker() -> None:
        try:
            run_import(path_str, db_path=get_db_path(), progress=PROGRESS, rebuild_analytics_fn=rebuild_materialized_analytics)
        finally:
            if cleanup_after:
                try:
                    Path(path_str).unlink(missing_ok=True)
                except Exception:
                    pass

    t = threading.Thread(target=worker, daemon=True)
    t.start()


@app.post("/api/import/local-path")
def api_import_local_path(payload: LocalPathPayload) -> Dict[str, Any]:
    if PROGRESS.running:
        raise HTTPException(status_code=409, detail="当前已有数据导入任务正在执行")
    p = Path(payload.path.strip().strip('"'))
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"文件或目录不存在: {p}")
    _start_background_import(str(p), cleanup_after=False)
    return {"started": True, "path": str(p)}


@app.post("/api/import/upload")
async def api_import_upload(request: Request) -> Dict[str, Any]:
    if PROGRESS.running:
        raise HTTPException(status_code=409, detail="当前已有数据导入任务正在执行")
    from urllib.parse import unquote

    filename = unquote(request.headers.get("x-filename", "export.zip"))
    suffix = Path(filename).suffix or ".zip"
    tmp_dir = Path(tempfile.gettempdir()) / "vitalis_uploads"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    dst = tmp_dir / f"upload_{int(datetime.now().timestamp())}{suffix}"
    with open(dst, "wb") as out:
        async for chunk in request.stream():
            out.write(chunk)
    _start_background_import(str(dst), cleanup_after=True)
    return {"started": True, "path": str(dst)}


@app.get("/api/import/status")
def api_import_status() -> Dict[str, Any]:
    return PROGRESS.snapshot()


EXPORTABLE_TABLES = {"daily_metrics", "body_daily", "sleep_nights", "stress_daily", "workouts"}


@app.get("/api/export/csv/{table}")
def api_export_csv(table: str) -> StreamingResponse:
    if table not in EXPORTABLE_TABLES:
        raise HTTPException(status_code=400, detail="不支持导出的数据表")
    conn = _db()
    try:
        cur = conn.execute(f"SELECT * FROM {table} ORDER BY 1 DESC")
        cols = [d[0] for d in cur.description]
        buf = io.StringIO()
        # Write UTF-8 BOM for direct Excel compatibility
        buf.write("\ufeff")
        writer = csv.writer(buf)
        writer.writerow(cols)
        for row in cur:
            writer.writerow([row[c] for c in cols])
        buf.seek(0)
        return StreamingResponse(
            iter([buf.getvalue().encode("utf-8")]),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="vitalis_{table}.csv"'},
        )
    finally:
        conn.close()


# Serve custom app icon for browser --app mode taskbar/titlebar
@app.get("/favicon.ico", include_in_schema=False)
def serve_favicon() -> FileResponse:
    ico = Path(__file__).resolve().parent.parent / "vitalis.ico"
    if ico.is_file():
        return FileResponse(str(ico), media_type="image/x-icon")
    raise HTTPException(status_code=404, detail="favicon not found")


# Serve built React SPA dynamically so importing server before build still works
@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa(full_path: str) -> FileResponse:
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found")
    if not FRONTEND_DIST.is_dir():
        raise HTTPException(status_code=404, detail="Frontend dist not built yet")
    dist_root = FRONTEND_DIST.resolve()
    if full_path:
        candidate = (dist_root / full_path).resolve()
        if candidate.is_relative_to(dist_root) and candidate.is_file():
            return FileResponse(str(candidate))
    return FileResponse(str(dist_root / "index.html"))
