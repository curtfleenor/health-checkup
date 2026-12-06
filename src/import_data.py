#!/usr/bin/env python3
"""Import MacroFactor Excel exports and Apple Health data into health.db."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd

from db import (
    APPLE_HEALTH_MCP_DIR,
    DUCKDB_PATH,
    INBOX_APPLE_HEALTH_DIR,
    INBOX_FITBOD_DIR,
    INBOX_MACROFACTOR_DIR,
    LEGACY_APPLE_HEALTH_DIR,
    MACROFACTOR_DIR,
    PROJECT_ROOT,
    STAGING_DIR,
    HealthDB,
)

NOW = lambda: datetime.now(timezone.utc).isoformat()

CARDIO_EXERCISES = frozenset({
    "Walking", "Running", "Cycling", "Elliptical", "Rowing",
    "Stair Stepper", "Hiking", "Swimming", "Jump Rope",
})


def _date_str(val) -> str:
    if pd.isna(val):
        return None
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d")
    return str(val)[:10]


def _num(val):
    if pd.isna(val):
        return None
    return float(val)


def _int(val):
    if pd.isna(val):
        return None
    return int(round(float(val)))


def _macrofactor_search_dirs() -> list[Path]:
    dirs: list[Path] = []
    if INBOX_MACROFACTOR_DIR.exists():
        dirs.append(INBOX_MACROFACTOR_DIR)
    if MACROFACTOR_DIR.exists() and MACROFACTOR_DIR not in dirs:
        dirs.append(MACROFACTOR_DIR)
    return dirs


def _apple_health_search_roots() -> list[Path]:
    roots: list[Path] = []
    if INBOX_APPLE_HEALTH_DIR.exists():
        roots.append(INBOX_APPLE_HEALTH_DIR)
    if LEGACY_APPLE_HEALTH_DIR.exists() and LEGACY_APPLE_HEALTH_DIR not in roots:
        roots.append(LEGACY_APPLE_HEALTH_DIR)
    return roots


def find_macrofactor_export(pattern: str) -> Path | None:
    files: list[Path] = []
    for directory in _macrofactor_search_dirs():
        files.extend(directory.glob(pattern))
    if not files:
        return None
    return max(files, key=lambda p: p.stat().st_mtime)


def _extract_export_xml(zip_path: Path) -> Path:
    STAGING_DIR.mkdir(parents=True, exist_ok=True)
    out = STAGING_DIR / "export.xml"
    with zipfile.ZipFile(zip_path) as zf:
        matches = [n for n in zf.namelist() if n.endswith("export.xml")]
        if not matches:
            raise FileNotFoundError(f"No export.xml found inside {zip_path.name}")
        name = min(matches, key=len)
        with zf.open(name) as src, open(out, "wb") as dst:
            shutil.copyfileobj(src, dst)
    return out


def find_apple_health_export() -> Path | None:
    candidates: list[tuple[float, Path, str]] = []

    for root in _apple_health_search_roots():
        for xml in root.rglob("export.xml"):
            candidates.append((xml.stat().st_mtime, xml, "xml"))
        for z in root.rglob("*.zip"):
            candidates.append((z.stat().st_mtime, z, "zip"))

    if not candidates:
        return None

    _, path, kind = max(candidates, key=lambda item: item[0])
    if kind == "zip":
        return _extract_export_xml(path)
    return path


def find_fitbod_export() -> Path | None:
    if not INBOX_FITBOD_DIR.exists():
        return None
    files = list(INBOX_FITBOD_DIR.glob("*.csv"))
    if not files:
        return None
    return max(files, key=lambda p: p.stat().st_mtime)


def _is_cardio_row(exercise: str, duration_s: float, distance_m: float) -> bool:
    if exercise in CARDIO_EXERCISES:
        return True
    return duration_s > 120 and distance_m > 100


def get_inbox_status() -> dict:
    metrics = find_macrofactor_export("MacroFactor-Metrics-*.xlsx")
    food = find_macrofactor_export("MacroFactor-FoodLog-*.xlsx")
    export_xml = find_apple_health_export()
    fitbod = find_fitbod_export()

    status = {
        "inbox_macrofactor": str(INBOX_MACROFACTOR_DIR),
        "inbox_apple_health": str(INBOX_APPLE_HEALTH_DIR),
        "inbox_fitbod": str(INBOX_FITBOD_DIR),
        "macrofactor": {
            "metrics_file": str(metrics) if metrics else None,
            "food_log_file": str(food) if food else None,
            "metrics_mtime": metrics.stat().st_mtime if metrics else None,
            "food_log_mtime": food.stat().st_mtime if food else None,
        },
        "apple_health": {
            "export_file": str(export_xml) if export_xml else None,
            "export_mtime": export_xml.stat().st_mtime if export_xml else None,
            "duckdb_file": str(DUCKDB_PATH) if DUCKDB_PATH.exists() else None,
            "duckdb_mtime": DUCKDB_PATH.stat().st_mtime if DUCKDB_PATH.exists() else None,
        },
        "fitbod": {
            "export_file": str(fitbod) if fitbod else None,
            "export_mtime": fitbod.stat().st_mtime if fitbod else None,
        },
    }
    return status


def import_fitbod(db: HealthDB) -> dict[str, int | str]:
    csv_path = find_fitbod_export()
    if not csv_path:
        raise FileNotFoundError(
            f"No FitBod CSV found. Drop a .csv export into {INBOX_FITBOD_DIR}"
        )

    df = pd.read_csv(csv_path)
    df["Date"] = pd.to_datetime(df["Date"], utc=True)
    df["Reps"] = pd.to_numeric(df["Reps"], errors="coerce").fillna(0).astype(int)
    for col in ("Weight(kg)", "Duration(s)", "Distance(m)", "Incline", "Resistance", "multiplier"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    rows = []
    for _, r in df.iterrows():
        duration = float(r["Duration(s)"])
        distance = float(r["Distance(m)"])
        reps = int(r["Reps"])
        weight = float(r["Weight(kg)"])
        multiplier = float(r["multiplier"]) or 1.0
        exercise = str(r["Exercise"]).strip()
        is_warmup = bool(r["isWarmup"]) if not pd.isna(r["isWarmup"]) else False
        is_cardio = _is_cardio_row(exercise, duration, distance)
        volume = reps * weight * multiplier if not is_cardio else 0.0
        session_at = r["Date"].isoformat()
        rows.append((
            session_at,
            r["Date"].strftime("%Y-%m-%d"),
            exercise,
            reps,
            weight,
            duration,
            distance,
            float(r["Incline"]),
            float(r["Resistance"]),
            1 if is_warmup else 0,
            None if pd.isna(r.get("Note")) else str(r["Note"]),
            multiplier,
            volume,
            1 if is_cardio else 0,
        ))

    with db.connect() as conn:
        conn.execute("DELETE FROM fb_sets")
        conn.executemany(
            """INSERT INTO fb_sets (
                session_at, date, exercise, reps, weight_kg, duration_s, distance_m,
                incline, resistance, is_warmup, note, multiplier, volume_kg, is_cardio
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            rows,
        )
        conn.commit()

    counts: dict[str, int | str] = {
        "fb_sets": len(rows),
        "export_file": str(csv_path),
        "sessions": df["Date"].nunique(),
        "exercises": df["Exercise"].nunique(),
    }
    db.log_import("fitbod", str(csv_path), len(rows))
    return counts


