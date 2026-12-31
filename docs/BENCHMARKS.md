# APEX BI — 1,000,000-Row Stress Benchmark Report

**Generated:** 2026-12-31 15:49 UTC  
**Datasets:** `stress_ecommerce_1m.parquet` (17.23 MB, 1,000,000 rows) & `stress_ecommerce_1m.csv` (68.19 MB, 1,000,000 rows)

---

## 1. Environment

| Component | Version / Spec |
| :--- | :--- |
| Operating System | Windows-11-10.0.26300-SP0 |
| CPU Logical Cores | 12 |
| System RAM | 15.2 GB |
| Python | 3.13.16 |
| DuckDB | 2.0.1 |
| Polars | 2.2.0 |
| Next.js | 16.5.3 (Turbopack) |

---

## 2. Measured End-to-End Results (1,000,000 Rows)

| Workload Stage | Measured Time | Target SLA | Process RSS After Stage |
| :--- | ---: | :--- | ---: |
| Parquet 1M Ingestion → `raw.parquet` | **0.125 s** | < 2.0 s | 243.0 MB |
| CSV 1M Ingestion → `raw.parquet` | **0.257 s** | < 5.0 s | 414.9 MB |
| Full Vectorized Profiling + Health Score | **0.754 s** | < 5.0 s | 803.7 MB |
| Atomic Cleaning Re-Materialization | **1.063 s** | < 2.0 s | 1121.2 MB |
| Cross-Filter SQL **P50** (20 uncached runs) | **87.11 ms** | < 150 ms | 1134.0 MB |
| Cross-Filter SQL **P95** (20 uncached runs) | **102.39 ms** | < 250 ms | 1134.0 MB |
| Cross-Filter SQL **P99** (20 uncached runs) | **114.50 ms** | — | 1134.0 MB |
| What-If Simulation (`195,992` rows, `exact_algebraic`) | **649.32 ms** | — | 1134.0 MB peak |

### Row & Data Health Outcomes
- Raw Rows: **1,000,000** → Cleaned Rows: **990,000**
- Health Score: **99.0** (`A`) → **99.2** (`A`)
- Process Baseline RSS: **87.6 MB** | Peak Observed RSS: **1134.0 MB**
- Reproduction command: `uv run --directory apps/api python ../../scripts/run_benchmark_1m.py`
