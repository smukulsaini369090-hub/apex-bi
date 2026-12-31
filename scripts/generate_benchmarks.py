"""Deterministic synthetic dirty & 1M-row stress dataset generator for APEX BI.

Produces reproducible datasets under ``data/benchmarks/``:
  - ``ecommerce_dirty.csv`` (25k rows: mixed dates, currencies, whitespace, dupes,
    nulls, outliers, and synthetic PII columns)
  - ``finance_multisheet.xlsx`` (3 sheets: Ledger, CostCenters, Budgets)
  - ``saas_metrics_dirty.csv`` (10k rows: MRR, ARR, churn, plan tier, anomalies)
  - ``stress_ecommerce_1m.parquet`` & ``stress_ecommerce_1m.csv`` (configurable via --stress-rows)
"""

from __future__ import annotations

import argparse
import csv
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import openpyxl
import polars as pl


def _mixed_date_series(rng: np.random.Generator, n: int, start: date, span_days: int) -> list[str]:
    offsets = rng.integers(0, span_days, size=n)
    fmts = rng.integers(0, 3, size=n)
    out: list[str] = []
    for off, fmt in zip(offsets.tolist(), fmts.tolist(), strict=True):
        d = start + timedelta(days=int(off))
        if fmt == 0:
            out.append(d.isoformat())
        elif fmt == 1:
            out.append(d.strftime("%d/%m/%Y"))
        else:
            out.append(f"{d.isoformat()}T12:30:00Z")
    return out


def generate_ecommerce_dirty(out_dir: Path, seed: int = 42, rows: int = 25_000) -> Path:
    rng = np.random.default_rng(seed)
    regions = np.array(["North", "South", "East", "West", " north ", "SOUTH"])
    categories = np.array(["Electronics", "Apparel", "Home", "Beauty", "Sports"])
    channels = np.array(["Web", "Mobile App", "Marketplace", "Retail"])

    n_base = int(rows * 0.97)
    n_dupes = rows - n_base

    dates = _mixed_date_series(rng, n_base, date(2024, 1, 1), 1000)
    unit_prices = np.round(rng.lognormal(mean=4.1, sigma=0.7, size=n_base), 2)
    quantities = rng.integers(1, 8, size=n_base)
    discounts = np.round(
        rng.choice([0.0, 0.05, 0.1, 0.15, 0.25], size=n_base, p=[0.45, 0.2, 0.2, 0.1, 0.05]), 2
    )
    revenue = np.round(unit_prices * quantities * (1.0 - discounts), 2)

    # Inject extreme numeric outliers & spike anomalies (~0.3%)
    outlier_idx = rng.choice(n_base, size=max(10, int(n_base * 0.003)), replace=False)
    revenue[outlier_idx] = np.round(
        revenue[outlier_idx] * rng.uniform(15.0, 45.0, size=outlier_idx.size), 2
    )

    currencies = rng.choice(["$", "₹", ""], size=n_base, p=[0.55, 0.25, 0.20])
    rev_str: list[str | None] = []
    for idx, (sym, val) in enumerate(zip(currencies.tolist(), revenue.tolist(), strict=True)):
        if idx % 29 == 0:
            rev_str.append(None)
        elif sym:
            rev_str.append(f"{sym}{val:,.2f}")
        else:
            rev_str.append(f"{val:.2f}")

    emails = [None if i % 41 == 0 else f"customer{i % 9000}@example.test" for i in range(n_base)]
    phones = [
        None if i % 37 == 0 else f"+1-555-{100 + (i % 899):03d}-{1000 + (i % 8999):04d}"
        for i in range(n_base)
    ]

    region_vals: list[str | None] = [
        None if i % 53 == 0 else str(r)
        for i, r in enumerate(rng.choice(regions, size=n_base).tolist())
    ]

    df = pl.DataFrame(
        {
            "order_id": [f"ORD-{100000 + i}" for i in range(n_base)],
            "order_date": dates,
            "region": region_vals,
            "category": rng.choice(categories, size=n_base).tolist(),
            "channel": rng.choice(channels, size=n_base).tolist(),
            "quantity": quantities.tolist(),
            "unit_price": unit_prices.tolist(),
            "discount_rate": [f"{int(d * 100)}%" for d in discounts.tolist()],
            "gross_revenue": rev_str,
            "customer_email": emails,
            "customer_phone": phones,
        }
    )

    if n_dupes > 0:
        dupe_indices = rng.integers(0, n_base, size=n_dupes).tolist()
        dupes = df[dupe_indices]
        df = pl.concat([df, dupes], how="vertical")

    out_path = out_dir / "ecommerce_dirty.csv"
    df.write_csv(out_path)
    return out_path


