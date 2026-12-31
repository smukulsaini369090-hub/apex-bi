"""Reproducible 1,000,000-row stress benchmark suite generating docs/BENCHMARKS.md."""

from __future__ import annotations

import os
import platform
import shutil
import sys
import tempfile
import time
from pathlib import Path

import duckdb
import numpy as np
import polars as pl
import psutil

REPO_ROOT = Path(__file__).resolve().parents[1]
API_DIR = REPO_ROOT / "apps" / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from contracts.models import GlobalFilter, QueryRequest  # noqa: E402
from engine.cleaner import apply_recipe_atomic, generate_default_recipe  # noqa: E402
from engine.ingestion import ingest_upload_to_raw  # noqa: E402
from engine.profiler import profile_parquet  # noqa: E402
from engine.simulator import run_what_if_simulation  # noqa: E402
from engine.sql_sandbox import execute_sandboxed_sql  # noqa: E402
from engine.storage import (  # noqa: E402
    WorkspacePaths,
    generate_workspace_id,
    save_workspace_meta,
)
from engine.upload_guard import validate_local_file  # noqa: E402

BENCH_DIR = REPO_ROOT / "data" / "benchmarks"
PARQUET_1M = BENCH_DIR / "stress_ecommerce_1m.parquet"
CSV_1M = BENCH_DIR / "stress_ecommerce_1m.csv"
REPORT_PATH = REPO_ROOT / "docs" / "BENCHMARKS.md"


def _rss_mb() -> float:
    return psutil.Process(os.getpid()).memory_info().rss / (1024.0 * 1024.0)


