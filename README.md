# Health Checkup

A local analytics dashboard that combines **MacroFactor** nutrition data with **Apple Health** activity, heart rate, and sleep data. It imports exports from both sources into a unified SQLite database and serves an interactive web UI with charts, correlations, and automated insights.

## What it does

- **Nutrition & body composition** — trend weight, body fat, calorie intake vs expenditure, macros, protein/fiber, top logged foods, and correlation sliders
- **Heart rate analysis** — daily min/max/avg, hourly patterns, resting HR, period comparisons, and insights (queries Apple Health DuckDB directly for full detail)
- **Sleep analysis** — nightly sleep by stage (Deep, REM, Core), goal tracking, period comparisons, and insights
- **Sidebar imports** — drop new exports into `Inbox/` and import with one click

Data is stored locally. Nothing is sent to external services.

## Project structure

```
Health Checkup/
├── Inbox/
│   ├── MacroFactor/          # Drop MacroFactor .xlsx exports here
│   └── AppleHealth/          # Drop export.xml or export .zip here
├── src/
│   ├── dashboard_server.py   # FastAPI server (start here)
│   ├── import_data.py        # Import pipeline (Inbox → databases)
│   ├── dashboard_queries.py  # Analytics queries
│   └── db.py                 # SQLite schema and paths
├── dashboard/
│   ├── index.html            # Dashboard UI
│   ├── app.js                # Charts and API client
│   └── styles.css
├── data/
│   ├── health.db             # Unified SQLite database (MacroFactor + AH aggregates)
│   └── staging/              # Extracted Apple Health XML (if imported from zip)
├── apple-health-mcp-server/
│   └── applehealth.duckdb    # Full Apple Health record store (~11M+ records)
├── requirements.txt
└── heart-rate-week.html      # Standalone heart-rate visual (reference)
```

## Requirements

