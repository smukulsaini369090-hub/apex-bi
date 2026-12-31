"""Real-time What-If Scenario Simulator with exact algebraic & empirical OLS modes."""

from __future__ import annotations

import math
import time
import uuid

import numpy as np
import polars as pl

from contracts.models import (
    DatasetProfile,
    GlobalFilter,
    LineageMeta,
    SimulationDriverInfo,
    SimulationDriverInput,
    SimulationGranularity,
    SimulationKpiDelta,
    SimulationMode,
    SimulationResult,
    SimulationSeriesPoint,
)
from engine.errors import InvalidRequestError
from engine.sql_sandbox import load_filtered_polars_df
from engine.storage import WorkspacePaths, load_workspace_meta, open_ephemeral_duckdb, utc_now_iso

_MAX_SIM_ROWS = 200_000
_ALLOWED_GRANULARITIES = {"day", "week", "month", "quarter"}

_PRICE_TOKENS = ("unit_price", "price", "rate", "arpu")
_QTY_TOKENS = ("quantity", "qty", "units", "volume", "orders", "seats")
_DISC_TOKENS = ("discount_rate", "discount_pct", "discount")
_REV_TOKENS = ("gross_revenue", "net_revenue", "revenue", "sales", "mrr", "income", "amount")
_COST_TOKENS = ("unit_cost", "total_cost", "cogs", "cost", "expense")
_PROFIT_TOKENS = ("gross_profit", "net_profit", "profit", "margin_abs")


def _pretty_label(name: str) -> str:
    return name.replace("_", " ").strip().title()


def _match_col(candidates: list[str], tokens: tuple[str, ...]) -> str | None:
    lower_map = {c.lower(): c for c in candidates}
    for tok in tokens:
        if tok in lower_map:
            return lower_map[tok]
    for tok in tokens:
        for low, orig in lower_map.items():
            if tok in low:
                return orig
    return None


def _to_float_array(series: pl.Series) -> np.ndarray:
    if series.dtype.is_numeric():
        return series.cast(pl.Float64, strict=False).fill_null(np.nan).to_numpy()
    out: list[float] = []
    for v in series.to_list():
        if isinstance(v, bool) or v is None:
            out.append(math.nan)
        elif isinstance(v, (int, float)):
            out.append(float(v))
        else:
            s = str(v).strip().rstrip("%").replace(",", "").replace("$", "")
            try:
                out.append(float(s))
            except ValueError:
                out.append(math.nan)
    return np.asarray(out, dtype=float)


def _formula_matches(predicted: np.ndarray, actual: np.ndarray) -> bool:
    mask = np.isfinite(predicted) & np.isfinite(actual) & (np.abs(actual) > 1e-6)
    if int(mask.sum()) < 5:
        return False
    rel_err = np.abs(predicted[mask] - actual[mask]) / np.abs(actual[mask])
    return float(np.median(rel_err)) <= 0.02 and float(np.mean(rel_err <= 0.05)) >= 0.90