def generate_finance_multisheet(out_dir: Path, seed: int = 42, ledger_rows: int = 5_000) -> Path:
    rng = np.random.default_rng(seed + 1)
    wb = openpyxl.Workbook()

    ws_ledger = wb.active
    assert ws_ledger is not None
    ws_ledger.title = "Ledger"
    ws_ledger.append(
        ["entry_id", "posting_date", "cost_center", "account_type", "amount", "currency", "notes"]
    )
    centers = ["CC-100", "CC-200", "CC-300", "CC-400", " cc-200 ", None]
    accounts = ["Revenue", "COGS", "OpEx", "R&D", "Marketing"]
    base_date = date(2024, 1, 1)
    for i in range(ledger_rows):
        d = base_date + timedelta(days=int(rng.integers(0, 730)))
        amt = float(np.round(rng.normal(loc=18000.0, scale=9500.0), 2))
        if i % 150 == 0:
            amt *= 12.0  # Injected anomaly
        cc = centers[int(rng.integers(0, len(centers)))]
        acct = accounts[int(rng.integers(0, len(accounts)))]
        date_str = d.isoformat() if i % 2 == 0 else d.strftime("%d/%m/%Y")
        amt_str = f"${amt:,.2f}" if i % 3 == 0 else amt
        note = None if i % 19 == 0 else "  Monthly posting  "
        ws_ledger.append([f"JRN-{i + 1:06d}", date_str, cc, acct, amt_str, "USD", note])
        if i > 0 and i % 100 == 0:
            # Inject exact duplicate row
            ws_ledger.append([f"JRN-{i + 1:06d}", date_str, cc, acct, amt_str, "USD", note])

    ws_cc = wb.create_sheet(title="CostCenters")
    ws_cc.append(["cost_center", "department", "region", "owner_email"])
    for code, dept, reg in [
        ("CC-100", "Engineering", "North America"),
        ("CC-200", "Sales", "EMEA"),
        ("CC-300", "Operations", "APAC"),
        ("CC-400", "Finance", "North America"),
    ]:
        ws_cc.append([code, dept, reg, f"{dept.lower()}.owner@example.test"])

    ws_budget = wb.create_sheet(title="Budgets")
    ws_budget.append(["fiscal_quarter", "cost_center", "budget_amount", "forecast_amount"])
    for q in ["2025-Q1", "2025-Q2", "2025-Q3", "2025-Q4", "2026-Q1", "2026-Q2"]:
        for code in ["CC-100", "CC-200", "CC-300", "CC-400"]:
            b = float(np.round(rng.uniform(250_000, 950_000), 2))
            f = float(np.round(b * rng.uniform(0.88, 1.18), 2))
            ws_budget.append([q, code, b, f])

    out_path = out_dir / "finance_multisheet.xlsx"
    wb.save(out_path)
    return out_path


def generate_saas_dirty(out_dir: Path, seed: int = 42, rows: int = 10_000) -> Path:
    rng = np.random.default_rng(seed + 2)
    tiers = np.array(["Starter", "Growth", "Enterprise", "growth "])
    regions = np.array(["US", "EU", "IN", "APAC"])
    dates = _mixed_date_series(rng, rows, date(2024, 1, 1), 1000)
    mrr = np.round(rng.lognormal(mean=5.8, sigma=1.1, size=rows), 2)
    spike_idx = rng.choice(rows, size=25, replace=False)
    mrr[spike_idx] *= 18.0
    churned = rng.choice([True, False], size=rows, p=[0.08, 0.92])
    seats = rng.integers(1, 150, size=rows)

    df = pl.DataFrame(
        {
            "account_id": [f"ACC-{20000 + i}" for i in range(rows)],
            "snapshot_date": dates,
            "plan_tier": rng.choice(tiers, size=rows).tolist(),
            "region": [
                None if i % 47 == 0 else str(r)
                for i, r in enumerate(rng.choice(regions, size=rows).tolist())
            ],
            "seats": seats.tolist(),
            "mrr": [None if i % 61 == 0 else float(v) for i, v in enumerate(mrr.tolist())],
            "arr": np.round(mrr * 12.0, 2).tolist(),
            "churned": churned.tolist(),
            "nps_score": [
                None if i % 13 == 0 else int(v)
                for i, v in enumerate(rng.integers(0, 11, size=rows).tolist())
            ],
        }
    )

    out_path = out_dir / "saas_metrics_dirty.csv"
    df.write_csv(out_path)
    return out_path