- Python 3.10+
- [uv](https://github.com/astral-sh/uv) (for Apple Health DuckDB import only — used by `apple-health-mcp-server`)

Install Python dependencies:

```bash
cd "/Users/curtfleenor/Projects/Health Checkup"
pip3 install -r requirements.txt
```

## Quick start

```bash
cd src
python3 dashboard_server.py --open
```

Opens **http://127.0.0.1:8775** in your browser.

### Server options

| Flag | Default | Description |
|------|---------|-------------|
| `--host` | `127.0.0.1` | Bind address |
| `--port` | `8775` | Port (8775 avoids conflict with other local apps on 8765) |
| `--open` | off | Open browser on startup |
| `--rebuild` | off | Rebuild `health.db` from Inbox sources before serving |

Examples:

```bash
python3 dashboard_server.py                    # start only
python3 dashboard_server.py --open             # start and open browser
python3 dashboard_server.py --rebuild --open    # rebuild DB, then start
python3 dashboard_server.py --port 8780          # alternate port
```

Leave the terminal running while using the dashboard. Stop with `Ctrl+C`.

## Importing data

### 1. Drop exports into Inbox

| Source | Folder | Files |
|--------|--------|-------|
| MacroFactor | `Inbox/MacroFactor/` | `MacroFactor-Metrics-*.xlsx`, `MacroFactor-FoodLog-*.xlsx` |
| Apple Health | `Inbox/AppleHealth/` | `export.xml`, or a `.zip` containing it (unzipped export folder also works) |

The importer picks the **newest file by modification time**. If Inbox is empty, it falls back to legacy locations: `MacroFactor/` and `apple_health_export/`.

### 2. Import from the dashboard sidebar

- **Import MacroFactor** — loads latest `.xlsx` files into `data/health.db`
- **Import Apple Health** — rebuilds `applehealth.duckdb` from the latest export, then syncs daily aggregates into `health.db` (typically **2–5 minutes** for a full export)
- **Rebuild database** — runs both imports; Apple Health DuckDB is only rebuilt if the export is newer than the existing database

The sidebar shows which files were detected for each source.

### 3. Import from the command line

```bash
cd src
python3 import_data.py              # full rebuild from Inbox
python3 import_data.py --db ../data/health.db
```

## Data pipeline

```
MacroFactor .xlsx  ──►  health.db (SQLite)
                              │
                              ├── mf_daily, mf_food_log, mf_body_metrics, …
                              └── daily_unified view (joined with Apple Health)

Apple Health export.xml  ──►  applehealth.duckdb (DuckDB, via uv importer)
                                      │
                                      ├── records, workouts (full granularity)
                                      └── aggregated into health.db (ah_daily, ah_workouts)

Heart & sleep analysis sections query DuckDB directly for min/max, hourly, and stage detail.
```

## Dashboard sections

### Nutrition & Body Composition

- Stat cards: trend weight, body fat, avg calories/protein, expenditure, steps
- Charts: weight & body fat, macro split, calories vs expenditure, protein & fiber, activity overlay, heart rate overview
- Correlations (slider indicators with info popups), top logged foods, automated insights
- Time range: **30d / 90d / 180d** (top-right)

### Heart Rate Analysis

- Daily BPM with min–max band, hourly pattern, period comparison, resting HR trend
- Daily breakdown table and heart-specific insights
- Capped at 90 days for chart readability

### Sleep Analysis

- Nightly sleep by stage (Deep / REM / Core), 8h goal line, stage mix donut
- Nightly breakdown with bed→wake times and sleep insights
- Sleep attributed to **wake day** (the morning you get up)

## API endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/summary` | Data ranges, latest metrics, inbox file status |
| GET | `/api/timeseries?days=` | Unified daily series + correlations |
| GET | `/api/macros?days=` | Macro breakdown |
| GET | `/api/body?days=` | Weight & body fat series |
| GET | `/api/activity?days=` | Steps, exercise, HR aggregates |
| GET | `/api/heart?days=` | Detailed heart analysis (DuckDB) |
| GET | `/api/sleep?days=` | Detailed sleep analysis (DuckDB) |
| GET | `/api/insights?days=` | Nutrition/body insights |
| GET | `/api/foods` | Top logged foods |
| GET | `/api/inbox` | Detected Inbox export files |
| POST | `/api/import/macrofactor` | Import MacroFactor only |
| POST | `/api/import/apple-health` | Import Apple Health (XML → DuckDB → SQLite) |
| POST | `/api/rebuild` | Full rebuild from Inbox |

## Apple Health MCP server

The `apple-health-mcp-server/` folder contains a DuckDB-based MCP server used to build `applehealth.duckdb` from `export.xml`. It can also be configured for Grok/Cursor MCP access. The dashboard import uses its `duckdb_importer.py` under the hood.

Manual DuckDB rebuild (if needed outside the dashboard):

```bash
cd apple-health-mcp-server
RAW_XML_PATH="/path/to/export.xml" \
DUCKDB_FILENAME="/path/to/applehealth.duckdb" \
uv run scripts/duckdb_importer.py
```

## Current state (Jul 2026)

- **MacroFactor**: ~1,146 days of metrics and food log data
- **Apple Health**: export through **Jun 29, 2026**; DuckDB holds full record-level data (heart rate, sleep stages, workouts, steps, etc.)
- **Inbox workflow**: active — drop new exports into `Inbox/MacroFactor/` and `Inbox/AppleHealth/`
- **Dashboard**: single-page app on port **8775** with sidebar import controls
- **Standalone**: `heart-rate-week.html` — self-contained Chart.js week view (reference prototype for the heart section)

## Troubleshooting

| Issue | Fix |
|-------|-----|
| Dashboard won't load | Run `python3 dashboard_server.py --rebuild` from `src/` |
| Port in use | Use `--port 8780` or kill the process on 8775: `lsof -ti:8775 \| xargs kill` |
| No MacroFactor data | Ensure `.xlsx` files are in `Inbox/MacroFactor/` and click **Import MacroFactor** |
| No Apple Health data | Drop `export.xml` into `Inbox/AppleHealth/` and click **Import Apple Health** (wait several minutes) |
| Apple Health import fails | Confirm `uv` is installed (`~/.local/bin/uv`) and `apple-health-mcp-server/` is present |
| Heart/sleep sections hidden | No data in DuckDB for that type — re-import Apple Health |
| Stale charts after import | Hard-refresh the browser (dashboard sends no-cache headers) |

## License

Private personal health project. Data stays on your machine.