def _bucket_date_str(val: object, granularity: SimulationGranularity) -> str | None:
    if val is None:
        return None
    s = str(val)[:10]
    if len(s) < 7 or s[4] != "-":
        return None
    year = s[:4]
    month = int(s[5:7]) if s[5:7].isdigit() else 1
    if granularity == "day" and len(s) == 10:
        return s
    if granularity == "quarter":
        q_month = ((month - 1) // 3) * 3 + 1
        return f"{year}-{q_month:02d}-01"
    if granularity == "week" and len(s) == 10:
        try:
            from datetime import date, timedelta

            d = date.fromisoformat(s)
            monday = d - timedelta(days=d.weekday())
            return monday.isoformat()
        except ValueError:
            return f"{year}-{month:02d}-01"
    return f"{year}-{month:02d}-01"


def run_what_if_simulation(
    paths: WorkspacePaths,
    *,
    target_metric: str | None = None,
    time_column: str | None = None,
    granularity: SimulationGranularity = "month",
    driver_inputs: list[SimulationDriverInput] | None = None,
    active_filters: list[GlobalFilter] | None = None,
) -> SimulationResult:
    """Compute baseline vs. simulated KPIs and curves in Polars/NumPy (<150ms target)."""
    t0 = time.perf_counter()
    if granularity not in _ALLOWED_GRANULARITIES:
        raise InvalidRequestError(f"Unsupported granularity '{granularity}'.")

    with open_ephemeral_duckdb(paths, view="cleaned", memory_limit_mb=256) as conn:
        valid_cols = {str(r[0]) for r in conn.execute("DESCRIBE dataset_cleaned").fetchall()}

    if target_metric and target_metric not in valid_cols:
        raise InvalidRequestError(
            f"Unknown target metric '{target_metric}'.",
            code="invalid_metric_column",
        )
    if time_column and time_column not in valid_cols:
        raise InvalidRequestError(
            f"Unknown time column '{time_column}'.",
            code="invalid_time_column",
        )
    inputs = driver_inputs or []
    for inp in inputs:
        if inp.column not in valid_cols:
            raise InvalidRequestError(
                f"Unknown driver column '{inp.column}'.",
                code="invalid_driver_column",
            )

    meta = load_workspace_meta(paths)
    profile_json = meta.get("profile_cleaned_json") or meta["profile_raw_json"]
    profile = DatasetProfile.model_validate_json(str(profile_json))

    numeric_cols = [
        c.name
        for c in profile.columns
        if c.numeric_stats is not None
        and not c.name.endswith("__is_outlier")
        and c.name in valid_cols
        and c.semantic_type != "identifier"
    ]
    if not numeric_cols:
        raise InvalidRequestError(
            "No numeric columns are available for What-If simulation.",
            status_code=422,
            code="insufficient_numeric_columns",
        )

    chosen_target = target_metric or _match_col(numeric_cols, _REV_TOKENS) or numeric_cols[0]
    chosen_time = time_column or (
        profile.primary_time_column if profile.primary_time_column in valid_cols else None
    )

    load_cols = list(numeric_cols)
    if chosen_time and chosen_time not in load_cols:
        load_cols.append(chosen_time)

    df, rows_scanned, version_hash = load_filtered_polars_df(
        paths,
        columns=load_cols,
        active_filters=active_filters or [],
        max_rows=_MAX_SIM_ROWS,
    )
    if df.height < 2:
        raise InvalidRequestError(
            "At least 2 matching rows are required for What-If simulation.",
            status_code=422,
            code="insufficient_rows",
        )

    arrays: dict[str, np.ndarray] = {c: _to_float_array(df[c]) for c in numeric_cols}
    y_raw = arrays[chosen_target]
    valid_y = np.isfinite(y_raw)
    if int(valid_y.sum()) < 2:
        raise InvalidRequestError(
            f"Target metric '{chosen_target}' has fewer than 2 numeric values.",
            status_code=422,
            code="insufficient_rows",
        )

    delta_map: dict[str, float] = {d.column: float(d.delta_pct) for d in inputs}
    other_cols = [c for c in numeric_cols if c != chosen_target]

    price_col = _match_col(other_cols, _PRICE_TOKENS)
    qty_col = _match_col(other_cols, _QTY_TOKENS)
    disc_col = _match_col(other_cols, _DISC_TOKENS)
    rev_col = _match_col(other_cols, _REV_TOKENS)
    cost_col = _match_col(other_cols, _COST_TOKENS)

    sim_mode: SimulationMode = "empirical_elasticity"
    formula_desc = ""
    driver_infos: list[SimulationDriverInfo] = []
    y_base = np.where(valid_y, y_raw, 0.0)
    y_sim = y_base.copy()

    # Check exact algebraic formulas first.
    if price_col and qty_col and disc_col:
        p_arr = np.where(np.isfinite(arrays[price_col]), arrays[price_col], 0.0)
        q_arr = np.where(np.isfinite(arrays[qty_col]), arrays[qty_col], 0.0)
        d_raw = np.where(np.isfinite(arrays[disc_col]), arrays[disc_col], 0.0)
        d_scale = 100.0 if float(np.nanmax(d_raw)) > 1.5 else 1.0
        d_frac = np.clip(d_raw / d_scale, 0.0, 0.99)
        pred = p_arr * q_arr * (1.0 - d_frac)
        if _formula_matches(pred[valid_y], y_base[valid_y]):
            sim_mode = "exact_algebraic"
            p_delta = delta_map.get(price_col, 0.0)
            q_delta = delta_map.get(qty_col, 0.0)
            d_delta = delta_map.get(disc_col, 0.0)
            p_sim = p_arr * (1.0 + p_delta / 100.0)
            q_sim = q_arr * (1.0 + q_delta / 100.0)
            d_sim = np.clip(d_frac * (1.0 + d_delta / 100.0), 0.0, 0.99)
            sim_formula = p_sim * q_sim * (1.0 - d_sim)
            # Apply exact multiplicative ratio so zero-delta sliders always yield exact 0% change
            # even when dirty/outlier target rows diverge slightly from the accounting identity.
            ratio = np.divide(sim_formula, pred, out=np.ones_like(pred), where=np.abs(pred) > 1e-6)
            y_sim = np.where(valid_y, y_base * ratio, 0.0)
            mean_d_frac = float(np.mean(d_frac[valid_y]))
            disc_elasticity = -mean_d_frac / max(1.0 - mean_d_frac, 0.05)
            formula_desc = f"{chosen_target} = {price_col} * {qty_col} * (1 - {disc_col})"
            driver_infos = [
                SimulationDriverInfo(
                    column=price_col,
                    label=_pretty_label(price_col),
                    baseline_mean=round(float(np.mean(p_arr[valid_y])), 4),
                    elasticity=1.0,
                    role="multiplicative",
                    current_delta_pct=p_delta,
                ),
                SimulationDriverInfo(
                    column=qty_col,
                    label=_pretty_label(qty_col),
                    baseline_mean=round(float(np.mean(q_arr[valid_y])), 4),
                    elasticity=1.0,
                    role="multiplicative",
                    current_delta_pct=q_delta,
                ),
                SimulationDriverInfo(
                    column=disc_col,
                    label=_pretty_label(disc_col),
                    baseline_mean=round(float(np.mean(d_raw[valid_y])), 4),
                    elasticity=round(disc_elasticity, 4),
                    role="discount",
                    current_delta_pct=d_delta,
                ),
            ]

    if sim_mode != "exact_algebraic" and price_col and qty_col:
        p_arr = np.where(np.isfinite(arrays[price_col]), arrays[price_col], 0.0)
        q_arr = np.where(np.isfinite(arrays[qty_col]), arrays[qty_col], 0.0)
        pred = p_arr * q_arr
        if _formula_matches(pred[valid_y], y_base[valid_y]):
            sim_mode = "exact_algebraic"
            p_delta = delta_map.get(price_col, 0.0)
            q_delta = delta_map.get(qty_col, 0.0)
            sim_formula = (p_arr * (1.0 + p_delta / 100.0)) * (q_arr * (1.0 + q_delta / 100.0))
            ratio = np.divide(sim_formula, pred, out=np.ones_like(pred), where=np.abs(pred) > 1e-6)
            y_sim = np.where(valid_y, y_base * ratio, 0.0)
            formula_desc = f"{chosen_target} = {price_col} * {qty_col}"
            driver_infos = [
                SimulationDriverInfo(
                    column=price_col,
                    label=_pretty_label(price_col),
                    baseline_mean=round(float(np.mean(p_arr[valid_y])), 4),
                    elasticity=1.0,
                    role="multiplicative",
                    current_delta_pct=p_delta,
                ),
                SimulationDriverInfo(
                    column=qty_col,
                    label=_pretty_label(qty_col),
                    baseline_mean=round(float(np.mean(q_arr[valid_y])), 4),
                    elasticity=1.0,
                    role="multiplicative",
                    current_delta_pct=q_delta,
                ),
            ]

    if (
        sim_mode != "exact_algebraic"
        and rev_col
        and cost_col
        and any(tok in chosen_target.lower() for tok in _PROFIT_TOKENS)
    ):
        r_arr = np.where(np.isfinite(arrays[rev_col]), arrays[rev_col], 0.0)
        c_arr = np.where(np.isfinite(arrays[cost_col]), arrays[cost_col], 0.0)
        pred = r_arr - c_arr
        if _formula_matches(pred[valid_y], y_base[valid_y]):
            sim_mode = "exact_algebraic"
            r_delta = delta_map.get(rev_col, 0.0)
            c_delta = delta_map.get(cost_col, 0.0)
            y_sim = np.where(
                valid_y,
                y_base + r_arr * (r_delta / 100.0) - c_arr * (c_delta / 100.0),
                0.0,
            )
            r_sum = float(np.sum(r_arr[valid_y]))
            c_sum = float(np.sum(c_arr[valid_y]))
            p_sum = float(np.sum(y_base[valid_y])) or 1.0
            formula_desc = f"{chosen_target} = {rev_col} - {cost_col}"
            driver_infos = [
                SimulationDriverInfo(
                    column=rev_col,
                    label=_pretty_label(rev_col),
                    baseline_mean=round(float(np.mean(r_arr[valid_y])), 4),
                    elasticity=round(r_sum / p_sum, 4),
                    role="additive_revenue",
                    current_delta_pct=r_delta,
                ),
                SimulationDriverInfo(
                    column=cost_col,
                    label=_pretty_label(cost_col),
                    baseline_mean=round(float(np.mean(c_arr[valid_y])), 4),
                    elasticity=round(-c_sum / p_sum, 4),
                    role="additive_cost",
                    current_delta_pct=c_delta,
                ),
            ]

    if sim_mode == "empirical_elasticity":
        # Pick up to 4 non-constant numeric driver columns.
        cand_drivers: list[str] = []
        for col in list(delta_map.keys()) + other_cols:
            if col == chosen_target or col in cand_drivers or col not in arrays:
                continue
            arr = arrays[col][valid_y]
            finite = arr[np.isfinite(arr)]
            if len(finite) >= 5 and float(np.std(finite)) > 1e-12:
                cand_drivers.append(col)
            if len(cand_drivers) >= 4:
                break

        if not cand_drivers:
            raise InvalidRequestError(
                "No varying numeric driver columns found for empirical elasticity simulation.",
                status_code=422,
                code="insufficient_drivers",
            )

        x_cols: list[np.ndarray] = []
        means: list[float] = []
        for col in cand_drivers:
            col_arr = arrays[col][valid_y]
            med = float(np.nanmedian(col_arr))
            filled = np.where(np.isfinite(col_arr), col_arr, med)
            x_cols.append(filled)
            means.append(float(np.mean(filled)))

        design = np.column_stack([np.ones(int(valid_y.sum()), dtype=float), *x_cols])
        y_vec = y_base[valid_y]
        beta, *_ = np.linalg.lstsq(design, y_vec, rcond=None)
        y_mean = float(np.mean(y_vec))
        delta_vec = np.zeros_like(y_vec)
        terms: list[str] = []

        for idx, col in enumerate(cand_drivers):
            coef = float(beta[idx + 1]) if math.isfinite(float(beta[idx + 1])) else 0.0
            d_pct = delta_map.get(col, 0.0)
            elast = (coef * means[idx] / y_mean) if abs(y_mean) > 1e-9 else 0.0
            delta_vec += coef * x_cols[idx] * (d_pct / 100.0)
            terms.append(f"{coef:+.3f}*{col}")
            driver_infos.append(
                SimulationDriverInfo(
                    column=col,
                    label=_pretty_label(col),
                    baseline_mean=round(means[idx], 4),
                    elasticity=round(elast, 4),
                    role="empirical",
                    current_delta_pct=d_pct,
                )
            )

        y_sim_valid = y_vec + delta_vec
        y_sim = np.zeros_like(y_base)
        y_sim[valid_y] = y_sim_valid
        formula_desc = f"OLS empirical delta({chosen_target}) = " + " ".join(terms)

    base_total = round(float(np.sum(y_base[valid_y])), 4)
    sim_total = round(float(np.sum(y_sim[valid_y])), 4)
    delta_total = round(sim_total - base_total, 4)
    delta_total_pct = (
        round((delta_total / abs(base_total)) * 100.0, 2) if abs(base_total) > 1e-9 else None
    )

    count_valid = max(1, int(valid_y.sum()))
    base_avg = round(base_total / count_valid, 4)
    sim_avg = round(sim_total / count_valid, 4)
    delta_avg = round(sim_avg - base_avg, 4)
    delta_avg_pct = round((delta_avg / abs(base_avg)) * 100.0, 2) if abs(base_avg) > 1e-9 else None

    kpis = [
        SimulationKpiDelta(
            metric=f"{chosen_target}_total",
            label=f"Total {_pretty_label(chosen_target)}",
            baseline=base_total,
            simulated=sim_total,
            delta_abs=delta_total,
            delta_pct=delta_total_pct,
        ),
        SimulationKpiDelta(
            metric=f"{chosen_target}_avg",
            label=f"Mean {_pretty_label(chosen_target)}",
            baseline=base_avg,
            simulated=sim_avg,
            delta_abs=delta_avg,
            delta_pct=delta_avg_pct,
        ),
    ]

    # Build aligned baseline vs. simulated trend curves via Polars group_by.
    series_points: list[SimulationSeriesPoint] = []
    if chosen_time and chosen_time in df.columns:
        raw_dates = df[chosen_time].to_list()
        buckets = [_bucket_date_str(v, granularity) for v in raw_dates]
        ts_df = pl.DataFrame(
            {
                "bucket": buckets,
                "baseline": y_base.tolist(),
                "simulated": y_sim.tolist(),
            }
        ).filter(pl.col("bucket").is_not_null())
        if ts_df.height > 0:
            agg = (
                ts_df.group_by("bucket")
                .agg(
                    pl.col("baseline").sum().alias("baseline"),
                    pl.col("simulated").sum().alias("simulated"),
                )
                .sort("bucket")
            )
            for row in agg.iter_rows(named=True):
                series_points.append(
                    SimulationSeriesPoint(
                        timestamp=str(row["bucket"]),
                        baseline=round(float(row["baseline"]), 4),
                        simulated=round(float(row["simulated"]), 4),
                    )
                )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    lineage = LineageMeta(
        query_id=f"q_sim_{uuid.uuid4().hex[:10]}",
        engine="polars",
        code=f"{formula_desc} | drivers={ {d.column: d.current_delta_pct for d in driver_infos} }",
        code_language="python",
        rows_scanned=rows_scanned,
        rows_returned=len(series_points),
        nulls_excluded=int(df.height - int(valid_y.sum())),
        execution_ms=elapsed_ms,
        dataset_version_hash=version_hash,
        cache_hit=False,
        executed_at=utc_now_iso(),
    )

    return SimulationResult(
        simulation_id=f"sim_{uuid.uuid4().hex[:10]}",
        workspace_id=paths.workspace_id,
        target_metric=chosen_target,
        simulation_mode=sim_mode,
        formula_description=formula_desc,
        drivers=driver_infos,
        kpis=kpis,
        series=series_points,
        row_count=int(valid_y.sum()),
        execution_ms=elapsed_ms,
        lineage=lineage,
    )