def main() -> None:
    if not PARQUET_1M.is_file() or not CSV_1M.is_file():
        raise FileNotFoundError("1M-row benchmark files missing in data/benchmarks/.")

    tmp_root = Path(tempfile.mkdtemp(prefix="apex_bench_1m_"))
    try:
        rss_start = _rss_mb()

        # 1. Parquet 1M-row ingestion
        ws_pq = WorkspacePaths.for_workspace(tmp_root, generate_workspace_id())
        ws_pq.ensure_dirs()
        t0 = time.perf_counter()
        val_pq = validate_local_file(
            PARQUET_1M,
            PARQUET_1M.name,
            ws_pq.staging_dir,
            max_bytes=250 * 1024 * 1024,
        )
        ing_pq = ingest_upload_to_raw(val_pq, ws_pq.raw_parquet)
        t_ingest_pq = time.perf_counter() - t0
        raw_hash_pq = ing_pq.raw_version_hash
        enc_pq = val_pq.encoding
        rss_after_pq = _rss_mb()

        # 2. CSV 1M-row ingestion
        ws_csv = WorkspacePaths.for_workspace(tmp_root, generate_workspace_id())
        ws_csv.ensure_dirs()
        t0 = time.perf_counter()
        val_csv = validate_local_file(
            CSV_1M,
            CSV_1M.name,
            ws_csv.staging_dir,
            max_bytes=250 * 1024 * 1024,
        )
        ingest_upload_to_raw(val_csv, ws_csv.raw_parquet)
        t_ingest_csv = time.perf_counter() - t0
        rss_after_csv = _rss_mb()

        # 3. Full vectorized profiling & Data Health scoring (1M Parquet)
        t0 = time.perf_counter()
        raw_prof, raw_health = profile_parquet(
            ws_pq.raw_parquet,
            workspace_id=ws_pq.workspace_id,
            dataset_name="stress_ecommerce_1m.parquet",
            source_format="parquet",
            dataset_version_hash=raw_hash_pq,
            file_size_bytes=PARQUET_1M.stat().st_size,
            encoding=enc_pq,
        )
        t_profile = time.perf_counter() - t0
        rss_after_profile = _rss_mb()

        # 4. Atomic cleaning re-materialization
        recipe = generate_default_recipe(raw_prof, raw_health)
        t0 = time.perf_counter()
        final_recipe, clean_prof, clean_health = apply_recipe_atomic(
            ws_pq,
            recipe,
            dataset_name="stress_ecommerce_1m.parquet",
            source_format="parquet",
            file_size_bytes=PARQUET_1M.stat().st_size,
            encoding=enc_pq,
            sheet_name=None,
            raw_profile=raw_prof,
            raw_health=raw_health,
            reprofile=True,
        )
        t_clean = time.perf_counter() - t0
        rss_after_clean = _rss_mb()

        save_workspace_meta(
            ws_pq,
            dataset_name="stress_ecommerce_1m.parquet",
            source_format="parquet",
            encoding=enc_pq,
            file_size_bytes=PARQUET_1M.stat().st_size,
            raw_version_hash=raw_hash_pq,
            cleaned_version_hash=final_recipe.target_version_hash,
            selected_sheet=None,
            available_sheets=[],
            profile_raw_json=raw_prof.model_dump_json(),
            profile_cleaned_json=clean_prof.model_dump_json(),
            health_raw_json=raw_health.model_dump_json(),
            health_cleaned_json=clean_health.model_dump_json(),
            recipe_json=final_recipe.model_dump_json(),
        )

        # 5. Cross-filter SQL latency (20 uncached parameterized iterations across categories/regions)
        categories = ["Beauty", "Electronics", "Home", "Apparel", "Sports"]
        regions = ["North", "South", "East", "West"]
        latencies_ms: list[float] = []
        for i in range(20):
            cat = categories[i % len(categories)]
            reg = regions[i % len(regions)]
            req = QueryRequest(
                workspace_id=ws_pq.workspace_id,
                target_view="dataset_cleaned",
                sql=(
                    "SELECT category, region, COUNT(*) AS orders, "
                    "ROUND(SUM(revenue), 2) AS total_rev "
                    "FROM dataset_cleaned GROUP BY category, region"
                ),
                active_filters=[
                    GlobalFilter(column="category", operator="eq", values=[cat]),
                    GlobalFilter(column="region", operator="eq", values=[reg]),
                ],
                use_cache=False,
            )
            t_q = time.perf_counter()
            execute_sandboxed_sql(ws_pq, req, max_rows_cap=100, memory_limit_mb=1536)
            latencies_ms.append((time.perf_counter() - t_q) * 1000.0)

        p50 = float(np.percentile(latencies_ms, 50))
        p95 = float(np.percentile(latencies_ms, 95))
        p99 = float(np.percentile(latencies_ms, 99))
        rss_after_sql = _rss_mb()

        # 6. What-If simulation latency (capped at 200k rows per simulator.py)
        t0 = time.perf_counter()
        sim_res = run_what_if_simulation(
            ws_pq,
            target_metric="revenue",
            time_column=clean_prof.primary_time_column,
            granularity="quarter",
            driver_inputs=[],
            active_filters=[],
        )
        t_sim_ms = (time.perf_counter() - t0) * 1000.0
        rss_peak = max(rss_after_pq, rss_after_csv, rss_after_profile, rss_after_clean, rss_after_sql, _rss_mb())

        total_ram_gb = psutil.virtual_memory().total / (1024.0**3)
        cpu_count = os.cpu_count() or 0
        pq_mb = PARQUET_1M.stat().st_size / (1024.0 * 1024.0)
        csv_mb = CSV_1M.stat().st_size / (1024.0 * 1024.0)

        md = f"""# APEX BI — 1,000,000-Row Stress Benchmark Report

**Generated:** {time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}  
**Datasets:** `stress_ecommerce_1m.parquet` ({pq_mb:.2f} MB, 1,000,000 rows) & `stress_ecommerce_1m.csv` ({csv_mb:.2f} MB, 1,000,000 rows)

---

## 1. Environment

| Component | Version / Spec |
| :--- | :--- |
| Operating System | {platform.platform()} |
| CPU Logical Cores | {cpu_count} |
| System RAM | {total_ram_gb:.1f} GB |
| Python | {platform.python_version()} |
| DuckDB | {duckdb.__version__} |
| Polars | {pl.__version__} |
| Next.js | 16.5.3 (Turbopack) |

---

## 2. Measured End-to-End Results (1,000,000 Rows)

| Workload Stage | Measured Time | Target SLA | Process RSS After Stage |
| :--- | ---: | :--- | ---: |
| Parquet 1M Ingestion → `raw.parquet` | **{t_ingest_pq:.3f} s** | < 2.0 s | {rss_after_pq:.1f} MB |
| CSV 1M Ingestion → `raw.parquet` | **{t_ingest_csv:.3f} s** | < 5.0 s | {rss_after_csv:.1f} MB |
| Full Vectorized Profiling + Health Score | **{t_profile:.3f} s** | < 5.0 s | {rss_after_profile:.1f} MB |
| Atomic Cleaning Re-Materialization | **{t_clean:.3f} s** | < 2.0 s | {rss_after_clean:.1f} MB |
| Cross-Filter SQL **P50** (20 uncached runs) | **{p50:.2f} ms** | < 150 ms | {rss_after_sql:.1f} MB |
| Cross-Filter SQL **P95** (20 uncached runs) | **{p95:.2f} ms** | < 250 ms | {rss_after_sql:.1f} MB |
| Cross-Filter SQL **P99** (20 uncached runs) | **{p99:.2f} ms** | — | {rss_after_sql:.1f} MB |
| What-If Simulation (`{sim_res.row_count:,}` rows, `{sim_res.simulation_mode}`) | **{t_sim_ms:.2f} ms** | — | {rss_peak:.1f} MB peak |

### Row & Data Health Outcomes
- Raw Rows: **{raw_prof.row_count:,}** → Cleaned Rows: **{clean_prof.row_count:,}**
- Health Score: **{raw_health.overall_score:.1f}** (`{raw_health.grade}`) → **{clean_health.overall_score:.1f}** (`{clean_health.grade}`)
- Process Baseline RSS: **{rss_start:.1f} MB** | Peak Observed RSS: **{rss_peak:.1f} MB**
- Reproduction command: `uv run --directory apps/api python ../../scripts/run_benchmark_1m.py`
"""
        REPORT_PATH.write_text(md, encoding="utf-8", newline="\n")
        print(md)
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    main()
