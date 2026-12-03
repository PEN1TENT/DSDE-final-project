"""PyDuckLake Medallion Lakehouse store for the Bangkok CCTV pipeline.

Organizes all pipeline tables into ACID-versioned DuckLake namespaces backed by
Parquet files and a DuckDB metadata catalog:

  bronze  raw ingested sources (cameras, images, YOLO counts, weather, OSM, daylight,
          hand labels, Playwright-scraped Longdo Traffic events & index)
  silver  cleaned, audited, calibrated, weather-joined traffic snapshots
  gold    analytics, statistical tests, BI dashboard mart, and SQL summary views
  meta    pipeline execution & lineage ledger (`meta.pipeline_runs`)

    uv run python -m cctv.lake status
    uv run python -m cctv.lake history
    uv run python -m cctv.lake query "SELECT * FROM bangkok_cctv.gold.v_wet_vs_dry_summary"
    uv run python -m cctv.lake timetravel gold.rain_effect --snapshot 12
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
from pyducklake import (
    Catalog,
    Schema,
    StringType,
    Table,
    arrow_type_to_ducklake,
    optional,
)

CATALOG_NAME = "bangkok_cctv"
DEFAULT_LAKE_DIR = Path("data/lake")
MEDALLION_NAMESPACES = ("bronze", "silver", "gold", "meta")


def normalize_arrow_table(table: pa.Table) -> pa.Table:
    """Cast Arrow columns to DuckLake-compatible types (no large_string/null/ns-ts)."""
    arrays: list[pa.ChunkedArray] = []
    fields: list[pa.Field] = []
    for i, field in enumerate(table.schema):
        col = table.column(i)
        dtype = field.type
        target: pa.DataType | None = None

        if pa.types.is_null(dtype):
            target = pa.string()
        elif pa.types.is_large_string(dtype) or pa.types.is_string_view(dtype):
            target = pa.string()
        elif pa.types.is_dictionary(dtype):
            target = pa.string()
        elif pa.types.is_large_binary(dtype) or pa.types.is_binary_view(dtype):
            target = pa.binary()
        elif pa.types.is_float16(dtype):
            target = pa.float32()
        elif pa.types.is_date64(dtype):
            target = pa.date32()
        elif pa.types.is_timestamp(dtype):
            tz = dtype.tz
            if tz is None and dtype.unit != "us":
                target = pa.timestamp("us")
            elif tz is not None and (dtype.unit != "us" or tz != "UTC"):
                target = pa.timestamp("us", tz="UTC")

        if target is not None:
            col = pc.cast(col, target, safe=False)
            dtype = target
        arrays.append(col)
        fields.append(pa.field(field.name, dtype, nullable=True))
    return pa.Table.from_arrays(arrays, schema=pa.schema(fields))


def df_to_arrow(df: pd.DataFrame) -> pa.Table:
    """Convert a pandas DataFrame into a DuckLake-ready PyArrow Table."""
    clean = df.copy()
    for col in clean.columns:
        if isinstance(clean[col].dtype, pd.CategoricalDtype):
            clean[col] = clean[col].astype(object).where(clean[col].notna(), None)
    table = pa.Table.from_pandas(clean, preserve_index=False)
    return normalize_arrow_table(table)


def arrow_schema_to_ducklake(pa_schema: pa.Schema) -> Schema:
    """Build a pyducklake.Schema from a normalized PyArrow Schema."""
    fields = []
    for f in pa_schema:
        try:
            dl_type = arrow_type_to_ducklake(f.type)
        except TypeError:
            dl_type = StringType()
        fields.append(optional(f.name, dl_type))
    return Schema.of(*fields)


def _schemas_compatible(existing: Schema, incoming: Schema) -> bool:
    if len(existing.fields) != len(incoming.fields):
        return False
    return all(
        a.name == b.name and type(a.field_type) is type(b.field_type)
        for a, b in zip(existing.fields, incoming.fields)
    )


class DuckLakeStore:
    """High-level Medallion catalog manager wrapping `pyducklake.Catalog`."""

    def __init__(
        self,
        lake_dir: Path | str = DEFAULT_LAKE_DIR,
        catalog_name: str = CATALOG_NAME,
    ) -> None:
        self.lake_dir = Path(lake_dir)
        self.catalog_name = catalog_name
        self.meta_path = self.lake_dir / "catalog.duckdb"
        self.data_path = self.lake_dir / "files"
        self.lake_dir.mkdir(parents=True, exist_ok=True)
        self.data_path.mkdir(parents=True, exist_ok=True)
        self.catalog = Catalog(
            catalog_name,
            str(self.meta_path),
            data_path=str(self.data_path),
        )
        for ns in MEDALLION_NAMESPACES:
            self.catalog.create_namespace_if_not_exists(ns)

    def __enter__(self) -> DuckLakeStore:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def close(self) -> None:
        self.catalog.close()

    # -- Table writes & reads ------------------------------------------------

    def _upsert_table_in_active_conn(self, identifier: str, arrow_tbl: pa.Table, mode: str) -> Table:
        ns = identifier.split(".", 1)[0] if "." in identifier else "main"
        self.catalog.create_namespace_if_not_exists(ns)
        schema = arrow_schema_to_ducklake(arrow_tbl.schema)

        if self.catalog.table_exists(identifier):
            existing = self.catalog.load_table(identifier)
            if _schemas_compatible(existing.schema, schema):
                if mode == "append":
                    if arrow_tbl.num_rows > 0:
                        existing.append(arrow_tbl)
                else:
                    if arrow_tbl.num_rows > 0:
                        existing.overwrite(arrow_tbl)
                    else:
                        existing.delete("1 = 1")
                return existing
            self.catalog.drop_table(identifier)

        tbl = self.catalog.create_table(identifier, schema)
        if arrow_tbl.num_rows > 0:
            tbl.append(arrow_tbl)
        return tbl

    def write_table(
        self,
        identifier: str,
        df: pd.DataFrame,
        *,
        commit_message: str | None = None,
        author: str = "cctv-pipeline",
        mode: str = "overwrite",
    ) -> int:
        """Write a DataFrame to a DuckLake table in a single ACID transaction.

        Returns the resulting catalog snapshot ID.
        """
        arrow_tbl = df_to_arrow(df)
        with self.catalog.begin_transaction():
            if commit_message:
                self.catalog.set_commit_message(commit_message, author=author)
            self._upsert_table_in_active_conn(identifier, arrow_tbl, mode=mode)
        return self.latest_snapshot_id()

    def write_tables(
        self,
        tables: dict[str, pd.DataFrame],
        *,
        commit_message: str,
        author: str = "cctv-pipeline",
        mode: str = "overwrite",
    ) -> int:
        """Write multiple tables atomically in one DuckLake transaction/snapshot."""
        prepared = {ident: df_to_arrow(df) for ident, df in tables.items()}
        with self.catalog.begin_transaction():
            self.catalog.set_commit_message(commit_message, author=author)
            for ident, arrow_tbl in prepared.items():
                self._upsert_table_in_active_conn(ident, arrow_tbl, mode=mode)
        return self.latest_snapshot_id()

    def read_table(
        self,
        identifier: str,
        *,
        columns: list[str] | tuple[str, ...] | None = None,
        row_filter: str | None = None,
        snapshot_id: int | None = None,
        limit: int | None = None,
    ) -> pd.DataFrame:
        """Scan a DuckLake table (optionally projected, filtered, or time-traveled)."""
        tbl = self.catalog.load_table(identifier)
        scan = tbl.scan()
        if columns:
            scan = scan.select(*columns)
        if row_filter:
            scan = scan.filter(row_filter)
        if snapshot_id is not None:
            scan = scan.with_snapshot(snapshot_id)
        if limit is not None:
            scan = scan.with_limit(limit)
        return scan.to_pandas()

    def table_exists(self, identifier: str) -> bool:
        return self.catalog.table_exists(identifier)

    def row_count(self, identifier: str) -> int:
        return int(self.catalog.load_table(identifier).scan().count())

    def sql(self, query: str) -> pd.DataFrame:
        """Execute read/analytical SQL against the attached DuckLake catalog."""
        return self.catalog.connection.execute(query).fetchdf()

    # -- Metadata, lineage & snapshots ---------------------------------------

    def latest_snapshot_id(self) -> int:
        meta_schema = f"__ducklake_metadata_{self.catalog_name}"
        rows = self.catalog.fetchall(
            f'SELECT COALESCE(MAX(snapshot_id), 0) FROM "{meta_schema}".ducklake_snapshot'
        )
        return int(rows[0][0]) if rows else 0

    def snapshots_df(self) -> pd.DataFrame:
        """Return catalog snapshot log with timestamps and commit metadata."""
        return self.sql(
            f'SELECT snapshot_id, snapshot_time, schema_version, author, commit_message '
            f'FROM "{self.catalog_name}".snapshots() '
            f"ORDER BY snapshot_id"
        )

    def table_files(self, identifier: str) -> pd.DataFrame:
        """Return Parquet files backing a DuckLake table via `table.inspect().files()`."""
        return self.catalog.load_table(identifier).inspect().files().to_pandas()

    def list_all_tables(self) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for ns in self.catalog.list_namespaces():
            if ns == "main":
                continue
            out.extend(self.catalog.list_tables(ns))
        return out

    def list_all_views(self) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for ns in self.catalog.list_namespaces():
            if ns == "main":
                continue
            out.extend(self.catalog.list_views(ns))
        return out

    def record_run(
        self,
        *,
        run_id: str,
        step: str,
        status: str,
        duration_s: float,
        snapshot_id: int,
        inputs: list[str],
        outputs: list[str],
        rows_written: int,
        message: str = "",
    ) -> None:
        """Append one pipeline execution lineage record to `meta.pipeline_runs`."""
        rec = pd.DataFrame([{
            "run_id": run_id,
            "step": step,
            "status": status,
            "recorded_at": datetime.now(timezone.utc),
            "duration_s": round(float(duration_s), 3),
            "snapshot_id": int(snapshot_id),
            "inputs": ",".join(inputs),
            "outputs": ",".join(outputs),
            "rows_written": int(rows_written),
            "message": message,
        }])
        self.write_table(
            "meta.pipeline_runs",
            rec,
            commit_message=f"meta: record step {step} ({status})",
            mode="append",
        )

    def last_successful_runs(self) -> dict[str, dict[str, Any]]:
        """Map each step name to its most recent successful run metadata."""
        if not self.table_exists("meta.pipeline_runs"):
            return {}
        df = self.read_table("meta.pipeline_runs")
        if df.empty:
            return {}
        ok = df[df["status"] == "ok"].sort_values("snapshot_id")
        return {
            str(row["step"]): row.to_dict()
            for _, row in ok.groupby("step", as_index=False).tail(1).iterrows()
        }

    # -- Gold SQL Views ------------------------------------------------------

    def create_gold_views(self) -> list[str]:
        """Create or replace Gold analytical SQL views spanning Medallion layers."""
        cat = f'"{self.catalog_name}"'
        created: list[str] = []

        if self.table_exists("silver.rain_snapshots"):
            self.catalog.create_or_replace_view(
                "gold.v_wet_vs_dry_summary",
                f"""
                SELECT
                    daytype,
                    period,
                    wet,
                    COUNT(*) AS snapshots,
                    ROUND(AVG(n_calibrated), 2) AS mean_calibrated,
                    ROUND(100.0 * (EXP(AVG(excess_calibrated)) - 1.0), 2) AS pct_vs_usual
                FROM {cat}."silver"."rain_snapshots"
                GROUP BY daytype, period, wet
                ORDER BY daytype, period, wet
                """,
            )
            created.append("gold.v_wet_vs_dry_summary")

        if (
            self.table_exists("gold.dashboard_cameras")
            and self.table_exists("bronze.longdo_camera_risk")
        ):
            self.catalog.create_or_replace_view(
                "gold.v_camera_overview",
                f"""
                SELECT
                    c.camera_id,
                    c.name,
                    c.road_class,
                    c.is_bridge,
                    c.archetype,
                    c.snapshots,
                    ROUND(c.mean_calibrated, 2) AS mean_calibrated,
                    ROUND(c.rain_effect_pct, 2) AS rain_effect_pct,
                    ROUND(c.bad_pct, 2) AS bad_pct,
                    r.longdo_accidents_500m_2026,
                    r.longdo_road_events_500m_2026,
                    r.longdo_accidents_1km_2026
                FROM {cat}."gold"."dashboard_cameras" AS c
                LEFT JOIN {cat}."bronze"."longdo_camera_risk" AS r
                    ON CAST(c.camera_id AS VARCHAR) = CAST(r.camera_id AS VARCHAR)
                ORDER BY c.camera_id
                """,
            )
            created.append("gold.v_camera_overview")

        if (
            self.table_exists("gold.traffic_shocks")
            and self.table_exists("gold.longdo_shock_matches")
        ):
            self.catalog.create_or_replace_view(
                "gold.v_shock_incidents",
                f"""
                SELECT
                    s.camera_id,
                    s.name,
                    s.date_str,
                    s.hour,
                    s.shock_type,
                    ROUND(s.z_score, 2) AS z_score,
                    ROUND(s.pct_vs_usual, 1) AS pct_vs_usual,
                    m.event_type,
                    m.distance_km,
                    m.event_title
                FROM {cat}."gold"."traffic_shocks" AS s
                INNER JOIN {cat}."gold"."longdo_shock_matches" AS m
                    ON CAST(s.camera_id AS VARCHAR) = CAST(m.camera_id AS VARCHAR)
                    AND CAST(s.date_str AS VARCHAR) = CAST(m.date_str AS VARCHAR)
                    AND CAST(s.hour AS INTEGER) = CAST(m.hour AS INTEGER)
                ORDER BY ABS(s.z_score) DESC
                """,
            )
            created.append("gold.v_shock_incidents")

        return created

    def status_summary(self) -> pd.DataFrame:
        """Return one row per table in the catalog with layer and row count."""
        rows = []
        for ns, tbl_name in self.list_all_tables():
            ident = f"{ns}.{tbl_name}"
            rows.append({
                "layer": ns,
                "table": tbl_name,
                "identifier": ident,
                "rows": self.row_count(ident),
            })
        return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--lake", type=Path, default=DEFAULT_LAKE_DIR)
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="list all Medallion tables, views, and row counts")

    p_hist = sub.add_parser("history", help="show catalog snapshots and pipeline run ledger")
    p_hist.add_argument("--limit", type=int, default=25)

    p_q = sub.add_parser("query", help="run SQL against the DuckLake catalog")
    p_q.add_argument("sql", help="SQL query string")

    p_tt = sub.add_parser("timetravel", help="read a table at a historical snapshot ID")
    p_tt.add_argument("table", help="table identifier, e.g. gold.rain_effect")
    p_tt.add_argument("--snapshot", type=int, required=True)
    p_tt.add_argument("--limit", type=int, default=15)

    args = parser.parse_args()

    with DuckLakeStore(args.lake) as lake:
        if args.cmd == "status":
            print(f"Catalog: {lake.catalog_name} ({lake.meta_path})")
            print(f"Latest snapshot: #{lake.latest_snapshot_id()}")
            df = lake.status_summary()
            if df.empty:
                print("(no tables yet — run `uv run python -m cctv.pipeline`)")
            else:
                print("\n== Tables ==")
                print(df.to_string(index=False))
            views = lake.list_all_views()
            if views:
                print("\n== Views ==")
                for ns, v in views:
                    cnt = len(lake.sql(f'SELECT * FROM "{lake.catalog_name}"."{ns}"."{v}"'))
                    print(f"  {ns}.{v} ({cnt} rows)")

        elif args.cmd == "history":
            snaps = lake.snapshots_df()
            print("== DuckLake Snapshots ==")
            print(snaps.tail(args.limit).to_string(index=False))
            if lake.table_exists("meta.pipeline_runs"):
                runs = lake.read_table("meta.pipeline_runs")
                print("\n== Pipeline Runs Ledger (meta.pipeline_runs) ==")
                print(runs.tail(args.limit).to_string(index=False))

        elif args.cmd == "query":
            out = lake.sql(args.sql)
            print(out.to_string(index=False))

        elif args.cmd == "timetravel":
            out = lake.read_table(args.table, snapshot_id=args.snapshot, limit=args.limit)
            print(f"== {args.table} @ snapshot #{args.snapshot} ({len(out)} shown) ==")
            print(out.to_string(index=False))


if __name__ == "__main__":
    main()
