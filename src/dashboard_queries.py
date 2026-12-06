"""Analytics queries for the Health Checkup dashboard."""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta

import duckdb

from db import DUCKDB_PATH, HealthDB, PROJECT_ROOT
from import_data import get_inbox_status

SLEEP_TYPE = "HKCategoryTypeIdentifierSleepAnalysis"
SLEEP_STAGED = (
    "HKCategoryValueSleepAnalysisAsleepCore",
    "HKCategoryValueSleepAnalysisAsleepDeep",
    "HKCategoryValueSleepAnalysisAsleepREM",
)
SLEEP_LEGACY = (
    "HKCategoryValueSleepAnalysisAsleep",
    "HKCategoryValueSleepAnalysisAsleepUnspecified",
)
SLEEP_ASLEEP = SLEEP_STAGED + SLEEP_LEGACY
HRV_TYPE = "HKQuantityTypeIdentifierHeartRateVariabilitySDNN"


def _rows_to_dicts(rows) -> list[dict]:
    return [dict(r) for r in rows]


def _correlation(xs: list[float], ys: list[float]) -> float | None:
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(pairs) < 5:
        return None
    n = len(pairs)
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    num = sum((p[0] - mx) * (p[1] - my) for p in pairs)
    den_x = math.sqrt(sum((p[0] - mx) ** 2 for p in pairs))
    den_y = math.sqrt(sum((p[1] - my) ** 2 for p in pairs))
    if den_x == 0 or den_y == 0:
        return None
    return round(num / (den_x * den_y), 3)


