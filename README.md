# Bangkok CCTV Image Analysis

2110403 DSDE project pipeline. Images go in `data/raw/cctv_images/<camera_id>/` (not tracked by git).
Commands below pass `--raw data/raw/cctv_images` where they read images.

## Setup

```bash
uv sync
```

## Steps

1. **Inventory** – one row per image: camera, timestamp, readability, brightness, sharpness, frozen-frame flag.

   ```bash
   uv run python -m cctv.inventory --raw data/raw/cctv_images
   ```

   Writes `data/interim/images.parquet` and `data/interim/camera_summary.csv` (date range and
   sampling interval per camera). Timestamps come from the filename, then EXIF. Images with
   neither are kept with an empty timestamp and `ts_source = none`.

2. **Detection** – YOLO vehicle counts per image.

   ```bash
   uv run python -m cctv.detect --raw data/raw/cctv_images --device mps --limit 200   # trial run
   uv run python -m cctv.detect --raw data/raw/cctv_images --device mps               # everything; resumes
   ```

   Writes `data/interim/image_counts.parquet` (counts per class, share of frame covered) and
   `data/interim/detections.parquet` (one row per box). About 10 images/s on an Apple GPU.

3. **Detector error (golden set)** – 5 people count vehicles by hand in 1,000 frames; compare with the model.

   ```bash
   uv run python -m cctv.labelset                                   # 1,000 frames: 12 strata x 75 + 100 model-zero
   uv run python -m cctv.assign --people alice,bob,carol,dave,erin \
       --url https://cctv-label.<your-tailnet>.ts.net               # 240 frames each, prints personal links
   uv run python -m cctv.evaluate                                   # after labelling (see below)
   ```

   Each person gets 200 frames of their own plus 40 from the next person, so 200 frames are
   counted twice: that measures human-vs-human disagreement. The page never shows model boxes.
   Pickups count as cars by hand; YOLO often calls them trucks, so the evaluation also compares
   cars + trucks together (`four_wheel`). `data/labels/tokens.csv` holds the secret keys and is
   never committed; re-running `assign` keeps existing keys so sent links stay valid.

## Team labelling on the homelab

The server is standard-library Python running in a stock `python:3.13-alpine` container, with a
Tailscale sidecar that publishes it via Funnel. Friends open their link; nothing to install.

1. **Tailscale admin console**: enable HTTPS certificates (DNS page) and make sure the policy
   grants the `funnel` node attribute (the default policy does). Create a reusable auth key.
2. **Copy the bundle** to the Docker host (the Proxmox VM/LXC that Portainer manages):
   ```bash
   rsync -av deploy/build/ <user>@<docker-host>:/opt/cctv-label/
   ```
3. **Portainer** → Stacks → Add stack → Web editor: paste `deploy/docker-compose.yml`, add the
   environment variable `TS_AUTHKEY=<key>`, deploy. The app is at
   `https://cctv-label.<your-tailnet>.ts.net` (the first request may take a few seconds while
   the certificate is issued).
4. **Send links** printed by `assign`, one per person. Watch progress at `/admin?key=<admin key>`.
5. **Collect**: download the CSV from the admin page and run
   `uv run python -m cctv.evaluate --export <file>`, or copy
   `/opt/cctv-label/data/labels/labels_*.csv` into `data/labels/` and run it without `--export`.
   Commit the label files so the team has them.

Local test without Docker: `python3 deploy/build/app/label_server.py --data deploy/build/data`.

## Rain analysis and report

```bash
uv run python -m cctv.rain --counts data/interim/l640/image_counts.parquet --out data/processed/l640
uv run python -m cctv.charts      # writes reports/figures/*.png
```

The write-up is [`reports/report.md`](reports/report.md).

## Extra data sources

