"""Phase 1 1,000,000-row benchmark stress tests (profiling <5s, re-materialization <2s)."""

from __future__ import annotations

import os
import time
from pathlib import Path

import psutil
import pytest

from engine.cleaner import apply_recipe_atomic, generate_default_recipe
from engine.ingestion import ingest_upload_to_raw
from engine.profiler import profile_parquet
from engine.storage import WorkspacePaths, generate_workspace_id
from engine.upload_guard import validate_local_file

REPO_ROOT = Path(__file__).resolve().parents[3]
BENCH_DIR = REPO_ROOT / "data" / "benchmarks"


def _rss_mb() -> float:
    return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)


@pytest.mark.skipif(
    not (BENCH_DIR / "stress_ecommerce_1m.parquet").is_file(),
    reason="1M-row stress parquet not generated (run scripts/generate_benchmarks.py).",
)
def test_stress_1m_parquet_profile_and_atomic_cleaning(tmp_path: Path) -> None:
    parquet_path = BENCH_DIR / "stress_ecommerce_1m.parquet"
    assert parquet_path.is_file(), "Run scripts/generate_benchmarks.py first."

    ws_id = generate_workspace_id()
    paths = WorkspacePaths.for_workspace(tmp_path / "workspaces", ws_id)
    paths.ensure_dirs()

    rss_start = _rss_mb()
    t_ingest0 = time.perf_counter()
    validated = validate_local_file(
        parquet_path,
        parquet_path.name,
        paths.staging_dir,
        max_bytes=250 * 1024 * 1024,
    )
    ingest = ingest_upload_to_raw(validated, paths.raw_parquet)
    ingest_sec = time.perf_counter() - t_ingest0
    assert ingest.row_count == 1_000_000

    t_prof0 = time.perf_counter()
    raw_profile, raw_health = profile_parquet(
        paths.raw_parquet,
        workspace_id=ws_id,
        dataset_name=parquet_path.name,
        source_format="parquet",
        dataset_version_hash=ingest.raw_version_hash,
        file_size_bytes=validated.file_size_bytes,
        encoding=validated.encoding,
    )
    profile_sec = time.perf_counter() - t_prof0
    rss_after_profile = _rss_mb()

    recipe = generate_default_recipe(raw_profile, raw_health)
    t_clean0 = time.perf_counter()
    final_recipe, _, _ = apply_recipe_atomic(
        paths,
        recipe,
        dataset_name=parquet_path.name,
        source_format="parquet",
        file_size_bytes=validated.file_size_bytes,
        encoding=validated.encoding,
        sheet_name=None,
        raw_profile=raw_profile,
        raw_health=raw_health,
        reprofile=False,
    )
    clean_sec = time.perf_counter() - t_clean0
    rss_end = _rss_mb()

    print(
        f"\n[STRESS 1M PARQUET] ingest={ingest_sec:.3f}s "
        f"profile={profile_sec:.3f}s clean_remat={clean_sec:.3f}s "
        f"rss_start={rss_start:.1f}MB rss_prof={rss_after_profile:.1f}MB rss_end={rss_end:.1f}MB "
        f"rows={raw_profile.row_count} dupes={raw_profile.duplicate_row_count} "
        f"after_rows={final_recipe.diff_summary.rows_after if final_recipe.diff_summary else -1}"
    )

    assert raw_profile.row_count == 1_000_000
    assert raw_profile.duplicate_row_count > 0
    assert profile_sec < 5.0, f"1M-row profiling took {profile_sec:.2f}s (SLA < 5.0s)"
    assert clean_sec < 2.0, f"1M-row cleaning materialization took {clean_sec:.2f}s (SLA < 2.0s)"


@pytest.mark.skipif(
    not (BENCH_DIR / "stress_ecommerce_1m.csv").is_file(),
    reason="1M-row stress CSV not generated (run scripts/generate_benchmarks.py).",
)
def test_stress_1m_csv_streaming_ingestion(tmp_path: Path) -> None:
    csv_path = BENCH_DIR / "stress_ecommerce_1m.csv"
    assert csv_path.is_file(), "Run scripts/generate_benchmarks.py first."

    ws_id = generate_workspace_id()
    paths = WorkspacePaths.for_workspace(tmp_path / "workspaces", ws_id)
    paths.ensure_dirs()

    rss_start = _rss_mb()
    t0 = time.perf_counter()
    validated = validate_local_file(
        csv_path,
        csv_path.name,
        paths.staging_dir,
        max_bytes=250 * 1024 * 1024,
    )
    ingest = ingest_upload_to_raw(validated, paths.raw_parquet)
    ingest_sec = time.perf_counter() - t0
    rss_end = _rss_mb()

    print(
        f"\n[STRESS 1M CSV] ingest={ingest_sec:.3f}s "
        f"rss_start={rss_start:.1f}MB rss_end={rss_end:.1f}MB "
        f"rows={ingest.row_count} cols={ingest.column_count}"
    )
    assert ingest.row_count == 1_000_000
    assert ingest.column_count == 11
