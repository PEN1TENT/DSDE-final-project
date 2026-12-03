"""Tests for the PyDuckLake Medallion Lakehouse store and pipeline lineage."""

from __future__ import annotations

import pandas as pd
import pytest

from cctv.lake import DuckLakeStore, df_to_arrow
from cctv.pipeline import Step, _output_producer_map, stale_reason


def test_ducklake_medallion_crud_and_time_travel(tmp_path):
    with DuckLakeStore(tmp_path / "lake") as lake:
        assert set(["bronze", "silver", "gold", "meta"]).issubset(set(lake.catalog.list_namespaces()))

        df_v1 = pd.DataFrame({
            "camera_id": [1, 2],
            "timestamp": pd.to_datetime(["2026-08-25 08:00:00", "2026-08-25 09:00:00"]),
            "period": pd.Categorical(["morning 6-9", "morning 6-9"]),
            "optional_note": [None, None],
            "vehicles": [10.0, 20.0],
        })
        snap1 = lake.write_table("bronze.sample", df_v1, commit_message="ingest v1")

        df_v2 = pd.DataFrame({
            "camera_id": [1, 2, 3],
            "timestamp": pd.to_datetime(["2026-08-25 08:00:00", "2026-08-25 09:00:00", "2026-08-25 10:00:00"]),
            "period": pd.Categorical(["morning 6-9", "morning 6-9", "midday 10-16"]),
            "optional_note": [None, None, "ok"],
            "vehicles": [10.0, 20.0, 30.0],
        })
        snap2 = lake.write_table("bronze.sample", df_v2, commit_message="ingest v2")

        assert snap2 > snap1
        assert len(lake.read_table("bronze.sample")) == 3
        # Time-travel back to v1 snapshot
        hist_v1 = lake.read_table("bronze.sample", snapshot_id=snap1)
        assert len(hist_v1) == 2
        assert hist_v1["vehicles"].tolist() == [10.0, 20.0]

        # Filtered + projected scan
        filtered = lake.read_table("bronze.sample", columns=["camera_id", "vehicles"], row_filter='"camera_id" >= 2')
        assert list(filtered.columns) == ["camera_id", "vehicles"]
        assert filtered["camera_id"].tolist() == [2, 3]

        # Commit metadata & backing Parquet inspection (write >10 rows to bypass DuckLake tiny-row inlining)
        snaps = lake.snapshots_df()
        assert "ingest v1" in snaps["commit_message"].tolist()
        assert "ingest v2" in snaps["commit_message"].tolist()
        big_df = pd.DataFrame({"camera_id": list(range(25)), "vehicles": [float(i) for i in range(25)]})
        lake.write_table("bronze.parquet_backed", big_df, commit_message="materialize parquet")
        assert len(lake.table_files("bronze.parquet_backed")) >= 1


def test_ducklake_atomic_transaction_rollback(tmp_path):
    with DuckLakeStore(tmp_path / "lake") as lake:
        lake.write_table("silver.events", pd.DataFrame({"id": [1, 2]}), commit_message="seed")
        assert lake.row_count("silver.events") == 2

        with pytest.raises(RuntimeError, match="boom"):
            with lake.catalog.begin_transaction():
                tbl = lake.catalog.load_table("silver.events")
                tbl.append(df_to_arrow(pd.DataFrame({"id": [3, 4]})))
                raise RuntimeError("boom")

        # Rolled back cleanly
        assert lake.row_count("silver.events") == 2


