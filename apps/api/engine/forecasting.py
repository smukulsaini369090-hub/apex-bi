"""Deterministic time-series forecasting with zero-leakage holdout backtesting."""

from __future__ import annotations

import calendar
import math
import time
import uuid
import warnings
from datetime import date, timedelta
from typing import Literal

import numpy as np
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX

from contracts.models import (
    ForecastBacktest,
    ForecastModel,
    ForecastPoint,
    ForecastResult,
    GlobalFilter,
    LineageMeta,
    QueryRequest,
    TimeSeriesPoint,
)
from engine.errors import InvalidRequestError
from engine.sql_sandbox import execute_sandboxed_sql
from engine.storage import WorkspacePaths, open_ephemeral_duckdb, utc_now_iso

ForecastGranularity = Literal["day", "week", "month", "quarter"]

_ALLOWED_GRANULARITIES: dict[str, int] = {
    "day": 7,
    "week": 4,
    "month": 12,
    "quarter": 4,
}
_Z_80 = 1.2815515655446004
_Z_95 = 1.959963984540054
_MIN_BUCKETS = 6


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _safe_float(val: object, fallback: float = 0.0) -> float:
    if isinstance(val, bool) or val is None:
        return fallback
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else fallback
    if isinstance(val, str):
        try:
            f = float(val)
            return f if math.isfinite(f) else fallback
        except ValueError:
            return fallback
    return fallback


def _add_months(dt: date, months: int) -> date:
    total_month = (dt.month - 1) + months
    year = dt.year + total_month // 12
    month = total_month % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(dt.day, last_day))


def _advance_bucket(last_iso: str, granularity: ForecastGranularity, step: int) -> str:
    base = date.fromisoformat(last_iso[:10])
    if granularity == "day":
        return (base + timedelta(days=step)).isoformat()
    if granularity == "week":
        return (base + timedelta(days=7 * step)).isoformat()
    if granularity == "quarter":
        return _add_months(base, 3 * step).isoformat()
    return _add_months(base, step).isoformat()


def _validate_columns(
    paths: WorkspacePaths,
    metric_column: str,
    time_column: str,
    granularity: str,
) -> None:
    if granularity not in _ALLOWED_GRANULARITIES:
        raise InvalidRequestError(
            f"Unsupported granularity '{granularity}'. Allowed: day, week, month, quarter.",
            code="invalid_granularity",
        )
    with open_ephemeral_duckdb(paths, view="cleaned", memory_limit_mb=256) as conn:
        valid_cols = {str(r[0]) for r in conn.execute("DESCRIBE dataset_cleaned").fetchall()}
    if metric_column not in valid_cols:
        raise InvalidRequestError(
            f"Unknown metric column '{metric_column}'.",
            code="invalid_metric_column",
        )
    if time_column not in valid_cols:
        raise InvalidRequestError(
            f"Unknown time column '{time_column}'.",
            code="invalid_time_column",
        )


def _ols_linear_seasonal(
    y: np.ndarray,
    steps: int,
    seasonal_period: int,
) -> tuple[np.ndarray, np.ndarray]:
    n = len(y)
    t_train = np.arange(n, dtype=float)
    use_seasonal = seasonal_period >= 2 and n >= seasonal_period + 3

    cols_train = [np.ones(n, dtype=float), t_train]
    t_fut = np.arange(n, n + steps, dtype=float)
    cols_fut = [np.ones(steps, dtype=float), t_fut]

    if use_seasonal:
        for s in range(seasonal_period - 1):
            cols_train.append(((t_train % seasonal_period) == s).astype(float))
            cols_fut.append(((t_fut % seasonal_period) == s).astype(float))

    x_train = np.column_stack(cols_train)
    x_fut = np.column_stack(cols_fut)
    beta, *_ = np.linalg.lstsq(x_train, y, rcond=None)
    fitted = x_train @ beta
    preds = x_fut @ beta
    residuals = y - fitted
    return preds, residuals


def _is_sane_forecast(preds: np.ndarray, y: np.ndarray) -> bool:
    if not np.all(np.isfinite(preds)):
        return False
    scale = max(float(np.max(np.abs(y))), 1.0)
    span = max(float(np.ptp(y)), scale * 0.25, 1.0)
    limit = max(scale * 12.0, float(np.max(np.abs(y))) + span * 10.0)
    return float(np.max(np.abs(preds))) <= limit


