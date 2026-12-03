"""End-to-end PyDuckLake Medallion Lakehouse pipeline for Bangkok CCTV traffic analysis.

Every stage reads upstream tables from the `pyducklake` catalog (`data/lake/catalog.duckdb`)
and commits its outputs atomically in a single ACID DuckLake transaction with commit metadata
and lineage recorded in `meta.pipeline_runs`:

  BRONZE (raw ingestion & external sources)
    cameras     data/raw/cctv_info.csv -> bronze.cameras
    labels      data/labels/{export,assignments}.csv -> bronze.hand_labels, bronze.label_assignments
    inventory   data/raw/cctv_images -> bronze.images, bronze.camera_summary
    detect      YOLO11-L @640 detections -> bronze.image_counts
    weather     Open-Meteo hourly precipitation -> bronze.weather
    osm         OpenStreetMap roads, POIs, signals -> bronze.osm_context
    daylight    sunrise-sunset.org daylight windows -> bronze.daylight
    longdo      Playwright Longdo Traffic events & index -> bronze.longdo_*

  SILVER (cleaned, audited, calibrated analytical core)
    audit       blank + watermark-frozen frame audit -> silver.frame_audit, gold.camera_health, gold.hourly_outages
    rain        calibration + rain/traffic join -> silver.rain_snapshots, gold.rain_effect, gold.calibration_factors

  GOLD (ML, statistical tests, BI mart, SQL views & report outputs)
    dna         Traffic DNA clustering & OSM validation -> gold.camera_dna, gold.cluster_profiles, ...
    shocks      traffic shock detection & Mon 31 Aug audit -> gold.traffic_shocks, ...
    insights    rain vulnerability DiD, tidal flow & spatial sync -> gold.rain_vulnerability, ...
    longdo_val  Longdo cross-validation, shock matches & accident risk -> gold.longdo_*
    mart        dashboard tables -> gold.dashboard_snapshots, gold.dashboard_cameras
    views       Gold analytical SQL views -> gold.v_wet_vs_dry_summary, gold.v_camera_overview, gold.v_shock_incidents
    export      export compact Gold tables (~4.5 MB) to data/processed/ (for Streamlit Cloud)
    charts      render all report figures from DuckLake -> reports/figures/

    uv run python -m cctv.pipeline                 # incremental run via DuckLake lineage
    uv run python -m cctv.pipeline --force         # rebuild every stage end-to-end
    uv run python -m cctv.pipeline --only rain mart views
    uv run python -m cctv.pipeline --from dna --force
    uv run python -m cctv.pipeline --dry-run
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pandas as pd

from cctv import audit as audit_mod
from cctv import charts as charts_mod
from cctv import daylight as daylight_mod
from cctv import dna as dna_mod
from cctv import insights as insights_mod
from cctv import inventory as inventory_mod
from cctv import longdo as longdo_mod
from cctv import mart as mart_mod
from cctv import osm as osm_mod
from cctv import rain as rain_mod
from cctv import weather as weather_mod
from cctv.lake import DEFAULT_LAKE_DIR, DuckLakeStore


@dataclass
class PipelineConfig:
    lake_dir: Path = DEFAULT_LAKE_DIR
    raw_images: Path = Path("data/raw/cctv_images")
    cameras_csv: Path = Path("data/raw/cctv_info.csv")
    labels_dir: Path = Path("data/labels")
    cache_dir: Path = Path("data/raw/external")
    interim_dir: Path = Path("data/interim")
    processed_dir: Path = Path("data/processed")
    figures_dir: Path = Path("reports/figures")
    device: str | None = None
    refresh: bool = False
    boot: int = 500
    dna_perm: int = 10_000
    dna_structure_perm: int = 300
    insights_boot: int = 2000
    insights_perm: int = 5000
    insights_mantel: int = 2000
    insights_pair_perm: int = 2000
    longdo_perm: int = 2000
    charts_boot: int = 300


@dataclass
class Step:
    name: str
    layer: str
    inputs: list[str]
    outputs: list[str]
    run: Callable[[DuckLakeStore, PipelineConfig], tuple[int, int, str]]
    output_files: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Stage implementations (each returns (snapshot_id, rows_written, summary_msg))
# ---------------------------------------------------------------------------


def _step_cameras(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    cams = pd.read_csv(cfg.cameras_csv)
    snap = lake.write_table("bronze.cameras", cams, commit_message=f"step:cameras ({len(cams)} rows)")
    return snap, len(cams), f"{len(cams)} cameras -> bronze.cameras"


def _step_labels(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    export_df = pd.read_csv(cfg.labels_dir / "export.csv")
    assign_df = pd.read_csv(cfg.labels_dir / "assignments.csv")
    tables = {
        "bronze.hand_labels": export_df,
        "bronze.label_assignments": assign_df,
    }
    snap = lake.write_tables(
        tables,
        commit_message=f"step:labels ({len(export_df)} hand labels, {len(assign_df)} assignments)",
    )
    return snap, len(export_df) + len(assign_df), f"{len(export_df)} labels, {len(assign_df)} assignments"


def _step_inventory(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    if cfg.raw_images.exists() and any(cfg.raw_images.iterdir()):
        frame = inventory_mod.build_inventory(cfg.raw_images)
        source = str(cfg.raw_images)
    elif (cfg.interim_dir / "images.parquet").exists():
        frame = pd.read_parquet(cfg.interim_dir / "images.parquet")
        source = str(cfg.interim_dir / "images.parquet")
    else:
        raise FileNotFoundError(f"No raw images under {cfg.raw_images} and no cached images.parquet")

    summary = inventory_mod.summarise(frame).reset_index()
    snap = lake.write_tables(
        {"bronze.images": frame, "bronze.camera_summary": summary},
        commit_message=f"step:inventory ({len(frame)} images from {source})",
    )
    return snap, len(frame) + len(summary), f"{len(frame)} images ({frame['camera_id'].nunique()} cams) from {source}"


def _step_audit(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    images = lake.read_table("bronze.images")
    if cfg.raw_images.exists() and any(cfg.raw_images.iterdir()):
        frame_audit, cam_health, hourly_out = audit_mod.audit_frames(images, cfg.raw_images)
    elif (cfg.interim_dir / "frame_audit.parquet").exists():
        frame_audit = pd.read_parquet(cfg.interim_dir / "frame_audit.parquet")
        cam_health = pd.read_csv(cfg.processed_dir / "audit/camera_health.csv")
        hourly_out = pd.read_csv(cfg.processed_dir / "audit/hourly_outages.csv")
    else:
        raise FileNotFoundError(f"Cannot audit frames: missing {cfg.raw_images} and cached frame_audit.parquet")

    tables = {
        "silver.frame_audit": frame_audit,
        "gold.camera_health": cam_health,
        "gold.hourly_outages": hourly_out,
    }
    usable = int(frame_audit["usable"].sum())
    blank = int(frame_audit["blank"].sum())
    vfrozen = int(frame_audit["visual_frozen"].sum())
    snap = lake.write_tables(
        tables,
        commit_message=f"step:audit ({usable}/{len(frame_audit)} usable; blank={blank}, frozen={vfrozen})",
    )
    rows = sum(len(df) for df in tables.values())
    return snap, rows, f"{usable}/{len(frame_audit)} usable (blank={blank}, visual_frozen={vfrozen})"


def _step_detect(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    images = lake.read_table("bronze.images", columns=["path"])
    expected_paths = set(images["path"].astype(str))
    cached_counts_path = cfg.interim_dir / "l640/image_counts.parquet"

    existing: pd.DataFrame | None = None
    if lake.table_exists("bronze.image_counts"):
        cur = lake.read_table("bronze.image_counts")
        if expected_paths.issubset(set(cur["path"].astype(str))):
            existing = cur[cur["path"].astype(str).isin(expected_paths)].copy()

    if existing is None and cached_counts_path.exists():
        cur = pd.read_parquet(cached_counts_path)
        if expected_paths.issubset(set(cur["path"].astype(str))):
            existing = cur[cur["path"].astype(str).isin(expected_paths)].copy()

    if existing is None:
        # Run YOLO11-L detector via cctv.detect (supports resume) for any missing frames.
        inv_tmp = cfg.interim_dir / "images.parquet"
        inv_tmp.parent.mkdir(parents=True, exist_ok=True)
        lake.read_table("bronze.images").to_parquet(inv_tmp, index=False)
        cmd = [
            sys.executable, "-m", "cctv.detect",
            "--raw", str(cfg.raw_images),
            "--model", "yolo11l.pt",
            "--imgsz", "640",
            "--conf", "0.05",
            "--out", str(cfg.interim_dir / "l640"),
            "--inventory", str(inv_tmp),
        ]
        if cfg.device:
            cmd += ["--device", cfg.device]
        res = subprocess.run(cmd)
        if res.returncode != 0:
            raise RuntimeError(f"cctv.detect failed with exit code {res.returncode}")
        existing = pd.read_parquet(cached_counts_path)

    snap = lake.write_table(
        "bronze.image_counts",
        existing,
        commit_message=f"step:detect ({len(existing)} frames, YOLO11-L @640)",
    )
    return snap, len(existing), f"{len(existing)} YOLO11-L image counts -> bronze.image_counts"


def _step_weather(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    cams = lake.read_table("bronze.cameras", columns=["camera_id", "latitude", "longitude"])
    ts = pd.to_datetime(lake.read_table("bronze.images", columns=["timestamp"])["timestamp"]).dropna()
    start, end = ts.min().strftime("%Y-%m-%d"), ts.max().strftime("%Y-%m-%d")
    cams["glat"] = (cams["latitude"] / weather_mod.GRID).round() * weather_mod.GRID
    cams["glon"] = (cams["longitude"] / weather_mod.GRID).round() * weather_mod.GRID
    points = cams[["glat", "glon"]].drop_duplicates().reset_index(drop=True)
    weather_df = weather_mod.fetch_cached(
        cfg.cache_dir / "weather.json",
        weather_mod.WEATHER_URLS,
        weather_mod.WEATHER_VARS,
        points,
        start,
        end,
        cfg.refresh,
    )
    out = weather_mod.build_weather(cams, weather_df)
    snap = lake.write_table("bronze.weather", out, commit_message=f"step:weather ({len(out)} rows, {start}..{end})")
    return snap, len(out), f"{len(out)} camera-hour rows ({start}..{end})"


def _step_osm(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    cams = lake.read_table("bronze.cameras", columns=["camera_id", "latitude", "longitude"])
    roads = osm_mod.overpass(osm_mod.road_query(cams), cfg.cache_dir / "osm_roads.json", cfg.refresh)
    pois = osm_mod.overpass(osm_mod.poi_query(cams), cfg.cache_dir / "osm_pois.json", cfg.refresh)
    try:
        traffic = osm_mod.overpass(osm_mod.traffic_query(cams), cfg.cache_dir / "osm_traffic.json", cfg.refresh)
    except Exception:
        traffic = None
    out = osm_mod.build(cams, roads, pois, traffic)
    snap = lake.write_table("bronze.osm_context", out, commit_message=f"step:osm ({len(out)} cameras)")
    return snap, len(out), f"{len(out)} cameras ({int(out['road_class'].notna().sum())} matched to road)"


def _step_daylight(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    cams = lake.read_table("bronze.cameras", columns=["latitude", "longitude"])
    lat, lon = float(cams["latitude"].mean()), float(cams["longitude"].mean())
    ts = pd.to_datetime(lake.read_table("bronze.images", columns=["timestamp"])["timestamp"]).dropna()
    days = pd.date_range(ts.min().normalize(), ts.max().normalize(), freq="D").strftime("%Y-%m-%d")

    cache_path = cfg.cache_dir / "daylight.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() and not cfg.refresh else {}
    updated = False
    for day in days:
        if day not in cache:
            cache[day] = daylight_mod.fetch_day(lat, lon, day)
            updated = True
            time.sleep(0.5)
    if updated or not cache_path.exists():
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache, indent=1))

    rows = [
        {
            "date": pd.Timestamp(day),
            **{f: pd.Timestamp(cache[day][f]).tz_localize(None) for f in daylight_mod.FIELDS},
            "day_length_h": cache[day]["day_length"] / 3600,
        }
        for day in days
    ]
    out = pd.DataFrame(rows)
    snap = lake.write_table("bronze.daylight", out, commit_message=f"step:daylight ({len(out)} days)")
    return snap, len(out), f"{len(out)} daylight windows"


def _step_longdo(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    cams = lake.read_table("bronze.cameras")
    cams["camera_id"] = cams["camera_id"].astype(str)
    required_cache = [
        cfg.cache_dir / "longdo_event_types.json",
        cfg.cache_dir / "longdo_live_events.json",
        cfg.cache_dir / "longdo_events_study_week.csv",
        cfg.cache_dir / "longdo_camera_risk_2026.csv",
        cfg.cache_dir / "longdo_traffic_index_study_week.csv",
    ]
    if cfg.refresh or not all(p.exists() for p in required_cache):
        ts = pd.to_datetime(lake.read_table("bronze.images", columns=["timestamp"])["timestamp"]).dropna()
        longdo_mod.scrape_longdo_with_playwright(
            cams,
            ts.min().strftime("%Y-%m-%d"),
            ts.max().strftime("%Y-%m-%d"),
            cfg.cache_dir,
        )
    frames = longdo_mod.build_longdo_frames(cams, cfg.cache_dir)
    tables = {
        "bronze.longdo_events": frames["events"],
        "bronze.longdo_live_events": frames["live_events"],
        "bronze.longdo_traffic_index": frames["traffic_index"],
        "bronze.longdo_camera_risk": frames["camera_risk"],
    }
    snap = lake.write_tables(
        tables,
        commit_message=(
            f"step:longdo ({len(frames['events'])} events, {len(frames['live_events'])} live, "
            f"{len(frames['traffic_index'])} index rows)"
        ),
    )
    rows = sum(len(df) for df in tables.values())
    return snap, rows, f"{len(frames['events'])} events, {len(frames['traffic_index'])} index rows, {len(frames['camera_risk'])} cam risks"


def _step_rain(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    img = lake.read_table("bronze.images")
    cnt = lake.read_table("bronze.image_counts")
    weather = lake.read_table("bronze.weather")
    labels_df = lake.read_table("bronze.hand_labels")
    assign_df = lake.read_table("bronze.label_assignments")
    audit_df = lake.read_table("silver.frame_audit") if lake.table_exists("silver.frame_audit") else None

    snaps, effect, factors = rain_mod.run_rain_frames(
        img, cnt, weather, labels_df, assign_df, audit_df=audit_df, n_boot=cfg.boot
    )
    tables = {
        "silver.rain_snapshots": snaps,
        "gold.rain_effect": effect,
        "gold.calibration_factors": factors,
    }
    snap = lake.write_tables(
        tables,
        commit_message=f"step:rain ({len(snaps)} silver snapshots, {len(effect)} effect rows)",
    )
    rows = sum(len(df) for df in tables.values())
    heavy = effect[(effect["timing"] == "rain_now") & (effect["rain"] == "heavy (>5)")].iloc[0]
    dry = effect[(effect["timing"] == "rain_now") & (effect["rain"] == "dry")].iloc[0]
    diff = float(heavy["calibrated_%"] - dry["calibrated_%"])
    return snap, rows, f"{len(snaps)} snapshots, heavy-vs-dry calibrated={diff:+.1f} pts"


def _step_dna(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    snaps = lake.read_table("silver.rain_snapshots")
    osm = lake.read_table("bronze.osm_context")
    cams = lake.read_table("bronze.cameras")
    res = dna_mod.run_dna(
        snaps, osm, cams, k=3, n_perm=cfg.dna_perm, structure_perm=cfg.dna_structure_perm
    )
    tables = {
        "gold.camera_dna": res["camera_dna"],
        "gold.dna_model_selection": res["model_selection"],
        "gold.cluster_profiles": res["cluster_profiles"],
        "gold.dna_significance_tests": res["significance_tests"],
        "gold.hourly_archetypes": res["hourly_archetypes"],
    }
    snap = lake.write_tables(
        tables,
        commit_message=f"step:dna (k=3, {len(res['camera_dna'])} cameras, {len(res['significance_tests'])} tests)",
    )
    rows = sum(len(df) for df in tables.values())
    return snap, rows, f"{len(res['camera_dna'])} cameras clustered into {len(res['cluster_profiles'])} archetypes"


def _step_shocks(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    snaps = lake.read_table("silver.rain_snapshots")
    cams = lake.read_table("bronze.cameras")
    shocks, daily_eve, mon31 = audit_mod.detect_shocks(snaps, cams)
    tables = {
        "gold.traffic_shocks": shocks,
        "gold.daily_evening_audit": daily_eve,
        "gold.mon31_hourly": mon31,
    }
    snap = lake.write_tables(
        tables,
        commit_message=f"step:shocks ({len(shocks)} shocks detected)",
    )
    rows = sum(len(df) for df in tables.values())
    return snap, rows, f"{len(shocks)} shocks ({shocks['shock_type'].value_counts().to_dict()})"


def _step_insights(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    snaps = lake.read_table("silver.rain_snapshots")
    osm = lake.read_table("bronze.osm_context")
    cams = lake.read_table("bronze.cameras")
    dna = lake.read_table("gold.camera_dna") if lake.table_exists("gold.camera_dna") else None

    vuln = insights_mod.compute_rain_vulnerability(snaps, osm, dna, n_boot=cfg.insights_boot)
    tidal_pairs, tidal_hourly = insights_mod.compute_tidal_flow(snaps, cams, n_perm=cfg.insights_perm)
    decay, spatial_tests, links = insights_mod.compute_spatial_sync(
        snaps, cams, n_mantel=cfg.insights_mantel, n_pair_perm=cfg.insights_pair_perm
    )
    tables = {
        "gold.rain_vulnerability": vuln,
        "gold.tidal_pairs": tidal_pairs,
        "gold.tidal_hourly": tidal_hourly,
        "gold.distance_decay": decay,
        "gold.spatial_tests": spatial_tests,
        "gold.corridor_links": links,
    }
    snap = lake.write_tables(
        tables,
        commit_message=f"step:insights ({len(vuln)} vuln, {len(tidal_pairs)} tidal pairs, {len(links)} links)",
    )
    rows = sum(len(df) for df in tables.values())
    n_fdr = int((tidal_pairs["fdr_q"] < 0.05).sum()) if len(tidal_pairs) else 0
    return snap, rows, f"{len(vuln)} DiD rows, {n_fdr}/{len(tidal_pairs)} FDR tidal pairs, {len(links)} links"


def _step_longdo_val(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    res = longdo_mod.analyze_longdo_frames(
        snaps=lake.read_table("silver.rain_snapshots"),
        shocks=lake.read_table("gold.traffic_shocks"),
        events=lake.read_table("bronze.longdo_events"),
        tidx=lake.read_table("bronze.longdo_traffic_index"),
        cams=lake.read_table("bronze.cameras"),
        risk=lake.read_table("bronze.longdo_camera_risk") if lake.table_exists("bronze.longdo_camera_risk") else None,
        osm=lake.read_table("bronze.osm_context") if lake.table_exists("bronze.osm_context") else None,
        dna=lake.read_table("gold.camera_dna") if lake.table_exists("gold.camera_dna") else None,
        n_perm=cfg.longdo_perm,
    )
    tables = {
        "gold.longdo_validation": res["validation"],
        "gold.longdo_hourly_comparison": res["hourly_comparison"],
        "gold.longdo_incident_impact": res["impact"],
        "gold.longdo_shock_matches": res["shock_matches"],
        "gold.longdo_accident_risk": res["accident_risk"],
    }
    snap = lake.write_tables(
        tables,
        commit_message=f"step:longdo_val ({len(res['shock_matches'])} shock matches)",
    )
    rows = sum(len(df) for df in tables.values())
    v = res["validation"].iloc[0]
    return snap, rows, f"r={v['pearson_r']:.3f}, dry_rho={v['dry_spearman_r']:.3f} -> wet_rho={v['wet_spearman_r']:.3f}, {len(res['shock_matches'])} matches"


def _step_mart(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    snaps, cams = mart_mod.build(
        lake.read_table("silver.rain_snapshots"),
        lake.read_table("bronze.cameras"),
        lake.read_table("bronze.osm_context") if lake.table_exists("bronze.osm_context") else None,
        lake.read_table("bronze.daylight") if lake.table_exists("bronze.daylight") else None,
        lake.read_table("gold.camera_dna") if lake.table_exists("gold.camera_dna") else None,
        lake.read_table("gold.camera_health") if lake.table_exists("gold.camera_health") else None,
    )
    tables = {
        "gold.dashboard_snapshots": snaps,
        "gold.dashboard_cameras": cams,
    }
    snap = lake.write_tables(
        tables,
        commit_message=f"step:mart ({len(snaps)} snapshots, {len(cams)} cameras)",
    )
    return snap, len(snaps) + len(cams), f"{len(snaps)} dashboard snapshots, {len(cams)} cameras"


def _step_views(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    views = lake.create_gold_views()
    return lake.latest_snapshot_id(), len(views), f"views: {', '.join(views)}"


def _step_export(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    """Export compact Gold tables to data/processed/ so Streamlit Cloud works without data/lake/."""
    p = cfg.processed_dir
    for sub in ("l640", "dna", "insights", "audit", "dashboard"):
        (p / sub).mkdir(parents=True, exist_ok=True)

    exports: list[tuple[str, Path]] = [
        ("gold.rain_effect", p / "l640/rain_effect.csv"),
        ("silver.rain_snapshots", p / "l640/rain_snapshots.parquet"),
        ("gold.camera_dna", p / "dna/camera_dna.parquet"),
        ("gold.dna_model_selection", p / "dna/model_selection.csv"),
        ("gold.cluster_profiles", p / "dna/cluster_profiles.csv"),
        ("gold.dna_significance_tests", p / "dna/significance_tests.csv"),
        ("gold.hourly_archetypes", p / "dna/hourly_archetypes.parquet"),
        ("gold.camera_health", p / "audit/camera_health.csv"),
        ("gold.hourly_outages", p / "audit/hourly_outages.csv"),
        ("gold.traffic_shocks", p / "audit/traffic_shocks.csv"),
        ("gold.daily_evening_audit", p / "audit/daily_evening_audit.csv"),
        ("gold.mon31_hourly", p / "audit/mon31_hourly.csv"),
        ("gold.rain_vulnerability", p / "insights/rain_vulnerability.csv"),
        ("gold.tidal_pairs", p / "insights/tidal_pairs.csv"),
        ("gold.tidal_hourly", p / "insights/tidal_hourly.parquet"),
        ("gold.distance_decay", p / "insights/distance_decay.csv"),
        ("gold.spatial_tests", p / "insights/spatial_tests.csv"),
        ("gold.corridor_links", p / "insights/corridor_links.csv"),
        ("gold.longdo_validation", p / "insights/longdo_validation.csv"),
        ("gold.longdo_hourly_comparison", p / "insights/longdo_hourly_comparison.csv"),
        ("gold.longdo_incident_impact", p / "insights/longdo_incident_impact.csv"),
        ("gold.longdo_shock_matches", p / "insights/longdo_shock_matches.csv"),
        ("gold.longdo_accident_risk", p / "insights/longdo_accident_risk.csv"),
        ("gold.dashboard_snapshots", p / "dashboard/snapshots.parquet"),
        ("gold.dashboard_cameras", p / "dashboard/cameras.parquet"),
    ]
    total_rows = 0
    written = 0
    for ident, path in exports:
        if not lake.table_exists(ident):
            continue
        df = lake.read_table(ident)
        if path.suffix == ".parquet":
            df.to_parquet(path, index=False)
        else:
            df.to_csv(path, index=False)
        total_rows += len(df)
        written += 1
    return lake.latest_snapshot_id(), total_rows, f"exported {written} DuckLake tables -> {p}"


def _step_charts(lake: DuckLakeStore, cfg: PipelineConfig) -> tuple[int, int, str]:
    n = charts_mod.generate_all_from_lake(
        lake=lake,
        out_dir=cfg.figures_dir,
        first_counts=cfg.interim_dir / "image_counts.parquet",
        boot=cfg.charts_boot,
    )
    return lake.latest_snapshot_id(), n, f"rendered {n} charts -> {cfg.figures_dir}"


STEPS: list[Step] = [
    Step("cameras", "bronze", [], ["bronze.cameras"], _step_cameras),
    Step("labels", "bronze", [], ["bronze.hand_labels", "bronze.label_assignments"], _step_labels),
    Step("inventory", "bronze", [], ["bronze.images", "bronze.camera_summary"], _step_inventory),
    Step("audit", "silver", ["bronze.images"],
         ["silver.frame_audit", "gold.camera_health", "gold.hourly_outages"], _step_audit),
    Step("detect", "bronze", ["bronze.images"], ["bronze.image_counts"], _step_detect),
    Step("weather", "bronze", ["bronze.cameras", "bronze.images"], ["bronze.weather"], _step_weather),
    Step("osm", "bronze", ["bronze.cameras"], ["bronze.osm_context"], _step_osm),
    Step("daylight", "bronze", ["bronze.cameras", "bronze.images"], ["bronze.daylight"], _step_daylight),
    Step("longdo", "bronze", ["bronze.cameras", "bronze.images"],
         ["bronze.longdo_events", "bronze.longdo_live_events", "bronze.longdo_traffic_index", "bronze.longdo_camera_risk"],
         _step_longdo),
    Step("rain", "silver",
         ["bronze.images", "bronze.image_counts", "bronze.weather", "bronze.hand_labels",
          "bronze.label_assignments", "silver.frame_audit"],
         ["silver.rain_snapshots", "gold.rain_effect", "gold.calibration_factors"], _step_rain),
    Step("dna", "gold", ["silver.rain_snapshots", "bronze.osm_context", "bronze.cameras"],
         ["gold.camera_dna", "gold.dna_model_selection", "gold.cluster_profiles",
          "gold.dna_significance_tests", "gold.hourly_archetypes"], _step_dna),
    Step("shocks", "gold", ["silver.rain_snapshots", "bronze.cameras"],
         ["gold.traffic_shocks", "gold.daily_evening_audit", "gold.mon31_hourly"], _step_shocks),
    Step("insights", "gold",
         ["silver.rain_snapshots", "bronze.osm_context", "gold.camera_dna", "bronze.cameras"],
         ["gold.rain_vulnerability", "gold.tidal_pairs", "gold.tidal_hourly",
          "gold.distance_decay", "gold.spatial_tests", "gold.corridor_links"], _step_insights),
    Step("longdo_val", "gold",
         ["silver.rain_snapshots", "gold.traffic_shocks", "bronze.longdo_events",
          "bronze.longdo_traffic_index", "bronze.longdo_camera_risk", "bronze.osm_context",
          "gold.camera_dna", "bronze.cameras"],
         ["gold.longdo_validation", "gold.longdo_hourly_comparison", "gold.longdo_incident_impact",
          "gold.longdo_shock_matches", "gold.longdo_accident_risk"], _step_longdo_val),
    Step("mart", "gold",
         ["silver.rain_snapshots", "bronze.cameras", "bronze.osm_context", "bronze.daylight",
          "gold.camera_dna", "gold.camera_health"],
         ["gold.dashboard_snapshots", "gold.dashboard_cameras"], _step_mart),
    Step("views", "gold",
         ["silver.rain_snapshots", "gold.dashboard_cameras", "bronze.longdo_camera_risk",
          "gold.traffic_shocks", "gold.longdo_shock_matches"],
         [], _step_views),
    Step("export", "gold",
         ["gold.dashboard_snapshots", "gold.dashboard_cameras", "gold.rain_effect",
          "gold.camera_dna", "gold.rain_vulnerability", "gold.longdo_validation"],
         [], _step_export,
         output_files=["data/processed/dashboard/snapshots.parquet", "data/processed/dashboard/cameras.parquet"]),
    Step("charts", "gold",
         ["silver.rain_snapshots", "gold.rain_effect", "gold.camera_dna",
          "gold.rain_vulnerability", "gold.camera_health", "gold.longdo_validation"],
         [], _step_charts,
         output_files=["reports/figures/rain_levels.png", "reports/figures/longdo_validation.png"]),
]


def _output_producer_map() -> dict[str, str]:
    return {out: step.name for step in STEPS for out in step.outputs}


def stale_reason(
    step: Step,
    lake: DuckLakeStore,
    last_runs: dict[str, dict],
    producer_map: dict[str, str],
) -> str | None:
    """Determine why a step must run using DuckLake catalog state & snapshot lineage."""
    for out_tbl in step.outputs:
        if not lake.table_exists(out_tbl):
            return f"missing table {out_tbl}"
    for out_file in step.output_files:
        if not Path(out_file).exists():
            return f"missing file {out_file}"
    if step.name not in last_runs:
        return "no lineage record"

    my_snap = int(last_runs[step.name]["snapshot_id"])
    for inp in step.inputs:
        prod = producer_map.get(inp)
        if prod and prod in last_runs:
            if int(last_runs[prod]["snapshot_id"]) > my_snap:
                return f"upstream {prod} updated"
    return None


def run_pipeline(
    cfg: PipelineConfig | None = None,
    *,
    only: list[str] | None = None,
    start: str | None = None,
    force: bool = False,
    dry_run: bool = False,
    skip_steps: set[str] | None = None,
) -> list[dict]:
    """Execute the PyDuckLake Medallion pipeline and return per-step execution results."""
    cfg = cfg or PipelineConfig()
    names = [s.name for s in STEPS]
    steps = STEPS[names.index(start):] if start else list(STEPS)
    if only:
        steps = [s for s in steps if s.name in only]
    if skip_steps:
        steps = [s for s in steps if s.name not in skip_steps]

    producer_map = _output_producer_map()
    run_id = uuid.uuid4().hex[:8]
    results: list[dict] = []

    with DuckLakeStore(cfg.lake_dir) as lake:
        last_runs = lake.last_successful_runs()
        for step in steps:
            reason = "forced" if force else stale_reason(step, lake, last_runs, producer_map)
            if reason is None:
                print(f"[skip] {step.name:<11} ({step.layer:<6}): up to date", flush=True)
                results.append({"step": step.name, "status": "skipped", "reason": "up to date"})
                continue

            print(f"[run ] {step.name:<11} ({step.layer:<6}): {reason}", flush=True)
            if dry_run:
                results.append({"step": step.name, "status": "dry_run", "reason": reason})
                continue

            t0 = time.perf_counter()
            try:
                snap_id, rows_written, msg = step.run(lake, cfg)
                dt = time.perf_counter() - t0
                lake.record_run(
                    run_id=run_id,
                    step=step.name,
                    status="ok",
                    duration_s=dt,
                    snapshot_id=snap_id,
                    inputs=step.inputs,
                    outputs=step.outputs,
                    rows_written=rows_written,
                    message=msg,
                )
                last_runs[step.name] = {"snapshot_id": snap_id, "status": "ok"}
                print(f"[ ok ] {step.name:<11} ({dt:5.1f}s, snap #{snap_id}): {msg}", flush=True)
                results.append({
                    "step": step.name,
                    "status": "ok",
                    "duration_s": dt,
                    "snapshot_id": snap_id,
                    "rows_written": rows_written,
                    "message": msg,
                })
            except Exception as exc:
                dt = time.perf_counter() - t0
                try:
                    lake.record_run(
                        run_id=run_id,
                        step=step.name,
                        status="failed",
                        duration_s=dt,
                        snapshot_id=lake.latest_snapshot_id(),
                        inputs=step.inputs,
                        outputs=step.outputs,
                        rows_written=0,
                        message=str(exc),
                    )
                except Exception:
                    pass
                raise RuntimeError(f"Pipeline step '{step.name}' failed: {exc}") from exc

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    names = [s.name for s in STEPS]
    parser.add_argument("--lake", type=Path, default=DEFAULT_LAKE_DIR, help="DuckLake directory")
    parser.add_argument("--only", nargs="+", choices=names, help="run just these steps")
    parser.add_argument("--from", dest="start", choices=names, help="start at this step")
    parser.add_argument("--skip", nargs="+", choices=names, default=[], help="skip these steps")
    parser.add_argument("--force", action="store_true", help="run selected steps even if up to date")
    parser.add_argument("--dry-run", action="store_true", help="print what would run")
    parser.add_argument("--device", default=None, help="passed to detect, e.g. mps or cuda")
    parser.add_argument("--refresh", action="store_true", help="re-fetch external APIs / Playwright Longdo")
    args = parser.parse_args()

    cfg = PipelineConfig(lake_dir=args.lake, device=args.device, refresh=args.refresh)
    run_pipeline(
        cfg,
        only=args.only,
        start=args.start,
        force=args.force,
        dry_run=args.dry_run,
        skip_steps=set(args.skip),
    )


if __name__ == "__main__":
    main()