def import_macrofactor(db: HealthDB) -> dict[str, int | str]:
    counts: dict[str, int | str] = {
        "mf_daily": 0, "mf_micronutrients": 0, "mf_food_log": 0, "mf_body_metrics": 0,
    }
    metrics_path = find_macrofactor_export("MacroFactor-Metrics-*.xlsx")
    food_path = find_macrofactor_export("MacroFactor-FoodLog-*.xlsx")
    if not metrics_path or not food_path:
        searched = ", ".join(str(d) for d in _macrofactor_search_dirs())
        raise FileNotFoundError(
            f"No MacroFactor exports found. Drop MacroFactor-Metrics-*.xlsx and "
            f"MacroFactor-FoodLog-*.xlsx into {INBOX_MACROFACTOR_DIR} (also searched: {searched})"
        )

    counts["metrics_file"] = str(metrics_path)
    counts["food_log_file"] = str(food_path)

    macros = pd.read_excel(metrics_path, sheet_name="Calories & Macros")
    micros = pd.read_excel(metrics_path, sheet_name="Micronutrients")
    scale = pd.read_excel(metrics_path, sheet_name="Scale Weight")
    trend = pd.read_excel(metrics_path, sheet_name="Weight Trend")
    expenditure = pd.read_excel(metrics_path, sheet_name="Expenditure")
    steps = pd.read_excel(metrics_path, sheet_name="Steps")

    for df in (macros, micros, scale, trend, expenditure, steps):
        df["Date"] = pd.to_datetime(df["Date"]).dt.strftime("%Y-%m-%d")

    quick = pd.read_excel(food_path, sheet_name="Quick Export")
    quick["Date"] = pd.to_datetime(quick["Date"]).dt.strftime("%Y-%m-%d")
    food_log = pd.read_excel(food_path, sheet_name="Food Log")
    food_log["Date"] = food_log["Date"].astype(str).str[:10]
    body = pd.read_excel(metrics_path, sheet_name="Body Metrics")
    body["Date"] = pd.to_datetime(body["Date"]).dt.strftime("%Y-%m-%d")

    scale_map = scale.set_index("Date")[["Weight (lbs)", "Fat Percent"]].to_dict("index")
    trend_map = trend.set_index("Date")["Trend Weight (lbs)"].to_dict()
    exp_map = expenditure.set_index("Date")["Expenditure"].to_dict()
    steps_map = steps.set_index("Date")["Steps"].to_dict()
    micro_map = micros.set_index("Date").to_dict("index")

    quick_targets = quick.set_index("Date")[
        ["Target Calories (kcal)", "Target Protein (g)", "Target Fat (g)", "Target Carbs (g)"]
    ].to_dict("index")

    daily_rows = []
    for _, row in macros.iterrows():
        d = row["Date"]
        sw = scale_map.get(d, {})
        micro = micro_map.get(d, {})
        tgt = quick_targets.get(d, {})
        daily_rows.append(
            (
                d,
                _int(row["Calories (kcal)"]),
                _num(row["Protein (g)"]),
                _num(row["Fat (g)"]),
                _num(row["Carbs (g)"]),
                _int(tgt.get("Target Calories (kcal)")),
                _num(tgt.get("Target Protein (g)")),
                _num(tgt.get("Target Fat (g)")),
                _num(tgt.get("Target Carbs (g)")),
                _int(exp_map.get(d)),
                _num(trend_map.get(d)),
                _num(sw.get("Weight (lbs)")),
                _num(sw.get("Fat Percent")),
                _int(steps_map.get(d)),
                _num(micro.get("Fiber (g)")),
                _num(micro.get("Sodium (mg)")),
                _num(micro.get("Sugars (g)")),
                _num(micro.get("Caffeine (mg)")),
                _num(micro.get("Cholesterol (mg)")),
                _num(micro.get("Potassium (mg)")),
                _num(micro.get("Iron (mg)")),
                _num(micro.get("Vitamin D (mcg)")),
                NOW(),
            )
        )

    micro_rows = [
        (d, json.dumps({k: (None if pd.isna(v) else v) for k, v in row.items() if k != "Date"}), NOW())
        for d, row in micro_map.items()
    ]

    food_rows = []
    for _, row in food_log.iterrows():
        food_rows.append(
            (
                row["Date"],
                None if pd.isna(row.get("Time")) else str(row["Time"]),
                str(row["Food Name"]),
                None if pd.isna(row.get("Serving Size")) else str(row["Serving Size"]),
                _num(row.get("Serving Qty")),
                _num(row.get("Serving Weight (g)")),
                _int(row.get("Calories (kcal)")),
                _num(row.get("Protein (g)")),
                _num(row.get("Fat (g)")),
                _num(row.get("Carbs (g)")),
                _num(row.get("Fiber (g)")),
                _num(row.get("Sodium (mg)")),
                _num(row.get("Sugars (g)")),
            )
        )

    body_rows = []
    for _, row in body.iterrows():
        payload = {
            c: _num(row[c])
            for c in body.columns
            if c != "Date" and not pd.isna(row[c])
        }
        if not payload:
            continue
        body_rows.append(
            (
                row["Date"],
                _num(row.get("Chest (in)")),
                _num(row.get("Waist (in)")),
                _num(row.get("Hips (in)")),
                _num(row.get("Neck (in)")),
                _num(row.get("Shoulders (in)")),
                _num(row.get("Visual Body Fat Assessment")),
                json.dumps(payload),
                NOW(),
            )
        )

    with db.connect() as conn:
        conn.execute("DELETE FROM mf_daily")
        conn.execute("DELETE FROM mf_micronutrients")
        conn.execute("DELETE FROM mf_food_log")
        conn.execute("DELETE FROM mf_body_metrics")
        conn.executemany(
            """INSERT INTO mf_daily (
                date, calories, protein_g, fat_g, carbs_g,
                target_calories, target_protein_g, target_fat_g, target_carbs_g,
                expenditure, trend_weight_lbs, scale_weight_lbs, fat_percent, steps,
                fiber_g, sodium_mg, sugars_g, caffeine_mg, cholesterol_mg,
                potassium_mg, iron_mg, vitamin_d_mcg, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            daily_rows,
        )
        conn.executemany(
            "INSERT INTO mf_micronutrients (date, data_json, updated_at) VALUES (?,?,?)",
            micro_rows,
        )
        conn.executemany(
            """INSERT OR IGNORE INTO mf_food_log (
                date, time, food_name, serving_size, serving_qty, serving_weight_g,
                calories, protein_g, fat_g, carbs_g, fiber_g, sodium_mg, sugars_g
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            food_rows,
        )
        conn.executemany(
            """INSERT INTO mf_body_metrics (
                date, chest_in, waist_in, hips_in, neck_in, shoulders_in,
                visual_body_fat, data_json, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?)""",
            body_rows,
        )
        conn.commit()

    counts["mf_daily"] = len(daily_rows)
    counts["mf_micronutrients"] = len(micro_rows)
    counts["mf_food_log"] = len(food_rows)
    counts["mf_body_metrics"] = len(body_rows)
    db.log_import("macrofactor", str(metrics_path), sum(v for v in counts.values() if isinstance(v, int)))
    return counts


def rebuild_apple_health_duckdb(force: bool = False) -> dict[str, str | bool]:
    export_xml = find_apple_health_export()
    if not export_xml:
        searched = ", ".join(str(r) for r in _apple_health_search_roots())
        raise FileNotFoundError(
            f"No Apple Health export found. Drop export.xml or a .zip containing it into "
            f"{INBOX_APPLE_HEALTH_DIR} (also searched: {searched})"
        )

    export_mtime = export_xml.stat().st_mtime
    duckdb_mtime = DUCKDB_PATH.stat().st_mtime if DUCKDB_PATH.exists() else 0
    if not force and DUCKDB_PATH.exists() and duckdb_mtime >= export_mtime:
        return {
            "rebuilt": False,
            "export_file": str(export_xml),
            "duckdb_file": str(DUCKDB_PATH),
            "message": "DuckDB is already up to date with the latest export",
        }

    if DUCKDB_PATH.exists():
        DUCKDB_PATH.unlink()

    if not APPLE_HEALTH_MCP_DIR.exists():
        raise FileNotFoundError(f"Apple Health MCP server not found: {APPLE_HEALTH_MCP_DIR}")

    env = os.environ.copy()
    env["RAW_XML_PATH"] = str(export_xml.resolve())
    env["DUCKDB_FILENAME"] = str(DUCKDB_PATH.resolve())

    uv = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
    cmd = [uv, "run", "scripts/duckdb_importer.py"]
    result = subprocess.run(
        cmd,
        cwd=APPLE_HEALTH_MCP_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=7200,
    )
    if result.returncode != 0:
        tail = (result.stderr or result.stdout or "Unknown error")[-2000:]
        raise RuntimeError(f"Apple Health DuckDB import failed:\n{tail}")

    if not DUCKDB_PATH.exists():
        raise RuntimeError("DuckDB import finished but database file was not created")

    return {
        "rebuilt": True,
        "export_file": str(export_xml),
        "duckdb_file": str(DUCKDB_PATH),
        "message": "Apple Health export imported into DuckDB",
    }


def import_apple_health(db: HealthDB) -> dict[str, int | str]:
    if not DUCKDB_PATH.exists():
        raise FileNotFoundError(
            f"Apple Health DuckDB not found at {DUCKDB_PATH}. "
            f"Import Apple Health from the sidebar first."
        )

    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)

    daily_df = con.sql("""
        WITH dates AS (
            SELECT DISTINCT CAST(startDate AS DATE) AS d FROM records
            UNION
            SELECT DISTINCT CAST(startDate AS DATE) FROM workouts
        ),
        steps AS (
            SELECT CAST(startDate AS DATE) d, SUM(value) v
            FROM records WHERE type = 'HKQuantityTypeIdentifierStepCount'
            GROUP BY 1
        ),
        active AS (
            SELECT CAST(startDate AS DATE) d, SUM(value) v
            FROM records WHERE type = 'HKQuantityTypeIdentifierActiveEnergyBurned'
            GROUP BY 1
        ),
        basal AS (
            SELECT CAST(startDate AS DATE) d, SUM(value) v
            FROM records WHERE type = 'HKQuantityTypeIdentifierBasalEnergyBurned'
            GROUP BY 1
        ),
        exercise AS (
            SELECT CAST(startDate AS DATE) d, SUM(value) v
            FROM records WHERE type = 'HKQuantityTypeIdentifierAppleExerciseTime'
            GROUP BY 1
        ),
        hr AS (
            SELECT CAST(startDate AS DATE) d, AVG(value) v
            FROM records WHERE type = 'HKQuantityTypeIdentifierHeartRate'
            GROUP BY 1
        ),
        rhr AS (
            SELECT CAST(startDate AS DATE) d, AVG(value) v
            FROM records WHERE type = 'HKQuantityTypeIdentifierRestingHeartRate'
            GROUP BY 1
        ),
        mass AS (
            SELECT CAST(startDate AS DATE) d, AVG(value) v
            FROM records WHERE type = 'HKQuantityTypeIdentifierBodyMass'
            GROUP BY 1
        ),
        bf AS (
            SELECT CAST(startDate AS DATE) d, AVG(value) v
            FROM records WHERE type = 'HKQuantityTypeIdentifierBodyFatPercentage'
            GROUP BY 1
        ),
        diet_cal AS (
            SELECT CAST(startDate AS DATE) d, SUM(value) v
            FROM records WHERE type = 'HKQuantityTypeIdentifierDietaryEnergyConsumed'
            GROUP BY 1
        ),
        diet_prot AS (
            SELECT CAST(startDate AS DATE) d, SUM(value) v
            FROM records WHERE type = 'HKQuantityTypeIdentifierDietaryProtein'
            GROUP BY 1
        ),
        wo AS (
            SELECT CAST(startDate AS DATE) d,
                   COUNT(*) cnt,
                   SUM(duration) / 60.0 dur_min
            FROM workouts GROUP BY 1
        )
        SELECT
            CAST(dates.d AS VARCHAR) AS date,
            steps.v AS steps,
            active.v AS active_energy_kcal,
            basal.v AS basal_energy_kcal,
            exercise.v AS exercise_minutes,
            hr.v AS avg_heart_rate,
            rhr.v AS resting_heart_rate,
            mass.v AS body_mass_lbs,
            bf.v AS body_fat_percent,
            wo.cnt AS workout_count,
            wo.dur_min AS workout_duration_min,
            diet_cal.v AS dietary_calories,
            diet_prot.v AS dietary_protein_g
        FROM dates
        LEFT JOIN steps ON dates.d = steps.d
        LEFT JOIN active ON dates.d = active.d
        LEFT JOIN basal ON dates.d = basal.d
        LEFT JOIN exercise ON dates.d = exercise.d
        LEFT JOIN hr ON dates.d = hr.d
        LEFT JOIN rhr ON dates.d = rhr.d
        LEFT JOIN mass ON dates.d = mass.d
        LEFT JOIN bf ON dates.d = bf.d
        LEFT JOIN wo ON dates.d = wo.d
        LEFT JOIN diet_cal ON dates.d = diet_cal.d
        LEFT JOIN diet_prot ON dates.d = diet_prot.d
        ORDER BY dates.d
    """).df()

    workouts_df = con.sql("""
        SELECT
            type AS workout_type,
            CAST(startDate AS VARCHAR) AS start_at,
            CAST(endDate AS VARCHAR) AS end_at,
            duration / 60.0 AS duration_min,
            sourceName AS source_name
        FROM workouts
        ORDER BY startDate
    """).df()
    con.close()

    daily_rows = [
        (
            row["date"],
            _int(row["steps"]),
            _num(row["active_energy_kcal"]),
            _num(row["basal_energy_kcal"]),
            _num(row["exercise_minutes"]),
            _num(row["avg_heart_rate"]),
            _num(row["resting_heart_rate"]),
            _num(row["body_mass_lbs"]),
            _num(row["body_fat_percent"]),
            _int(row["workout_count"]),
            _num(row["workout_duration_min"]),
            _num(row["dietary_calories"]),
            _num(row["dietary_protein_g"]),
            NOW(),
        )
        for _, row in daily_df.iterrows()
    ]

    workout_rows = [
        (
            row["workout_type"],
            row["start_at"],
            row["end_at"],
            _num(row["duration_min"]),
            row["source_name"],
        )
        for _, row in workouts_df.iterrows()
    ]

    with db.connect() as conn:
        conn.execute("DELETE FROM ah_daily")
        conn.execute("DELETE FROM ah_workouts")
        conn.executemany(
            """INSERT INTO ah_daily (
                date, steps, active_energy_kcal, basal_energy_kcal, exercise_minutes,
                avg_heart_rate, resting_heart_rate, body_mass_lbs, body_fat_percent,
                workout_count, workout_duration_min, dietary_calories, dietary_protein_g,
                updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            daily_rows,
        )
        conn.executemany(
            """INSERT OR IGNORE INTO ah_workouts (
                workout_type, start_at, end_at, duration_min, source_name
            ) VALUES (?,?,?,?,?)""",
            workout_rows,
        )
        conn.commit()

    counts: dict[str, int | str] = {
        "ah_daily": len(daily_rows),
        "ah_workouts": len(workout_rows),
        "duckdb_file": str(DUCKDB_PATH),
    }
    db.log_import("apple_health", str(DUCKDB_PATH), sum(v for v in counts.values() if isinstance(v, int)))
    return counts


def import_apple_health_full(db: HealthDB, force_duckdb: bool = True) -> dict:
    duckdb_result = rebuild_apple_health_duckdb(force=force_duckdb)
    sqlite_result = import_apple_health(db)
    return {"duckdb": duckdb_result, "sqlite": sqlite_result}


def build_database(db_path: Path | None = None) -> dict:
    db = HealthDB(db_path or HealthDB().path)
    db.init_schema()
    mf = import_macrofactor(db)
    duckdb_result = rebuild_apple_health_duckdb(force=False)
    ah = import_apple_health(db)
    fitbod = import_fitbod(db) if find_fitbod_export() else None
    return {"macrofactor": mf, "duckdb": duckdb_result, "apple_health": ah, "fitbod": fitbod}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Build Health Checkup database")
    parser.add_argument("--db", type=Path, default=None)
    args = parser.parse_args()
    result = build_database(args.db)
    print(json.dumps(result, indent=2, default=str))