# STATUS
Goal: Bangkok CCTV image analysis pipeline (2110403 DSDE) studying rain, Traffic DNA, rain vulnerability, tidal flow, spatial sync, and camera health across 100 cameras.
Check: `uv run pytest`
Updated: 2026-12-03

## Next
Just done: Migrated the full pipeline onto a `pyducklake` Medallion Lakehouse (`src/cctv/lake.py`, `src/cctv/pipeline.py`, branch `ducklake-pipeline`) with 4 namespaces (`bronze`/`silver`/`gold`/`meta`), 41 ACID tables, 3 Gold SQL views, snapshot-based lineage, time-travel CLI, DuckLake-backed Streamlit dashboard + charts, and 36 passing tests. Verified end-to-end across all 18 stages on all 61,319 raw images (~63 s) with 100% identical audited metrics.
1. Fill in team member names on Slide 1 (`slides.html` / `build_pptx.py`), merge PRs (`ducklake-pipeline` / `insights-and-slides`), and record the presentation video.
Blocked: none

## Rules
- Keep external API responses cached in `data/raw/external/` so the pipeline runs offline; report only statistically tested CCTV insights (no raw API averages or synthetic speed constants).
- Production YOLO detector settings are `yolo11l.pt` at `imgsz=640`, `conf=0.05` (`data/interim/l640/`).
- Exclude blank (`contrast < 10`) and watermark-frozen (`center_mad < 1`) frames via `cctv.audit` before running `cctv.rain`.
- Repo root is two levels up (`/Users/thumma/coding/grader`); push cleanly to `origin` via `git subtree split --prefix="DSDE/Final Project" HEAD`.

## Map
- `src/cctv/lake.py`: PyDuckLake Medallion catalog store (`bronze`/`silver`/`gold`/`meta`), ACID multi-table transactions, Gold SQL views, lineage ledger, and `cctv.lake` CLI (`status`/`history`/`query`/`timetravel`).
- `src/cctv/pipeline.py`: 18-step PyDuckLake Medallion DAG (`cameras` -> `labels` -> `inventory` -> `audit` -> `detect` -> `weather` -> `osm` -> `daylight` -> `longdo` -> `rain` -> `dna` -> `shocks` -> `insights` -> `longdo_val` -> `mart` -> `views` -> `export` -> `charts`).
- `src/cctv/longdo.py`: Playwright scraper for Longdo Traffic interactive SPA & 2026 event/index archive + CCTV cross-validation & shock-incident matching.
- `src/cctv/audit.py`: Frame quality cleanser (`--stage frames`) and spatial-temporal shock detector (`--stage shocks`).
- `src/cctv/dna.py`: Zoom-invariant Traffic DNA clustering, structure permutation test, and external OSM validation.
- `src/cctv/insights.py`: Rain vulnerability bootstrap DiD, co-located tidal asymmetry, and Mantel spatial sync.
- `src/cctv/dashboard.py`: 8-tab Streamlit BI dashboard (reads directly from `PyDuckLake gold` locally, falls back to `data/processed/` on Streamlit Cloud).
- `reports/slides/`: 23-slide deck (`slides.html`, `slides.pdf`, `slides.pptx`, `build_pptx.py`, `make_figures.py`).