def _fit_predict(
    y: np.ndarray,
    steps: int,
    seasonal_period: int,
    preferred_model: ForecastModel | None = None,
) -> tuple[ForecastModel, np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None]:
    """Fit selected deterministic model returning (model, preds, residuals, ci80, ci95)."""
    n = len(y)
    if float(np.std(y)) <= 1e-12:
        preds = np.full(steps, float(y[-1]), dtype=float)
        return "naive_drift", preds, np.zeros(n, dtype=float), None, None

    candidates: list[ForecastModel]
    if preferred_model is not None:
        candidates = [preferred_model]
        if preferred_model != "linear_seasonal":
            candidates.append("linear_seasonal")
    elif n >= 2 * seasonal_period and seasonal_period >= 2:
        candidates = ["holt_winters", "sarimax", "linear_seasonal"]
    elif n >= 12:
        candidates = ["sarimax", "linear_seasonal"]
    else:
        candidates = ["linear_seasonal"]

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for model_name in candidates:
            if model_name == "holt_winters" and n >= 2 * seasonal_period and seasonal_period >= 2:
                try:
                    fit = ExponentialSmoothing(
                        y,
                        trend="add",
                        damped_trend=True,
                        seasonal="add",
                        seasonal_periods=seasonal_period,
                        initialization_method="estimated",
                    ).fit(optimized=True)
                    preds = np.asarray(fit.forecast(steps), dtype=float)
                    residuals = np.asarray(fit.resid, dtype=float)
                    if _is_sane_forecast(preds, y) and np.all(np.isfinite(residuals)):
                        return "holt_winters", preds, residuals, None, None
                except Exception:
                    continue

            if model_name == "sarimax" and n >= 12:
                try:
                    fit = SARIMAX(
                        y,
                        order=(1, 1, 1),
                        trend="c",
                        enforce_stationarity=False,
                        enforce_invertibility=False,
                    ).fit(disp=False, maxiter=80)
                    fc = fit.get_forecast(steps=steps)
                    preds = np.asarray(fc.predicted_mean, dtype=float)
                    residuals = np.asarray(fit.resid, dtype=float)
                    if _is_sane_forecast(preds, y) and np.all(np.isfinite(residuals)):
                        ci80 = np.asarray(fc.conf_int(alpha=0.20), dtype=float)
                        ci95 = np.asarray(fc.conf_int(alpha=0.05), dtype=float)
                        if not (np.all(np.isfinite(ci80)) and np.all(np.isfinite(ci95))):
                            ci80, ci95 = None, None
                        return "sarimax", preds, residuals, ci80, ci95
                except Exception:
                    continue

            if model_name == "linear_seasonal":
                preds, residuals = _ols_linear_seasonal(y, steps, seasonal_period)
                if np.all(np.isfinite(preds)) and np.all(np.isfinite(residuals)):
                    return "linear_seasonal", preds, residuals, None, None

    preds = np.full(steps, float(np.mean(y)), dtype=float)
    return "naive_drift", preds, y - float(np.mean(y)), None, None


def _compute_backtest_metrics(
    actual: np.ndarray, predicted: np.ndarray
) -> tuple[float, float, float]:
    errors = actual - predicted
    mae = float(np.mean(np.abs(errors)))
    rmse = float(np.sqrt(np.mean(errors**2)))
    nonzero_mask = np.abs(actual) > 1e-9
    if np.any(nonzero_mask):
        mape = float(np.mean(np.abs(errors[nonzero_mask] / actual[nonzero_mask])) * 100.0)
    else:
        mape = 0.0
    return (
        max(0.0, round(mape, 4)) if math.isfinite(mape) else 0.0,
        max(0.0, round(rmse, 4)) if math.isfinite(rmse) else 0.0,
        max(0.0, round(mae, 4)) if math.isfinite(mae) else 0.0,
    )