| Source | How | Module | Output |
|---|---|---|---|
| Open-Meteo archive | REST API | `cctv.weather` | hourly rain per camera |
| OpenStreetMap | Overpass API (QL queries) | `cctv.osm` | road class, lanes, speed limit, bridge, traffic signals (100 m / 500 m), schools / hospitals / malls / rail stations / bus stops within 500 m |
| sunrise-sunset.org | REST API | `cctv.daylight` | sunrise, sunset, civil twilight per day → day / twilight / night per snapshot |
| Longdo Traffic | Playwright SPA + archive | `cctv.longdo` | study-week road incidents, live SPA events, 5-min Bangkok Traffic Index, 2026 annual accident density |

Raw API responses are cached in `data/raw/external/` (committed), so these steps re-run offline.

## Whole pipeline (PyDuckLake Medallion Lakehouse)

All 18 stages run against an ACID-versioned [`pyducklake`](https://github.com/jghoman/pyducklake) catalog (`data/lake/catalog.duckdb` + Parquet files in `data/lake/files/`), organized into Medallion layers (`bronze` → `silver` → `gold` + `meta.pipeline_runs` lineage):

```bash
uv run python -m cctv.pipeline             # incremental run via DuckLake snapshot lineage
uv run python -m cctv.pipeline --dry-run   # show what would run
uv run python -m cctv.pipeline --force --from rain

# Inspect the DuckLake catalog, SQL views, lineage, and time travel
uv run python -m cctv.lake status
uv run python -m cctv.lake history
uv run python -m cctv.lake query 'SELECT * FROM "bangkok_cctv"."gold"."v_wet_vs_dry_summary"'
uv run python -m cctv.lake timetravel gold.rain_effect --snapshot 23
```

Order: `cameras → labels → inventory → audit → detect → weather → osm → daylight → longdo → rain → dna → shocks → insights → longdo_val → mart → views → export → charts`.
`cctv.audit` detects blank/whiteout and watermark-frozen frames before `rain`, and detects `|z| ≥ 2.5` traffic shocks afterward. `export` syncs the compact Gold tables (~4.5 MB) to `data/processed/` so the Streamlit Community Cloud dashboard works without needing `data/lake/`.
`cctv.dna` clusters camera rhythms into 3 Traffic DNA archetypes (`k=3`); `cctv.insights` runs rain-vulnerability DiD, AM↔PM tidal asymmetry, and Mantel spatial spillover tests.
`cctv.mart` joins everything into `data/processed/dashboard/` for the dashboard.

## Dashboard

```bash
uv run streamlit run src/cctv/dashboard.py
```

8 Tabs: overview (KPIs, week timeline, rush-hour profile, vehicle mix), camera map (traffic, rain
effect or peak hour), rain vs congestion (with confidence intervals; wet vs dry by time of day and
daylight), road context (OpenStreetMap), traffic DNA (clusters & OSM validation), vulnerability & corridors
(rain DiD, tidal pairs, spatial links), anomalies & CCTV audit (feed health, morning whiteouts, shocks),
and a camera explorer that shows the raw image for any snapshot. Sidebar filters: dates, weekday/weekend, light phase, road class.

Live Streamlit Cloud URL: https://dsde-final-project-fuzcgxztsjboujcx2xfph3.streamlit.app/

## Team & Presentation (Group Jarn Touz)

See [`reports/slides/PRESENTATION_SCOPE.md`](reports/slides/PRESENTATION_SCOPE.md) for the 5-part 15-minute presentation breakdown, slide deck (`reports/slides/slides.pdf` / `slides.pptx`), and live dashboard demo script.

| Part | Member | Scope |
|---|---|---|
| Part 1 | `[Member 1]` | Problem, Data Sources & PyDuckLake Medallion DE |
| Part 2 | `[Member 2]` | YOLO11-L Detection, 1,000-Frame Golden Set & Statistical Method |
| Part 3 | `[Member 3]` | City Rhythms, Traffic DNA (`k=3` + Method) & Heavy-Rain Impact |
| Part 4 | `[Member 4]` | Rain Vulnerability DiD, Tidal Corridors, Spillover & Longdo Validation |
| Part 5 | `[Member 5]` | Live 8-Tab BI Dashboard Demo, Limitations & Summary |
