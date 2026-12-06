# STATUS
Goal: Bangkok CCTV image analysis pipeline (2110403 DSDE) studying rain, Traffic DNA, rain vulnerability, tidal flow, spatial sync, and camera health across 100 cameras.
Check: `uv run pytest`
Updated: 2026-12-06

## Next
Just done: Added Slide 14 explaining the 4-step Traffic DNA methodology (`build_dna_features`, `model_selection`, `structure_permutation_test`, held-out OSM validation) to the 24-slide 5-part deck (`slides.html`, `build_pptx.py`, `slides.pptx`, `slides.pdf`, `PRESENTATION_SCOPE.md`), added live dashboard & team table to `README.md`, and committed & pushed to `origin/ducklake-pipeline` with `Co-authored-by` trailers for teammates.
1. Open a Pull Request on GitHub to merge `ducklake-pipeline` into the default branch (`dsde-cctv-pipeline`) so GitHub counts co-authored contributions on the repository's Contributors page and profiles; optionally have each teammate edit their name in `README.md` directly on GitHub for an individual commit in *Insights → Contributors*.
2. Fill in the 5 member names on Slides 1 & 3, record the 15-minute presentation video, and submit on Discord `#project-showroom` + myCourseVille.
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
- `reports/slides/`: 23-slide 5-part deck (`slides.html`, `slides.pdf`, `slides.pptx` with speaker notes, `PRESENTATION_SCOPE.md`, `build_pptx.py`, `make_figures.py`).