def run_time_series_forecast(
    paths: WorkspacePaths,
    *,
    metric_column: str,
    time_column: str,
    granularity: ForecastGranularity = "month",
    horizon_periods: int = 30,
    active_filters: list[GlobalFilter] | None = None,
) -> ForecastResult:
    """Aggregate time-series via DuckDB, backtest out-of-sample, and project with ordered CIs."""
    t0 = time.perf_counter()
    _validate_columns(paths, metric_column, time_column, granularity)
    if horizon_periods < 1 or horizon_periods > 365:
        raise InvalidRequestError(
            "Forecast horizon must be between 1 and 365 periods.",
            code="invalid_horizon",
        )

    m_id = _quote_ident(metric_column)
    t_id = _quote_ident(time_column)
    filters = active_filters or []
    sql = (
        f"SELECT CAST(DATE_TRUNC('{granularity}', TRY_CAST({t_id} AS TIMESTAMP)) AS DATE) "
        f"  AS bucket, "
        f"  ROUND(SUM(TRY_CAST({m_id} AS DOUBLE)), 4) AS value "
        f"FROM dataset_cleaned "
        f"WHERE TRY_CAST({t_id} AS TIMESTAMP) IS NOT NULL "
        f"  AND TRY_CAST({m_id} AS DOUBLE) IS NOT NULL "
        f"GROUP BY bucket ORDER BY bucket ASC"
    )
    agg_res = execute_sandboxed_sql(
        paths,
        QueryRequest(
            workspace_id=paths.workspace_id,
            target_view="dataset_cleaned",
            sql=sql,
            active_filters=filters,
            limit=2000,
            use_cache=True,
        ),
    )

    historical: list[TimeSeriesPoint] = []
    for row in agg_res.rows:
        b = row.get("bucket")
        if b is None:
            continue
        historical.append(
            TimeSeriesPoint(
                timestamp=str(b)[:10],
                value=round(_safe_float(row.get("value")), 4),
            )
        )

    n = len(historical)
    if n < _MIN_BUCKETS:
        raise InvalidRequestError(
            f"At least {_MIN_BUCKETS} valid time buckets are required for forecasting "
            f"(found {n}). Try a finer granularity or clear restrictive filters.",
            status_code=422,
            code="insufficient_time_series",
        )

    y = np.asarray([p.value for p in historical], dtype=float)
    sp = _ALLOWED_GRANULARITIES[granularity]

    # Zero-data-leakage trailing holdout split.
    holdout = min(horizon_periods, max(2, int(n * 0.2)), n - 4)
    holdout = max(1, holdout)
    y_train = y[:-holdout]
    y_test = y[-holdout:]

    chosen_model, bt_preds, _, _, _ = _fit_predict(y_train, holdout, sp)
    mape, rmse, mae = _compute_backtest_metrics(y_test, bt_preds)

    # Refit on full historical series using the selected model (falling back cleanly if needed).
    final_model, fut_preds, residuals, ci80, ci95 = _fit_predict(
        y, horizon_periods, sp, preferred_model=chosen_model
    )

    resid_std = float(np.std(residuals, ddof=1)) if len(residuals) > 1 else 0.0
    sigma = max(resid_std, rmse, abs(float(np.mean(y))) * 0.01, 1e-6)
    last_ts = historical[-1].timestamp

    forecast_points: list[ForecastPoint] = []
    for idx in range(horizon_periods):
        step = idx + 1
        pt = float(fut_preds[idx]) if math.isfinite(float(fut_preds[idx])) else float(y[-1])
        half_80 = _Z_80 * sigma * math.sqrt(step)
        half_95 = _Z_95 * sigma * math.sqrt(step)

        if ci80 is not None and ci95 is not None and idx < len(ci80) and idx < len(ci95):
            lo80_raw = min(float(ci80[idx, 0]), pt)
            hi80_raw = max(float(ci80[idx, 1]), pt)
            lo95_raw = min(float(ci95[idx, 0]), lo80_raw)
            hi95_raw = max(float(ci95[idx, 1]), hi80_raw)
            # Ensure non-degenerate spread if analytical interval collapsed.
            if (hi80_raw - lo80_raw) < 1e-6:
                lo80_raw, hi80_raw = pt - half_80, pt + half_80
                lo95_raw, hi95_raw = pt - half_95, pt + half_95
        else:
            lo80_raw = pt - half_80
            hi80_raw = pt + half_80
            lo95_raw = pt - half_95
            hi95_raw = pt + half_95

        pt_r = round(pt, 4)
        lo80 = min(round(lo80_raw, 4), pt_r)
        hi80 = max(round(hi80_raw, 4), pt_r)
        lo95 = min(round(lo95_raw, 4), lo80)
        hi95 = max(round(hi95_raw, 4), hi80)

        forecast_points.append(
            ForecastPoint(
                timestamp=_advance_bucket(last_ts, granularity, step),
                point=pt_r,
                lower_80=lo80,
                upper_80=hi80,
                lower_95=lo95,
                upper_95=hi95,
            )
        )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    lineage = LineageMeta(
        query_id=f"q_fc_{uuid.uuid4().hex[:10]}",
        engine="statsmodels",
        code=(
            f"{sql}\n# Model: {final_model} | seasonal_periods={sp} | "
            f"holdout={holdout} | horizon={horizon_periods}"
        ),
        code_language="python",
        rows_scanned=agg_res.lineage.rows_scanned,
        rows_returned=len(forecast_points),
        nulls_excluded=agg_res.lineage.nulls_excluded,
        execution_ms=elapsed_ms,
        dataset_version_hash=agg_res.lineage.dataset_version_hash,
        cache_hit=False,
        executed_at=utc_now_iso(),
    )

    return ForecastResult(
        forecast_id=f"fc_{uuid.uuid4().hex[:10]}",
        workspace_id=paths.workspace_id,
        metric_column=metric_column,
        time_column=time_column,
        horizon_periods=horizon_periods,
        model_used=final_model,
        backtest=ForecastBacktest(
            holdout_periods=holdout,
            mape=mape,
            rmse=rmse,
            mae=mae,
        ),
        historical=historical,
        forecast=forecast_points,
        lineage=lineage,
    )
