"""CLI entrypoint for running Apple Health import and verifying vitalis.db integrity."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend.analytics import rebuild_materialized_analytics
from backend.db import get_connection, get_db_path
from backend.importer import run_import


def verify_db(db_path: Path) -> None:
    conn = get_connection(db_path, readonly=True)
    try:
        # 1. Body check
        b_cnt = conn.execute("SELECT COUNT(*) FROM body_daily").fetchone()[0]
        b_latest = conn.execute("SELECT * FROM body_daily ORDER BY day DESC LIMIT 1").fetchone()
        b_mj_first = conn.execute(
            "SELECT * FROM body_daily WHERE day >= '2025-11-29' ORDER BY day ASC LIMIT 1"
        ).fetchone()
        print(f"[Body] days={b_cnt}, latest={dict(b_latest) if b_latest else None}")
        print(f"[Body] 2025-11-29+ first={dict(b_mj_first) if b_mj_first else None}")
        assert b_cnt >= 140, f"Expected >= 140 body days, got {b_cnt}"
        assert b_latest and abs(b_latest["weight_kg"] - 76.6) < 0.5, f"Unexpected latest weight: {b_latest}"
        assert b_latest["body_fat_pct"] is not None and 10.0 <= b_latest["body_fat_pct"] <= 30.0, (
            f"Body fat % scaling failed: {b_latest['body_fat_pct']}"
        )

        # 2. Sleep check
        s_cnt = conn.execute("SELECT COUNT(*) FROM sleep_nights").fetchone()[0]
        s_recent = conn.execute(
            "SELECT * FROM sleep_nights WHERE deep_min > 0 ORDER BY day DESC LIMIT 1"
        ).fetchone()
        print(f"[Sleep] nights={s_cnt}, recent_staged={dict(s_recent) if s_recent else None}")
        assert s_cnt > 1000, f"Expected > 1000 sleep nights, got {s_cnt}"
        assert s_recent and s_recent["deep_min"] > 0 and s_recent["rem_min"] > 0 and s_recent["core_min"] > 0
        if s_recent["spo2_avg"] is not None:
            assert 85.0 <= s_recent["spo2_avg"] <= 100.0, f"SpO2 scaling failed: {s_recent['spo2_avg']}"

        # 3. Stress check
        st_cnt = conn.execute("SELECT COUNT(*) FROM stress_daily").fetchone()[0]
        st_latest = conn.execute("SELECT * FROM stress_daily ORDER BY day DESC LIMIT 1").fetchone()
        st_bounds = conn.execute("SELECT MIN(stress_score), MAX(stress_score) FROM stress_daily").fetchone()
        print(f"[Stress] days={st_cnt}, range={tuple(st_bounds)}, latest={dict(st_latest) if st_latest else None}")
        assert st_cnt > 1000, f"Expected > 1000 stress days, got {st_cnt}"
        assert 5.0 <= st_bounds[0] and st_bounds[1] <= 98.0
        assert st_latest and st_latest["factors_json"]

        # 4. Workouts / GPX / ECG / Events
        w_cnt = conn.execute("SELECT COUNT(*) FROM workouts").fetchone()[0]
        g_cnt = conn.execute("SELECT COUNT(*) FROM gpx_routes").fetchone()[0]
        e_cnt = conn.execute("SELECT COUNT(*) FROM ecg_records").fetchone()[0]
        hhr_cnt = conn.execute(
            "SELECT COUNT(*) FROM health_events WHERE event_type='HighHeartRateEvent'"
        ).fetchone()[0]
        print(f"[Other] workouts={w_cnt}, gpx_routes={g_cnt}, ecg={e_cnt}, high_hr_events={hhr_cnt}")
        assert w_cnt == 519, f"Expected 519 workouts, got {w_cnt}"
        assert g_cnt == 256, f"Expected 256 gpx_routes, got {g_cnt}"
        assert e_cnt == 7, f"Expected 7 ecg_records, got {e_cnt}"
        assert hhr_cnt == 3, f"Expected 3 HighHeartRateEvent rows, got {hhr_cnt}"

        print("ALL STEP 1 VERIFICATION ASSERTIONS PASSED!")
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Import Apple Health data into Vitalis SQLite DB")
    parser.add_argument(
        "--source",
        default=str(Path(__file__).resolve().parent.parent / "export.zip"),
        help="Path to Apple Health export folder, .xml, or .zip",
    )
    parser.add_argument("--db", default=str(get_db_path()), help="Target SQLite DB path")
    parser.add_argument("--verify-only", action="store_true", help="Only run verification checks")
    args = parser.parse_args()

    db_path = Path(args.db)
    if not args.verify_only:
        res = run_import(args.source, db_path=db_path, rebuild_analytics_fn=rebuild_materialized_analytics)
        print("Import Result:", res)
    verify_db(db_path)


if __name__ == "__main__":
    main()
