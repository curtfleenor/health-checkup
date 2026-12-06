"""SQLite database for MacroFactor and Apple Health data."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "health.db"
DUCKDB_PATH = PROJECT_ROOT / "apple-health-mcp-server" / "applehealth.duckdb"
INBOX_DIR = PROJECT_ROOT / "Inbox"
INBOX_MACROFACTOR_DIR = INBOX_DIR / "MacroFactor"
INBOX_APPLE_HEALTH_DIR = INBOX_DIR / "AppleHealth"
INBOX_FITBOD_DIR = INBOX_DIR / "FitBod"
MACROFACTOR_DIR = PROJECT_ROOT / "MacroFactor"
LEGACY_APPLE_HEALTH_DIR = PROJECT_ROOT / "apple_health_export"
APPLE_HEALTH_MCP_DIR = PROJECT_ROOT / "apple-health-mcp-server"
STAGING_DIR = PROJECT_ROOT / "data" / "staging"

SCHEMA = """
CREATE TABLE IF NOT EXISTS import_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    file_path TEXT,
    rows_imported INTEGER NOT NULL DEFAULT 0,
    imported_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mf_daily (
    date TEXT PRIMARY KEY,
    calories INTEGER,
    protein_g REAL,
    fat_g REAL,
    carbs_g REAL,
    target_calories INTEGER,
    target_protein_g REAL,
    target_fat_g REAL,
    target_carbs_g REAL,
    expenditure INTEGER,
    trend_weight_lbs REAL,
    scale_weight_lbs REAL,
    fat_percent REAL,
    steps INTEGER,
    fiber_g REAL,
    sodium_mg REAL,
    sugars_g REAL,
    caffeine_mg REAL,
    cholesterol_mg REAL,
    potassium_mg REAL,
    iron_mg REAL,
    vitamin_d_mcg REAL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mf_micronutrients (
    date TEXT PRIMARY KEY,
    data_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mf_food_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    time TEXT,
    food_name TEXT NOT NULL,
    serving_size TEXT,
    serving_qty REAL,
    serving_weight_g REAL,
    calories INTEGER,
    protein_g REAL,
    fat_g REAL,
    carbs_g REAL,
    fiber_g REAL,
    sodium_mg REAL,
    sugars_g REAL,
    UNIQUE(date, time, food_name, serving_qty, calories)
);

CREATE TABLE IF NOT EXISTS mf_body_metrics (
    date TEXT PRIMARY KEY,
    chest_in REAL,
    waist_in REAL,
    hips_in REAL,
    neck_in REAL,
    shoulders_in REAL,
    visual_body_fat REAL,
    data_json TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ah_daily (
    date TEXT PRIMARY KEY,
    steps INTEGER,
    active_energy_kcal REAL,
    basal_energy_kcal REAL,
    exercise_minutes REAL,
    avg_heart_rate REAL,
    resting_heart_rate REAL,
    body_mass_lbs REAL,
    body_fat_percent REAL,
    workout_count INTEGER,
    workout_duration_min REAL,
    dietary_calories REAL,
    dietary_protein_g REAL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ah_workouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workout_type TEXT NOT NULL,
    start_at TEXT NOT NULL,
    end_at TEXT,
    duration_min REAL,
    source_name TEXT,
    UNIQUE(workout_type, start_at, duration_min)
);

CREATE TABLE IF NOT EXISTS fb_sets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_at TEXT NOT NULL,
    date TEXT NOT NULL,
    exercise TEXT NOT NULL,
    reps INTEGER,
    weight_kg REAL,
    duration_s REAL,
    distance_m REAL,
    incline REAL,
    resistance REAL,
    is_warmup INTEGER NOT NULL DEFAULT 0,
    note TEXT,
    multiplier REAL,
    volume_kg REAL,
    is_cardio INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_mf_food_log_date ON mf_food_log(date);
CREATE INDEX IF NOT EXISTS idx_ah_workouts_start ON ah_workouts(start_at);
CREATE INDEX IF NOT EXISTS idx_fb_sets_date ON fb_sets(date);
CREATE INDEX IF NOT EXISTS idx_fb_sets_session ON fb_sets(session_at);
"""

DAILY_UNIFIED_VIEW = """
CREATE VIEW daily_unified AS
SELECT
    m.date,
    m.calories,
    m.protein_g,
    m.fat_g,
    m.carbs_g,
    m.target_calories,
    m.expenditure AS mf_expenditure,
    m.trend_weight_lbs,
    m.scale_weight_lbs,
    m.fat_percent AS mf_fat_percent,
    m.steps AS mf_steps,
    m.fiber_g,
    m.sodium_mg,
    m.sugars_g,
    m.caffeine_mg,
    a.steps AS ah_steps,
    a.active_energy_kcal,
    a.basal_energy_kcal,
    a.exercise_minutes,
    a.avg_heart_rate,
    a.resting_heart_rate,
    a.body_mass_lbs AS ah_body_mass_lbs,
    a.body_fat_percent AS ah_body_fat_percent,
    a.workout_count,
    a.workout_duration_min,
    CASE
        WHEN m.expenditure IS NOT NULL AND m.calories IS NOT NULL
        THEN m.calories - m.expenditure
        ELSE NULL
    END AS calorie_balance
FROM mf_daily m
LEFT JOIN ah_daily a ON m.date = a.date;
"""


class HealthDB:
    def __init__(self, path: Path | str = DEFAULT_DB_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            conn.execute("DROP VIEW IF EXISTS daily_unified")
            conn.executescript(DAILY_UNIFIED_VIEW)
            conn.commit()

    def log_import(self, source: str, file_path: str | None, rows: int) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO import_runs (source, file_path, rows_imported, imported_at) VALUES (?, ?, ?, ?)",
                (source, file_path, rows, now),
            )
            conn.commit()

    def last_import(self, source: str | None = None) -> dict | None:
        with self.connect() as conn:
            if source:
                row = conn.execute(
                    "SELECT * FROM import_runs WHERE source = ? ORDER BY id DESC LIMIT 1",
                    (source,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM import_runs ORDER BY id DESC LIMIT 1"
                ).fetchone()
        return dict(row) if row else None