def test_ducklake_gold_views_and_sql(tmp_path):
    with DuckLakeStore(tmp_path / "lake") as lake:
        lake.write_tables(
            {
                "silver.rain_snapshots": pd.DataFrame({
                    "daytype": ["weekday", "weekday"],
                    "period": ["evening 17-19", "evening 17-19"],
                    "wet": [False, True],
                    "n_calibrated": [20.0, 22.0],
                    "excess_calibrated": [0.0, 0.05],
                }),
                "gold.dashboard_cameras": pd.DataFrame({
                    "camera_id": [101],
                    "name": ["Rama 9"],
                    "road_class": ["primary"],
                    "is_bridge": [True],
                    "archetype": ["All-day urban & retail"],
                    "snapshots": [600],
                    "mean_calibrated": [25.5],
                    "rain_effect_pct": [3.2],
                    "bad_pct": [0.5],
                }),
                "bronze.longdo_camera_risk": pd.DataFrame({
                    "camera_id": ["101"],
                    "longdo_accidents_500m_2026": [42],
                    "longdo_road_events_500m_2026": [60],
                    "longdo_accidents_1km_2026": [90],
                }),
                "gold.traffic_shocks": pd.DataFrame({
                    "camera_id": [101],
                    "name": ["Rama 9"],
                    "date_str": ["2026-08-26"],
                    "hour": [18],
                    "shock_type": ["localized"],
                    "z_score": [-3.1],
                    "pct_vs_usual": [-48.8],
                }),
                "gold.longdo_shock_matches": pd.DataFrame({
                    "camera_id": ["101"],
                    "date_str": ["2026-08-26"],
                    "hour": [18],
                    "event_type": ["Accident"],
                    "distance_km": [0.076],
                    "event_title": ["Crash near Rama 9"],
                }),
            },
            commit_message="seed view inputs",
        )

        views = lake.create_gold_views()
        assert set(views) == {
            "gold.v_wet_vs_dry_summary",
            "gold.v_camera_overview",
            "gold.v_shock_incidents",
        }
        v_cam = lake.sql(f'SELECT * FROM "{lake.catalog_name}"."gold"."v_camera_overview"')
        assert len(v_cam) == 1
        assert int(v_cam["longdo_accidents_500m_2026"].iloc[0]) == 42

        v_sh = lake.sql(f'SELECT * FROM "{lake.catalog_name}"."gold"."v_shock_incidents"')
        assert len(v_sh) == 1
        assert v_sh["event_type"].iloc[0] == "Accident"


def test_pipeline_lineage_incremental_skip_and_invalidation(tmp_path):
    with DuckLakeStore(tmp_path / "lake") as lake:
        s_cam = Step("cameras", "bronze", [], ["bronze.cameras"], lambda l, c: (0, 0, ""))
        s_osm = Step("osm", "bronze", ["bronze.cameras"], ["bronze.osm_context"], lambda l, c: (0, 0, ""))
        prod_map = {"bronze.cameras": "cameras", "bronze.osm_context": "osm"}

        # Missing table -> must run
        assert "missing table" in (stale_reason(s_cam, lake, {}, prod_map) or "")

        snap_cam = lake.write_table("bronze.cameras", pd.DataFrame({"camera_id": [1]}), commit_message="cam v1")
        lake.record_run(
            run_id="r1", step="cameras", status="ok", duration_s=0.1, snapshot_id=snap_cam,
            inputs=[], outputs=["bronze.cameras"], rows_written=1,
        )
        snap_osm = lake.write_table("bronze.osm_context", pd.DataFrame({"camera_id": [1]}), commit_message="osm v1")
        lake.record_run(
            run_id="r1", step="osm", status="ok", duration_s=0.1, snapshot_id=snap_osm,
            inputs=["bronze.cameras"], outputs=["bronze.osm_context"], rows_written=1,
        )

        last_runs = lake.last_successful_runs()
        assert stale_reason(s_cam, lake, last_runs, prod_map) is None
        assert stale_reason(s_osm, lake, last_runs, prod_map) is None

        # Now update upstream bronze.cameras -> downstream osm must become stale!
        snap_cam2 = lake.write_table("bronze.cameras", pd.DataFrame({"camera_id": [1, 2]}), commit_message="cam v2")
        lake.record_run(
            run_id="r2", step="cameras", status="ok", duration_s=0.1, snapshot_id=snap_cam2,
            inputs=[], outputs=["bronze.cameras"], rows_written=2,
        )
        last_runs = lake.last_successful_runs()
        assert stale_reason(s_osm, lake, last_runs, prod_map) == "upstream cameras updated"
        assert _output_producer_map()["silver.rain_snapshots"] == "rain"