def generate_stress_1m(
    out_dir: Path, seed: int = 42, total_rows: int = 1_000_000, chunk_size: int = 200_000
) -> tuple[Path, Path]:
    rng = np.random.default_rng(seed + 3)
    parquet_path = out_dir / "stress_ecommerce_1m.parquet"
    csv_path = out_dir / "stress_ecommerce_1m.csv"

    regions = np.array(["North", "South", "East", "West", "Central"])
    categories = np.array(["Electronics", "Apparel", "Home", "Grocery", "Beauty", "Sports"])
    channels = np.array(["Web", "Mobile", "Retail", "Partner"])
    start_ord = date(2024, 1, 1).toordinal()

    frames: list[pl.DataFrame] = []
    written = 0
    first_csv = True

    with csv_path.open("w", encoding="utf-8", newline="") as f_csv:
        writer = csv.writer(f_csv)
        while written < total_rows:
            batch = min(chunk_size, total_rows - written)
            ids = np.arange(written, written + batch, dtype=np.int64)
            day_offsets = rng.integers(0, 1095, size=batch, dtype=np.int64)
            date_ints = start_ord + day_offsets
            qty = rng.integers(1, 10, size=batch, dtype=np.int32)
            unit_price = np.round(rng.uniform(8.0, 480.0, size=batch), 2)
            unit_cost = np.round(unit_price * rng.uniform(0.45, 0.78, size=batch), 2)
            discount = rng.choice(
                np.array([0.0, 0.05, 0.1, 0.2]), size=batch, p=[0.5, 0.2, 0.2, 0.1]
            )
            revenue = np.round(qty * unit_price * (1.0 - discount), 2)
            profit = np.round(revenue - qty * unit_cost, 2)

            # Inject nulls (~2%) and anomalies (~0.1%)
            rev_series = pl.Series("revenue", revenue)
            null_mask = pl.Series(rng.random(batch) < 0.02)
            anomaly_mask = rng.random(batch) < 0.001
            if np.any(anomaly_mask):
                rev_copy = revenue.copy()
                rev_copy[anomaly_mask] *= 25.0
                rev_series = pl.Series("revenue", rev_copy)
            rev_series = pl.DataFrame({"revenue": rev_series, "m": null_mask}).select(
                pl.when(pl.col("m")).then(None).otherwise(pl.col("revenue")).alias("revenue")
            )["revenue"]

            base_epoch = pl.Series("d", date_ints).cast(pl.Int32)
            order_dates = (base_epoch - 719163).cast(pl.Date)

            chunk_df = pl.DataFrame(
                {
                    "order_id": ids,
                    "order_date": order_dates,
                    "region": regions[rng.integers(0, regions.size, size=batch)],
                    "category": categories[rng.integers(0, categories.size, size=batch)],
                    "channel": channels[rng.integers(0, channels.size, size=batch)],
                    "quantity": qty,
                    "unit_price": unit_price,
                    "unit_cost": unit_cost,
                    "discount_rate": discount,
                    "revenue": rev_series,
                    "profit": profit,
                }
            )

            # Inject ~1% duplicate rows in every chunk
            dup_n = max(1, batch // 100)
            dup_df = chunk_df.head(dup_n)
            chunk_df = pl.concat([chunk_df.slice(0, batch - dup_n), dup_df], how="vertical")

            if first_csv:
                writer.writerow(chunk_df.columns)
                first_csv = False
            f_csv.write(chunk_df.write_csv(include_header=False))
            frames.append(chunk_df)
            written += batch

    full_df = pl.concat(frames, how="vertical")
    full_df.write_parquet(parquet_path, compression="zstd")
    return parquet_path, csv_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate APEX BI synthetic dirty and stress datasets."
    )
    parser.add_argument("--out-dir", type=Path, default=Path("data/benchmarks"))
    parser.add_argument("--stress-rows", type=int, default=1_000_000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    ecom = generate_ecommerce_dirty(out_dir, seed=args.seed)
    fin = generate_finance_multisheet(out_dir, seed=args.seed)
    saas = generate_saas_dirty(out_dir, seed=args.seed)
    p_path, c_path = generate_stress_1m(out_dir, seed=args.seed, total_rows=args.stress_rows)

    elapsed = time.perf_counter() - t0
    for path in (ecom, fin, saas, p_path, c_path):
        size_mb = path.stat().st_size / (1024 * 1024)
        print(f"Generated {path.name} ({size_mb:.2f} MB)")
    print(f"Done in {elapsed:.2f}s -> {out_dir}")


if __name__ == "__main__":
    main()