class DashboardQueries:
    def __init__(self, db: HealthDB):
        self.db = db

    def get_summary(self) -> dict:
        with self.db.connect() as conn:
            mf = conn.execute(
                "SELECT MIN(date) AS min_d, MAX(date) AS max_d, COUNT(*) AS n FROM mf_daily"
            ).fetchone()
            ah = conn.execute(
                "SELECT MIN(date) AS min_d, MAX(date) AS max_d, COUNT(*) AS n FROM ah_daily"
            ).fetchone()
            food = conn.execute("SELECT COUNT(*) FROM mf_food_log").fetchone()[0]
            workouts = conn.execute("SELECT COUNT(*) FROM ah_workouts").fetchone()[0]
            fb = conn.execute("SELECT COUNT(DISTINCT session_at) FROM fb_sets").fetchone()[0]
            fb_range = conn.execute(
                "SELECT MIN(date), MAX(date) FROM fb_sets"
            ).fetchone()
            latest = conn.execute(
                """
                SELECT date, calories, protein_g, trend_weight_lbs, mf_fat_percent,
                       mf_expenditure AS expenditure, mf_steps, ah_steps
                FROM daily_unified
                WHERE trend_weight_lbs IS NOT NULL
                ORDER BY date DESC LIMIT 1
                """
            ).fetchone()
            week_ago = conn.execute(
                """
                SELECT trend_weight_lbs, mf_fat_percent FROM daily_unified
                WHERE date <= date((SELECT MAX(date) FROM mf_daily), '-7 day')
                  AND trend_weight_lbs IS NOT NULL
                ORDER BY date DESC LIMIT 1
                """
            ).fetchone()

        weight_delta = None
        fat_delta = None
        if latest and week_ago:
            if latest["trend_weight_lbs"] and week_ago["trend_weight_lbs"]:
                weight_delta = round(latest["trend_weight_lbs"] - week_ago["trend_weight_lbs"], 2)
            if latest["mf_fat_percent"] and week_ago["mf_fat_percent"]:
                fat_delta = round(latest["mf_fat_percent"] - week_ago["mf_fat_percent"], 1)

        return {
            "project_root": str(PROJECT_ROOT),
            "macrofactor_range": {"start": mf["min_d"], "end": mf["max_d"], "days": mf["n"]},
            "apple_health_range": {"start": ah["min_d"], "end": ah["max_d"], "days": ah["n"]},
            "food_log_entries": food,
            "workout_count": workouts,
            "fitbod_sessions": fb,
            "fitbod_range": {
                "start": fb_range[0],
                "end": fb_range[1],
                "sessions": fb,
            } if fb_range[0] else None,
            "latest": dict(latest) if latest else None,
            "weight_delta_7d": weight_delta,
            "fat_delta_7d": fat_delta,
            "last_import": self.db.last_import(),
            "inbox": get_inbox_status(),
        }

    def get_timeseries(self, days: int = 90) -> dict:
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM daily_unified
                WHERE date >= date((SELECT MAX(date) FROM mf_daily), ?)
                  AND calories IS NOT NULL
                ORDER BY date
                """,
                (f"-{days} day",),
            ).fetchall()
        data = _rows_to_dicts(rows)
        return {
            "days": days,
            "series": data,
            "correlations": self._compute_correlations(data),
        }

    def _compute_correlations(self, data: list[dict]) -> dict:
        def col(name):
            return [r.get(name) for r in data]

        return {
            "protein_vs_weight": _correlation(col("protein_g"), col("trend_weight_lbs")),
            "calorie_balance_vs_weight": _correlation(col("calorie_balance"), col("trend_weight_lbs")),
            "steps_vs_expenditure": _correlation(
                [r.get("ah_steps") or r.get("mf_steps") for r in data],
                col("mf_expenditure"),
            ),
            "protein_vs_fat_percent": _correlation(col("protein_g"), col("mf_fat_percent")),
            "fiber_vs_fat_percent": _correlation(col("fiber_g"), col("mf_fat_percent")),
            "resting_hr_vs_calories": _correlation(col("resting_heart_rate"), col("calories")),
        }

    def get_macro_breakdown(self, days: int = 30) -> dict:
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT
                    ROUND(AVG(calories), 0) AS avg_calories,
                    ROUND(AVG(protein_g), 1) AS avg_protein,
                    ROUND(AVG(fat_g), 1) AS avg_fat,
                    ROUND(AVG(carbs_g), 1) AS avg_carbs,
                    ROUND(AVG(fiber_g), 1) AS avg_fiber,
                    ROUND(AVG(sodium_mg), 0) AS avg_sodium,
                    ROUND(AVG(sugars_g), 1) AS avg_sugars,
                    ROUND(AVG(protein_g) * 4.0 / NULLIF(AVG(calories), 0) * 100, 1) AS protein_pct,
                    ROUND(AVG(fat_g) * 9.0 / NULLIF(AVG(calories), 0) * 100, 1) AS fat_pct,
                    ROUND(AVG(carbs_g) * 4.0 / NULLIF(AVG(calories), 0) * 100, 1) AS carbs_pct
                FROM daily_unified
                WHERE date >= date((SELECT MAX(date) FROM mf_daily), ?)
                  AND calories > 500
                """,
                (f"-{days} day",),
            ).fetchone()
        return dict(row) if row else {}

    def get_top_foods(self, limit: int = 15) -> list[dict]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT food_name,
                       COUNT(*) AS log_count,
                       SUM(calories) AS total_calories,
                       ROUND(AVG(protein_g), 1) AS avg_protein,
                       ROUND(SUM(protein_g), 1) AS total_protein
                FROM mf_food_log
                WHERE date >= date((SELECT MAX(date) FROM mf_food_log), '-30 day')
                GROUP BY food_name
                ORDER BY log_count DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return _rows_to_dicts(rows)

    def get_body_composition(self, days: int = 180) -> dict:
        with self.db.connect() as conn:
            weight = conn.execute(
                """
                SELECT date, trend_weight_lbs, scale_weight_lbs, mf_fat_percent
                FROM daily_unified
                WHERE date >= date((SELECT MAX(date) FROM mf_daily), ?)
                  AND trend_weight_lbs IS NOT NULL
                ORDER BY date
                """,
                (f"-{days} day",),
            ).fetchall()
            measurements = conn.execute(
                "SELECT * FROM mf_body_metrics ORDER BY date"
            ).fetchall()
        w = _rows_to_dicts(weight)
        start = w[0] if w else None
        end = w[-1] if w else None
        change = None
        if start and end:
            change = {
                "weight_lbs": round(end["trend_weight_lbs"] - start["trend_weight_lbs"], 2),
                "fat_percent": round((end["mf_fat_percent"] or 0) - (start["mf_fat_percent"] or 0), 1)
                if end.get("mf_fat_percent") and start.get("mf_fat_percent")
                else None,
            }
        return {
            "weight_series": w,
            "measurements": _rows_to_dicts(measurements),
            "period_change": change,
        }

    def get_activity_overlay(self, days: int = 30) -> list[dict]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT date,
                       COALESCE(ah_steps, mf_steps) AS steps,
                       active_energy_kcal,
                       exercise_minutes,
                       workout_count,
                       avg_heart_rate,
                       resting_heart_rate,
                       mf_expenditure,
                       calories
                FROM daily_unified
                WHERE date >= date((SELECT MAX(date) FROM mf_daily), ?)
                ORDER BY date
                """,
                (f"-{days} day",),
            ).fetchall()
        return _rows_to_dicts(rows)

    def get_insights(self, days: int = 30) -> list[dict]:
        ts = self.get_timeseries(days)
        macro = self.get_macro_breakdown(days)
        body = self.get_body_composition(days)
        corr = ts["correlations"]
        insights: list[dict] = []

        if body.get("period_change"):
            ch = body["period_change"]
            if ch.get("weight_lbs") is not None:
                direction = "down" if ch["weight_lbs"] < 0 else "up"
                insights.append({
                    "type": "body",
                    "title": f"Trend weight {direction} {abs(ch['weight_lbs'])} lbs",
                    "detail": f"Over the last {days} days, MacroFactor trend weight moved from {body['weight_series'][0]['trend_weight_lbs']:.1f} to {body['weight_series'][-1]['trend_weight_lbs']:.1f} lbs.",
                })
            if ch.get("fat_percent") is not None:
                insights.append({
                    "type": "body",
                    "title": f"Body fat {'down' if ch['fat_percent'] < 0 else 'up'} {abs(ch['fat_percent'])}%",
                    "detail": "Scale body fat percentage change over the selected window.",
                })

        if macro:
            insights.append({
                "type": "nutrition",
                "title": f"Avg intake: {macro['avg_calories']:.0f} kcal · {macro['avg_protein']:.0f}g protein",
                "detail": f"Macro split ~{macro['protein_pct']}% protein, {macro['fat_pct']}% fat, {macro['carbs_pct']}% carbs. Fiber avg {macro['avg_fiber']}g.",
            })

        if corr.get("protein_vs_fat_percent") is not None:
            r = corr["protein_vs_fat_percent"]
            if r < -0.3:
                insights.append({
                    "type": "correlation",
                    "title": "Higher protein aligns with lower body fat",
                    "detail": f"Protein intake vs body fat % correlation: {r} over {days} days.",
                })

        if corr.get("calorie_balance_vs_weight") is not None:
            r = corr["calorie_balance_vs_weight"]
            insights.append({
                "type": "correlation",
                "title": "Calorie balance tracks weight trend",
                "detail": f"Calories minus expenditure vs trend weight correlation: {r}.",
            })

        if corr.get("steps_vs_expenditure") is not None and corr["steps_vs_expenditure"] > 0.3:
            insights.append({
                "type": "activity",
                "title": "More steps, higher expenditure",
                "detail": f"Steps vs MacroFactor expenditure correlation: {corr['steps_vs_expenditure']}.",
            })

        return insights

    def get_heart_analysis(self, days: int = 30) -> dict:
        if not DUCKDB_PATH.exists():
            return {"error": "Apple Health DuckDB not found", "days": days}

        con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
        try:
            max_row = con.sql("""
                SELECT MAX(CAST(startDate AS DATE)) AS max_d
                FROM records
                WHERE type = 'HKQuantityTypeIdentifierHeartRate'
            """).fetchone()
            if not max_row or max_row[0] is None:
                return {"error": "No heart rate data found", "days": days}

            period_end = max_row[0]
            period_start = period_end - timedelta(days=days - 1)
            prior_end = period_start - timedelta(days=1)
            prior_start = prior_end - timedelta(days=days - 1)

            def _period_stats(start, end) -> dict:
                row = con.sql(
                    """
                    SELECT ROUND(AVG(value), 1), ROUND(MIN(value), 1), ROUND(MAX(value), 1),
                           ROUND(median(value), 1), COUNT(*)
                    FROM records
                    WHERE type = 'HKQuantityTypeIdentifierHeartRate'
                      AND CAST(startDate AS DATE) BETWEEN ? AND ?
                    """,
                    params=[start, end],
                ).fetchone()
                if not row or row[4] == 0:
                    return {"avg_bpm": None, "min_bpm": None, "max_bpm": None,
                            "median_bpm": None, "readings": 0}
                return {
                    "avg_bpm": row[0], "min_bpm": row[1], "max_bpm": row[2],
                    "median_bpm": row[3], "readings": row[4],
                }

            period_stats = _period_stats(period_start, period_end)
            prior_stats = _period_stats(prior_start, prior_end)

            daily_rows = con.sql(
                """
                SELECT CAST(startDate AS DATE) AS day,
                       ROUND(AVG(value), 1) AS avg_bpm,
                       ROUND(MIN(value), 1) AS min_bpm,
                       ROUND(MAX(value), 1) AS max_bpm,
                       COUNT(*) AS readings
                FROM records
                WHERE type = 'HKQuantityTypeIdentifierHeartRate'
                  AND CAST(startDate AS DATE) BETWEEN ? AND ?
                GROUP BY 1 ORDER BY 1
                """,
                params=[period_start, period_end],
            ).fetchall()

            hourly_rows = con.sql(
                """
                SELECT EXTRACT(HOUR FROM startDate)::INTEGER AS hour,
                       ROUND(AVG(value), 1) AS avg_bpm,
                       COUNT(*) AS readings
                FROM records
                WHERE type = 'HKQuantityTypeIdentifierHeartRate'
                  AND CAST(startDate AS DATE) BETWEEN ? AND ?
                GROUP BY 1 ORDER BY 1
                """,
                params=[period_start, period_end],
            ).fetchall()

            resting_rows = con.sql(
                """
                SELECT CAST(startDate AS DATE) AS day,
                       ROUND(AVG(value), 1) AS avg_resting
                FROM records
                WHERE type = 'HKQuantityTypeIdentifierRestingHeartRate'
                  AND CAST(startDate AS DATE) BETWEEN ? AND ?
                GROUP BY 1 ORDER BY 1
                """,
                params=[period_start, period_end],
            ).fetchall()

            hrv_period_rows = con.sql(
                """
                SELECT CAST(startDate AS DATE) AS day,
                       ROUND(AVG(value), 1) AS avg_hrv_ms,
                       ROUND(MIN(value), 1) AS min_hrv_ms,
                       ROUND(MAX(value), 1) AS max_hrv_ms,
                       COUNT(*) AS readings
                FROM records
                WHERE type = ?
                  AND CAST(startDate AS DATE) BETWEEN ? AND ?
                GROUP BY 1 ORDER BY 1
                """,
                params=[HRV_TYPE, period_start, period_end],
            ).fetchall()

            hrv_prior_rows = con.sql(
                """
                SELECT CAST(startDate AS DATE) AS day,
                       ROUND(AVG(value), 1) AS avg_hrv_ms,
                       ROUND(MIN(value), 1) AS min_hrv_ms,
                       ROUND(MAX(value), 1) AS max_hrv_ms,
                       COUNT(*) AS readings
                FROM records
                WHERE type = ?
                  AND CAST(startDate AS DATE) BETWEEN ? AND ?
                GROUP BY 1 ORDER BY 1
                """,
                params=[HRV_TYPE, prior_start, prior_end],
            ).fetchall()
        finally:
            con.close()

        daily = [
            {"day": str(r[0]), "avg_bpm": r[1], "min_bpm": r[2],
             "max_bpm": r[3], "readings": r[4]}
            for r in daily_rows
        ]
        hourly = [
            {"hour": r[0], "avg_bpm": r[1], "readings": r[2]}
            for r in hourly_rows
        ]
        resting = [
            {"day": str(r[0]), "avg_resting": r[1]}
            for r in resting_rows
        ]
        hrv_daily = [
            {"day": str(r[0]), "avg_hrv_ms": r[1], "min_hrv_ms": r[2],
             "max_hrv_ms": r[3], "readings": r[4]}
            for r in hrv_period_rows
        ]
        hrv_prior_daily = [
            {"day": str(r[0]), "avg_hrv_ms": r[1], "min_hrv_ms": r[2],
             "max_hrv_ms": r[3], "readings": r[4]}
            for r in hrv_prior_rows
        ]
        hrv_stats = self._hrv_period_stats(hrv_daily)
        hrv_prior_stats = self._hrv_period_stats(hrv_prior_daily)

        return {
            "days": days,
            "period_start": str(period_start),
            "period_end": str(period_end),
            "prior_start": str(prior_start),
            "prior_end": str(prior_end),
            "period_stats": period_stats,
            "daily": daily,
            "hourly": hourly,
            "resting": resting,
            "hrv_daily": hrv_daily,
            "hrv_stats": hrv_stats,
            "wow": [
                {"period": "this_period", **period_stats},
                {"period": "prior_period", **prior_stats},
            ],
            "hrv_wow": [
                {"period": "this_period", **hrv_stats},
                {"period": "prior_period", **hrv_prior_stats},
            ],
            "insights": self._generate_heart_insights(
                daily, hourly, resting, period_stats, prior_stats,
                hrv_daily, hrv_stats, hrv_prior_stats,
            ),
        }

    def _hrv_period_stats(self, hrv_daily: list[dict]) -> dict:
        if not hrv_daily:
            return {
                "avg_hrv_ms": None, "min_hrv_ms": None, "max_hrv_ms": None,
                "days_tracked": 0, "readings": 0,
            }
        return {
            "avg_hrv_ms": round(
                sum(d["avg_hrv_ms"] for d in hrv_daily) / len(hrv_daily), 1,
            ),
            "min_hrv_ms": min(d["min_hrv_ms"] for d in hrv_daily),
            "max_hrv_ms": max(d["max_hrv_ms"] for d in hrv_daily),
            "days_tracked": len(hrv_daily),
            "readings": sum(d["readings"] for d in hrv_daily),
        }

    def _generate_heart_insights(
        self,
        daily: list[dict],
        hourly: list[dict],
        resting: list[dict],
        period_stats: dict,
        prior_stats: dict,
        hrv_daily: list[dict] | None = None,
        hrv_stats: dict | None = None,
        hrv_prior_stats: dict | None = None,
    ) -> list[dict]:
        insights: list[dict] = []

        if resting:
            vals = [r["avg_resting"] for r in resting if r["avg_resting"] is not None]
            if vals:
                lo, hi = min(vals), max(vals)
                drift = hi - lo
                if drift <= 3:
                    insights.append({
                        "type": "calm",
                        "title": f"Resting HR held steady at {lo:.0f}–{hi:.0f} bpm",
                        "detail": "No concerning baseline drift across the period.",
                    })
                else:
                    insights.append({
                        "type": "heart",
                        "title": f"Resting HR ranged {lo:.0f}–{hi:.0f} bpm",
                        "detail": f"Spread of {drift:.1f} bpm — watch for illness, stress, or recovery changes.",
                    })

        full_days = [d for d in daily if d["readings"] >= 200]
        if full_days:
            peak_day = max(full_days, key=lambda d: d["avg_bpm"])
            insights.append({
                "type": "heart",
                "title": f"Highest daily avg: {peak_day['avg_bpm']} bpm",
                "detail": f"{peak_day['day']} had the highest average with {peak_day['readings']:,} readings.",
            })

        if period_stats.get("max_bpm"):
            spike_days = sorted(daily, key=lambda d: d["max_bpm"], reverse=True)[:2]
            if spike_days and spike_days[0]["max_bpm"] >= 120:
                dates = " and ".join(d["day"] for d in spike_days[:2])
                insights.append({
                    "type": "heart",
                    "title": f"Peak spikes hit {spike_days[0]['max_bpm']:.0f} bpm",
                    "detail": f"Max readings on {dates} — likely exercise, not resting elevation.",
                })

        if hourly:
            active_hours = sorted(
                [h for h in hourly if h["readings"] >= 50],
                key=lambda h: h["avg_bpm"],
                reverse=True,
            )[:2]
            if active_hours:
                def _fmt_hour(h: int) -> str:
                    ampm = "PM" if h >= 12 else "AM"
                    hr = h % 12 or 12
                    return f"{hr} {ampm}"

                peaks = ", ".join(f"{_fmt_hour(h['hour'])} ({h['avg_bpm']} bpm)" for h in active_hours)
                insights.append({
                    "type": "heart",
                    "title": "Most active heart-rate windows",
                    "detail": f"Peak hourly averages: {peaks}.",
                })

        partial = [d for d in daily if d["readings"] < 200]
        if partial:
            insights.append({
                "type": "calm",
                "title": f"{len(partial)} day(s) with sparse readings",
                "detail": "Days under 200 readings may be incomplete monitoring — excluded from peak-day trends.",
            })

        if period_stats.get("avg_bpm") and prior_stats.get("avg_bpm"):
            delta = round(period_stats["avg_bpm"] - prior_stats["avg_bpm"], 1)
            direction = "up" if delta > 0 else "down" if delta < 0 else "unchanged"
            if abs(delta) >= 1:
                insights.append({
                    "type": "heart" if delta > 0 else "calm",
                    "title": f"Period avg {direction} {abs(delta)} bpm vs prior",
                    "detail": f"This period: {period_stats['avg_bpm']} bpm · Prior: {prior_stats['avg_bpm']} bpm.",
                })

        if hrv_daily and hrv_stats and hrv_stats.get("avg_hrv_ms"):
            insights.append({
                "type": "calm",
                "title": f"HRV averaging {hrv_stats['avg_hrv_ms']} ms (SDNN)",
                "detail": (
                    f"{hrv_stats['days_tracked']} day(s) tracked · "
                    f"range {hrv_stats['min_hrv_ms']}–{hrv_stats['max_hrv_ms']} ms daily means."
                ),
            })

            best = max(hrv_daily, key=lambda d: d["avg_hrv_ms"])
            worst = min(hrv_daily, key=lambda d: d["avg_hrv_ms"])
            insights.append({
                "type": "calm" if best["avg_hrv_ms"] - worst["avg_hrv_ms"] >= 10 else "heart",
                "title": f"Best HRV day: {best['avg_hrv_ms']} ms on {best['day']}",
                "detail": f"Lowest daily mean: {worst['avg_hrv_ms']} ms on {worst['day']}.",
            })

            sparse_hrv = [d for d in hrv_daily if d["readings"] < 3]
            if sparse_hrv:
                insights.append({
                    "type": "calm",
                    "title": f"{len(sparse_hrv)} HRV day(s) with sparse readings",
                    "detail": "Fewer than 3 SDNN samples — daily means may be less reliable.",
                })

            if hrv_prior_stats and hrv_prior_stats.get("avg_hrv_ms"):
                delta = round(hrv_stats["avg_hrv_ms"] - hrv_prior_stats["avg_hrv_ms"], 1)
                if abs(delta) >= 3:
                    direction = "up" if delta > 0 else "down"
                    insights.append({
                        "type": "calm" if delta > 0 else "heart",
                        "title": f"HRV {direction} {abs(delta)} ms vs prior period",
                        "detail": (
                            f"This period: {hrv_stats['avg_hrv_ms']} ms · "
                            f"Prior: {hrv_prior_stats['avg_hrv_ms']} ms (mean of daily means)."
                        ),
                    })

        return insights

    def get_sleep_analysis(self, days: int = 30) -> dict:
        if not DUCKDB_PATH.exists():
            return {"error": "Apple Health DuckDB not found", "days": days}

        con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
        try:
            asleep_vals = ", ".join(f"'{s}'" for s in SLEEP_ASLEEP)
            max_row = con.sql(f"""
                SELECT MAX(CAST(endDate AS DATE)) AS max_d
                FROM records
                WHERE type = '{SLEEP_TYPE}'
                  AND textValue IN ({asleep_vals})
            """).fetchone()
            if not max_row or max_row[0] is None:
                return {"error": "No sleep data found", "days": days}

            period_end = max_row[0]
            period_start = period_end - timedelta(days=days - 1)
            prior_end = period_start - timedelta(days=1)
            prior_start = prior_end - timedelta(days=days - 1)

            goal_row = con.sql("""
                SELECT value FROM records
                WHERE type = 'HKDataTypeSleepDurationGoal'
                ORDER BY startDate DESC LIMIT 1
            """).fetchone()
            sleep_goal_hrs = float(goal_row[0]) if goal_row else 8.0

            daily_rows = self._query_sleep_daily(con, period_start, period_end)
            prior_rows = self._query_sleep_daily(con, prior_start, prior_end)
        finally:
            con.close()

        daily = self._format_sleep_daily(daily_rows)
        period_stats = self._sleep_period_stats(daily, sleep_goal_hrs)
        prior_stats = self._sleep_period_stats(
            self._format_sleep_daily(prior_rows), sleep_goal_hrs,
        )

        stage_totals = {
            "deep_min": sum(d["deep_min"] for d in daily),
            "rem_min": sum(d["rem_min"] for d in daily),
            "core_min": sum(d["core_min"] for d in daily),
            "awake_min": sum(d["awake_min"] for d in daily),
        }

        return {
            "days": days,
            "period_start": str(period_start),
            "period_end": str(period_end),
            "prior_start": str(prior_start),
            "prior_end": str(prior_end),
            "sleep_goal_hrs": sleep_goal_hrs,
            "period_stats": period_stats,
            "daily": daily,
            "stage_totals": stage_totals,
            "wow": [
                {"period": "this_period", **period_stats},
                {"period": "prior_period", **prior_stats},
            ],
            "insights": self._generate_sleep_insights(
                daily, period_stats, prior_stats, sleep_goal_hrs,
            ),
        }

    def _query_sleep_daily(self, con, start, end) -> list:
        legacy = ", ".join(f"'{s}'" for s in SLEEP_LEGACY)
        asleep = ", ".join(f"'{s}'" for s in SLEEP_ASLEEP)
        return con.sql(f"""
            WITH seg AS (
                SELECT CAST(endDate AS DATE) AS wake_day,
                       textValue,
                       startDate,
                       endDate,
                       EXTRACT(EPOCH FROM (endDate - startDate)) / 60.0 AS mins
                FROM records
                WHERE type = '{SLEEP_TYPE}'
                  AND CAST(endDate AS DATE) BETWEEN ? AND ?
            ),
            daily AS (
                SELECT wake_day,
                       SUM(CASE WHEN textValue = 'HKCategoryValueSleepAnalysisAsleepDeep'
                           THEN mins ELSE 0 END) AS deep_min,
                       SUM(CASE WHEN textValue = 'HKCategoryValueSleepAnalysisAsleepREM'
                           THEN mins ELSE 0 END) AS rem_min,
                       SUM(CASE WHEN textValue = 'HKCategoryValueSleepAnalysisAsleepCore'
                           THEN mins ELSE 0 END) AS core_min,
                       SUM(CASE WHEN textValue IN ({legacy})
                           THEN mins ELSE 0 END) AS legacy_min,
                       SUM(CASE WHEN textValue = 'HKCategoryValueSleepAnalysisAwake'
                           THEN mins ELSE 0 END) AS awake_min,
                       SUM(CASE WHEN textValue = 'HKCategoryValueSleepAnalysisInBed'
                           THEN mins ELSE 0 END) AS in_bed_min,
                       MIN(CASE WHEN textValue IN ({asleep})
                           THEN startDate END) AS bedtime,
                       MAX(CASE WHEN textValue IN ({asleep})
                           THEN endDate END) AS wake_time
                FROM seg
                GROUP BY wake_day
            )
            SELECT wake_day, deep_min, rem_min, core_min, legacy_min, awake_min, in_bed_min,
                   bedtime, wake_time,
                   CASE WHEN (deep_min + rem_min + core_min) > 0
                        THEN deep_min + rem_min + core_min
                        ELSE legacy_min END AS asleep_min
            FROM daily
            WHERE CASE WHEN (deep_min + rem_min + core_min) > 0
                         THEN deep_min + rem_min + core_min
                         ELSE legacy_min END > 0
            ORDER BY wake_day
        """, params=[start, end]).fetchall()

    def _format_sleep_daily(self, rows: list) -> list[dict]:
        result = []
        for r in rows:
            bedtime = r[7].strftime("%H:%M") if r[7] else None
            wake_time = r[8].strftime("%H:%M") if r[8] else None
            asleep = round(r[9], 1)
            deep = round(r[1], 1)
            rem = round(r[2], 1)
            core = round(r[3], 1)
            result.append({
                "day": str(r[0]),
                "asleep_min": asleep,
                "asleep_hrs": round(asleep / 60, 2),
                "deep_min": deep,
                "rem_min": rem,
                "core_min": core,
                "awake_min": round(r[5], 1),
                "in_bed_min": round(r[6], 1),
                "bedtime": bedtime,
                "wake_time": wake_time,
                "deep_pct": round(deep / asleep * 100, 1) if asleep else 0,
            })
        return result

    def _sleep_period_stats(self, daily: list[dict], goal_hrs: float) -> dict:
        if not daily:
            return {
                "avg_asleep_min": None, "avg_asleep_hrs": None,
                "avg_deep_min": None, "avg_rem_min": None, "avg_core_min": None,
                "avg_awake_min": None, "deep_pct": None,
                "nights": 0, "nights_goal_met": 0,
            }
        n = len(daily)
        avg_asleep = sum(d["asleep_min"] for d in daily) / n
        avg_deep = sum(d["deep_min"] for d in daily) / n
        avg_rem = sum(d["rem_min"] for d in daily) / n
        avg_core = sum(d["core_min"] for d in daily) / n
        avg_awake = sum(d["awake_min"] for d in daily) / n
        goal_min = goal_hrs * 60
        return {
            "avg_asleep_min": round(avg_asleep, 1),
            "avg_asleep_hrs": round(avg_asleep / 60, 2),
            "avg_deep_min": round(avg_deep, 1),
            "avg_rem_min": round(avg_rem, 1),
            "avg_core_min": round(avg_core, 1),
            "avg_awake_min": round(avg_awake, 1),
            "deep_pct": round(avg_deep / avg_asleep * 100, 1) if avg_asleep else None,
            "nights": n,
            "nights_goal_met": sum(1 for d in daily if d["asleep_min"] >= goal_min),
        }

    def _generate_sleep_insights(
        self,
        daily: list[dict],
        period_stats: dict,
        prior_stats: dict,
        goal_hrs: float,
    ) -> list[dict]:
        insights: list[dict] = []
        if not daily:
            return insights

        avg_hrs = period_stats.get("avg_asleep_hrs")
        if avg_hrs is not None:
            delta_goal = avg_hrs - goal_hrs
            if abs(delta_goal) < 0.25:
                insights.append({
                    "type": "calm",
                    "title": f"Averaging {avg_hrs:.1f}h — right on your {goal_hrs:.0f}h goal",
                    "detail": f"{period_stats['nights_goal_met']} of {period_stats['nights']} nights met the goal.",
                })
            elif delta_goal < 0:
                insights.append({
                    "type": "sleep",
                    "title": f"Sleep averaging {abs(delta_goal):.1f}h below goal",
                    "detail": f"Period avg {avg_hrs:.1f}h vs {goal_hrs:.0f}h target · {period_stats['nights_goal_met']} nights on goal.",
                })
            else:
                insights.append({
                    "type": "calm",
                    "title": f"Sleep averaging {delta_goal:.1f}h above goal",
                    "detail": f"Period avg {avg_hrs:.1f}h · {period_stats['nights_goal_met']} of {period_stats['nights']} nights met target.",
                })

        deep_pct = period_stats.get("deep_pct")
        if deep_pct is not None and period_stats.get("avg_deep_min", 0) > 0:
            if deep_pct >= 15:
                insights.append({
                    "type": "calm",
                    "title": f"Deep sleep at {deep_pct:.0f}% of total",
                    "detail": f"Avg {period_stats['avg_deep_min']:.0f} min/night — within a healthy range.",
                })
            else:
                insights.append({
                    "type": "sleep",
                    "title": f"Deep sleep at {deep_pct:.0f}% — below typical range",
                    "detail": f"Avg {period_stats['avg_deep_min']:.0f} min/night · aim for ~15–20% deep sleep.",
                })

        best = max(daily, key=lambda d: d["asleep_min"])
        worst = min(daily, key=lambda d: d["asleep_min"])
        insights.append({
            "type": "sleep",
            "title": f"Longest night: {best['asleep_hrs']:.1f}h on {best['day']}",
            "detail": f"Shortest tracked night: {worst['asleep_hrs']:.1f}h on {worst['day']}.",
        })

        short = [d for d in daily if d["asleep_min"] < 360]
        if short:
            insights.append({
                "type": "sleep",
                "title": f"{len(short)} night(s) under 6 hours",
                "detail": "Short sleep nights may affect recovery and next-day expenditure.",
            })

        if period_stats.get("avg_asleep_min") and prior_stats.get("avg_asleep_min"):
            delta = round(period_stats["avg_asleep_min"] - prior_stats["avg_asleep_min"], 0)
            if abs(delta) >= 15:
                direction = "more" if delta > 0 else "less"
                insights.append({
                    "type": "calm" if delta > 0 else "sleep",
                    "title": f"Sleeping {abs(delta / 60):.1f}h {direction} than prior period",
                    "detail": f"This period: {period_stats['avg_asleep_hrs']:.1f}h avg · Prior: {prior_stats['avg_asleep_hrs']:.1f}h avg.",
                })

        restless = max(daily, key=lambda d: d["awake_min"])
        if restless["awake_min"] >= 30:
            insights.append({
                "type": "sleep",
                "title": f"Most restless night: {restless['awake_min']:.0f} min awake",
                "detail": f"{restless['day']} had the highest awake time during sleep.",
            })

        return insights

    def get_workout_analysis(self, days: int = 90) -> dict:
        with self.db.connect() as conn:
            max_row = conn.execute("SELECT MAX(date) FROM fb_sets").fetchone()
            if not max_row or not max_row[0]:
                return {"error": "No FitBod workout data found", "days": days}

            period_end = datetime.strptime(max_row[0], "%Y-%m-%d").date()
            period_start = period_end - timedelta(days=days - 1)
            prior_end = period_start - timedelta(days=1)
            prior_start = prior_end - timedelta(days=days - 1)

            def _sessions(start, end) -> list[dict]:
                rows = conn.execute(
                    """
                    SELECT session_at, date,
                           MAX(is_cardio) AS is_cardio,
                           COUNT(*) AS set_count,
                           COUNT(DISTINCT exercise) AS exercise_count,
                           SUM(CASE WHEN is_warmup = 0 THEN volume_kg ELSE 0 END) AS volume_kg,
                           MAX(CASE WHEN is_cardio = 1 THEN duration_s ELSE 0 END) AS duration_s,
                           MAX(CASE WHEN is_cardio = 1 THEN distance_m ELSE 0 END) AS distance_m
                    FROM fb_sets
                    WHERE date BETWEEN ? AND ?
                    GROUP BY session_at
                    ORDER BY session_at
                    """,
                    (str(start), str(end)),
                ).fetchall()
                return [
                    {
                        "session_at": r[0],
                        "day": r[1],
                        "is_cardio": bool(r[2]),
                        "set_count": r[3],
                        "exercise_count": r[4],
                        "volume_kg": round(r[5] or 0, 1),
                        "volume_lbs": round((r[5] or 0) * 2.20462, 0),
                        "duration_min": round((r[6] or 0) / 60, 1),
                        "distance_km": round((r[7] or 0) / 1000, 2),
                    }
                    for r in rows
                ]

            def _period_stats(sessions: list[dict]) -> dict:
                if not sessions:
                    return {
                        "sessions": 0, "workout_days": 0, "strength_sessions": 0,
                        "cardio_sessions": 0, "total_volume_lbs": 0, "total_distance_km": 0,
                        "avg_sets": 0, "sessions_per_week": 0,
                    }
                days_set = {s["day"] for s in sessions}
                strength = [s for s in sessions if not s["is_cardio"]]
                cardio = [s for s in sessions if s["is_cardio"]]
                span = max(1, (datetime.strptime(sessions[-1]["day"], "%Y-%m-%d")
                               - datetime.strptime(sessions[0]["day"], "%Y-%m-%d")).days + 1)
                weeks = max(1, span / 7)
                return {
                    "sessions": len(sessions),
                    "workout_days": len(days_set),
                    "strength_sessions": len(strength),
                    "cardio_sessions": len(cardio),
                    "total_volume_lbs": round(sum(s["volume_lbs"] for s in strength), 0),
                    "total_distance_km": round(sum(s["distance_km"] for s in cardio), 1),
                    "avg_sets": round(sum(s["set_count"] for s in sessions) / len(sessions), 1),
                    "sessions_per_week": round(len(sessions) / weeks, 1),
                }

            sessions = _sessions(period_start, period_end)
            prior_sessions = _sessions(prior_start, prior_end)
            period_stats = _period_stats(sessions)
            prior_stats = _period_stats(prior_sessions)

            daily_rows = conn.execute(
                """
                SELECT date,
                       COUNT(DISTINCT session_at) AS sessions,
                       SUM(CASE WHEN is_warmup = 0 AND is_cardio = 0 THEN volume_kg ELSE 0 END) AS volume_kg,
                       SUM(CASE WHEN is_cardio = 1 THEN distance_m ELSE 0 END) AS distance_m
                FROM fb_sets
                WHERE date BETWEEN ? AND ?
                GROUP BY date ORDER BY date
                """,
                (str(period_start), str(period_end)),
            ).fetchall()

            top_rows = conn.execute(
                """
                SELECT exercise,
                       COUNT(*) AS set_count,
                       SUM(CASE WHEN is_warmup = 0 THEN volume_kg ELSE 0 END) AS volume_kg
                FROM fb_sets
                WHERE date BETWEEN ? AND ? AND is_warmup = 0 AND is_cardio = 0
                GROUP BY exercise
                ORDER BY set_count DESC
                LIMIT 12
                """,
                (str(period_start), str(period_end)),
            ).fetchall()

        daily = [
            {
                "day": r[0],
                "sessions": r[1],
                "volume_lbs": round((r[2] or 0) * 2.20462, 0),
                "distance_km": round((r[3] or 0) / 1000, 2),
            }
            for r in daily_rows
        ]
        top_exercises = [
            {
                "exercise": r[0],
                "set_count": r[1],
                "volume_lbs": round((r[2] or 0) * 2.20462, 0),
            }
            for r in top_rows
        ]

        return {
            "days": days,
            "period_start": str(period_start),
            "period_end": str(period_end),
            "prior_start": str(prior_start),
            "prior_end": str(prior_end),
            "period_stats": period_stats,
            "daily": daily,
            "sessions": list(reversed(sessions)),
            "top_exercises": top_exercises,
            "wow": [
                {"period": "this_period", **period_stats},
                {"period": "prior_period", **prior_stats},
            ],
            "insights": self._generate_workout_insights(
                sessions, period_stats, prior_stats, top_exercises,
            ),
        }

    def _generate_workout_insights(
        self,
        sessions: list[dict],
        period_stats: dict,
        prior_stats: dict,
        top_exercises: list[dict],
    ) -> list[dict]:
        insights: list[dict] = []
        if not sessions:
            return insights

        insights.append({
            "type": "workout",
            "title": f"{period_stats['sessions']} sessions across {period_stats['workout_days']} days",
            "detail": (
                f"{period_stats['strength_sessions']} strength · "
                f"{period_stats['cardio_sessions']} cardio · "
                f"~{period_stats['sessions_per_week']}/week"
            ),
        })

        if top_exercises:
            top = top_exercises[0]
            insights.append({
                "type": "workout",
                "title": f"Most logged: {top['exercise']}",
                "detail": f"{top['set_count']} sets · {top['volume_lbs']:,.0f} lbs total volume in period.",
            })

        if period_stats["total_volume_lbs"] > 0:
            insights.append({
                "type": "calm",
                "title": f"{period_stats['total_volume_lbs']:,.0f} lbs total strength volume",
                "detail": f"Avg {period_stats['avg_sets']:.0f} sets per session.",
            })

        if period_stats["total_distance_km"] > 0:
            longest = max((s for s in sessions if s["is_cardio"]), key=lambda s: s["distance_km"])
            insights.append({
                "type": "workout",
                "title": f"{period_stats['total_distance_km']:.0f} km cardio distance",
                "detail": f"Longest session: {longest['distance_km']:.1f} km on {longest['day']}.",
            })

        if prior_stats["sessions"] and period_stats["sessions"]:
            delta = period_stats["sessions"] - prior_stats["sessions"]
            if abs(delta) >= 2:
                direction = "more" if delta > 0 else "fewer"
                insights.append({
                    "type": "calm" if delta > 0 else "workout",
                    "title": f"{abs(delta)} {direction} sessions than prior period",
                    "detail": (
                        f"This period: {period_stats['sessions']} · "
                        f"Prior: {prior_stats['sessions']}."
                    ),
                })

        heavy = max((s for s in sessions if not s["is_cardio"]), key=lambda s: s["volume_lbs"], default=None)
        if heavy and heavy["volume_lbs"] > 0:
            insights.append({
                "type": "workout",
                "title": f"Heaviest session: {heavy['volume_lbs']:,.0f} lbs on {heavy['day']}",
                "detail": f"{heavy['exercise_count']} exercises · {heavy['set_count']} sets.",
            })

        return insights