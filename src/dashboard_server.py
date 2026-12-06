#!/usr/bin/env python3
"""Health Checkup analytics dashboard server."""

from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

SRC_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SRC_DIR.parent
DASHBOARD_DIR = PROJECT_ROOT / "dashboard"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from dashboard_queries import DashboardQueries
from db import DEFAULT_DB_PATH, HealthDB
from import_data import (
    build_database,
    get_inbox_status,
    import_apple_health,
    import_apple_health_full,
    import_fitbod,
    import_macrofactor,
)

class NoCacheMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        page_paths = {"/", "/nutrition", "/heart", "/sleep", "/workouts"}
        if request.url.path in page_paths or request.url.path.startswith(("/api/", "/static/")):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
        return response


app = FastAPI(title="Health Checkup Dashboard", version="1.0.0")
app.add_middleware(NoCacheMiddleware)
db = HealthDB(DEFAULT_DB_PATH)
queries = DashboardQueries(db)
_import_lock = threading.Lock()


@app.get("/api/summary")
def api_summary() -> dict:
    return queries.get_summary()


@app.get("/api/timeseries")
def api_timeseries(days: int = Query(90, ge=14, le=730)) -> dict:
    return queries.get_timeseries(days)


@app.get("/api/macros")
def api_macros(days: int = Query(30, ge=7, le=365)) -> dict:
    return queries.get_macro_breakdown(days)


@app.get("/api/foods")
def api_foods(limit: int = Query(15, ge=5, le=50)) -> list:
    return queries.get_top_foods(limit)


@app.get("/api/body")
def api_body(days: int = Query(180, ge=30, le=730)) -> dict:
    return queries.get_body_composition(days)


@app.get("/api/activity")
def api_activity(days: int = Query(30, ge=7, le=365)) -> list:
    return queries.get_activity_overlay(days)


@app.get("/api/insights")
def api_insights(days: int = Query(30, ge=14, le=180)) -> list:
    return queries.get_insights(days)


@app.get("/api/heart")
def api_heart(days: int = Query(30, ge=7, le=180)) -> dict:
    return queries.get_heart_analysis(days)


@app.get("/api/sleep")
def api_sleep(days: int = Query(30, ge=7, le=180)) -> dict:
    return queries.get_sleep_analysis(days)


@app.get("/api/workouts")
def api_workouts(days: int = Query(90, ge=14, le=365)) -> dict:
    return queries.get_workout_analysis(days)


@app.get("/api/inbox")
def api_inbox() -> dict:
    return get_inbox_status()


@app.post("/api/import/macrofactor")
def api_import_macrofactor() -> dict:
    if not _import_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Import already in progress")
    try:
        db.init_schema()
        result = import_macrofactor(db)
        return {"ok": True, "result": result}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    finally:
        _import_lock.release()


@app.post("/api/import/fitbod")
def api_import_fitbod() -> dict:
    if not _import_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Import already in progress")
    try:
        db.init_schema()
        result = import_fitbod(db)
        return {"ok": True, "result": result}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    finally:
        _import_lock.release()


@app.post("/api/import/apple-health")
def api_import_apple_health() -> dict:
    if not _import_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Import already in progress")
    try:
        db.init_schema()
        result = import_apple_health_full(db, force_duckdb=True)
        return {"ok": True, "result": result}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    finally:
        _import_lock.release()


@app.post("/api/rebuild")
def api_rebuild() -> dict:
    if not _import_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Import already in progress")
    try:
        result = build_database(db.path)
        return {"ok": True, "result": result}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    finally:
        _import_lock.release()


@app.get("/")
def index() -> FileResponse:
    return FileResponse(DASHBOARD_DIR / "index.html")


@app.get("/nutrition")
def nutrition_page() -> FileResponse:
    return FileResponse(DASHBOARD_DIR / "nutrition.html")


@app.get("/heart")
def heart_page() -> FileResponse:
    return FileResponse(DASHBOARD_DIR / "heart.html")


@app.get("/sleep")
def sleep_page() -> FileResponse:
    return FileResponse(DASHBOARD_DIR / "sleep.html")


@app.get("/workouts")
def workouts_page() -> FileResponse:
    return FileResponse(DASHBOARD_DIR / "workouts.html")


app.mount("/static", StaticFiles(directory=DASHBOARD_DIR), name="static")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8775)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()

    db.init_schema()
    if args.rebuild or not DEFAULT_DB_PATH.exists():
        build_database(db.path)

    if args.open:
        threading.Timer(1.0, lambda: webbrowser.open(f"http://{args.host}:{args.port}")).start()

    import uvicorn
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()