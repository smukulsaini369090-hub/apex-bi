"""Deterministic semantic BI SQL validator, division guard & fallback blueprint builder."""

from __future__ import annotations

import math
import re

import sqlglot
from sqlglot import exp

from ai.schemas import ChartBlueprint, DashboardBlueprint, KPIBlueprint
from contracts.models import AxisEncoding, ChartLayout, SeriesEncoding, ValueFormat

_NON_ADDITIVE_NAME_RE = re.compile(
    r"(?:^|[_\s])(rate|ratio|pct|percent|percentage|margin|discount|price|unit_price|"
    r"cost_per|score|rating|age|lat|latitude|lon|lng|longitude|index|rank|year|month|day|"
    r"hour|minute|quarter|week|flag|status)(?:$|[_\s])",
    re.IGNORECASE,
)
_ID_NAME_RE = re.compile(
    r"(?:^|[_\s])(id|uuid|guid|sku|code|zip|zipcode|postal|phone|tel|ssn|account_no|"
    r"order_no|invoice_no|customer_no|row_num|serial)(?:$|[_\s])",
    re.IGNORECASE,
)
_ADDITIVE_NAME_RE = re.compile(
    r"(?:^|[_\s])(revenue|sales|profit|income|loss|cost|expense|budget|spend|amount|"
    r"total|qty|quantity|units|volume|orders|count|mrr|arr|gmv|gross|net|balance|"
    r"payment|fee|tax|subtotal)(?:$|[_\s])",
    re.IGNORECASE,
)


def classify_semantic_role(
    *,
    name: str,
    duckdb_type: str,
    semantic_type: str,
    cardinality_ratio: float,
    distinct_count: int,
    row_count: int,
) -> str:
    """Assign a strict analytical role used to ground LLM SQL and prevent bad SUM math."""
    low_type = duckdb_type.upper()
    is_numeric = any(
        tok in low_type
        for tok in ("INT", "DOUBLE", "FLOAT", "DECIMAL", "NUMERIC", "REAL", "HUGEINT")
    )
    is_temporal = semantic_type == "datetime" or any(
        tok in low_type for tok in ("DATE", "TIME", "TIMESTAMP")
    )
    if is_temporal:
        return "temporal"

    if semantic_type == "identifier" or _ID_NAME_RE.search(name):
        if is_numeric and distinct_count > 10 and cardinality_ratio > 0.25:
            return "identifier"
        if semantic_type == "identifier":
            return "identifier"

    if semantic_type == "boolean" or "BOOL" in low_type:
        return "categorical_dimension"

    if not is_numeric:
        if semantic_type == "free_text" or (
            row_count >= 50 and distinct_count > max(50, int(row_count * 0.4))
        ):
            return "free_text"
        return "categorical_dimension"

    # Numeric columns: carefully separate non-additive rates/prices/years from additive sums.
    if semantic_type == "percentage" or _NON_ADDITIVE_NAME_RE.search(name):
        return "non_additive_measure"
    if _ADDITIVE_NAME_RE.search(name) or semantic_type == "currency":
        return "additive_measure"
    if distinct_count <= 12 and row_count > 100:
        return "categorical_dimension"
    return "additive_measure"


def validate_semantic_sql(
    sql: str,
    *,
    column_roles: dict[str, str],
    value_format: ValueFormat | None = None,
) -> list[str]:
    """Inspect a DuckDB SELECT/WITH AST for semantic BI mistakes (never SUM IDs/rates)."""
    issues: list[str] = []
    try:
        parsed = sqlglot.parse_one(sql, read="duckdb")
    except sqlglot.errors.ParseError:
        return issues

    lower_roles = {k.lower(): (k, v) for k, v in column_roles.items()}

    # 1. Block SUM() over identifier or non-additive measure columns.
    for sum_node in parsed.find_all(exp.Sum):
        cols = list(sum_node.find_all(exp.Column))
        # Allow ratios/arithmetic like SUM(unit_price * quantity) or SUM(a - b).
        if len(cols) > 1:
            continue
        if len(cols) == 1:
            col_name = cols[0].name
            match = lower_roles.get(col_name.lower())
            if match is None:
                continue
            canonical_name, role = match
            if role == "identifier":
                issues.append(
                    f'Semantic math error: do not SUM identifier column "{canonical_name}". '
                    f'Use COUNT(DISTINCT "{canonical_name}") instead.'
                )
            elif role == "non_additive_measure":
                issues.append(
                    f'Semantic math error: do not SUM non-additive column "{canonical_name}" '
                    "(rate/ratio/percent/price/score/year). "
                    f'Use AVG("{canonical_name}"), MEDIAN("{canonical_name}"), '
                    "or a weighted ratio instead."
                )

    # 2. Catch unguarded division (a / b where denominator lacks NULLIF or numeric constant != 0).
    for div_node in parsed.find_all(exp.Div):
        denom = div_node.expression
        if isinstance(denom, exp.Literal) and denom.is_number:
            try:
                if abs(float(denom.this)) < 1e-12:
                    issues.append("Division by literal zero detected. Use NULLIF(denom, 0).")
            except ValueError:
                pass
            continue
        if (
            not denom.find(exp.Nullif)
            and not isinstance(denom, exp.Nullif)
            and denom.find(exp.Column) is not None
        ):
            issues.append(
                "Unguarded division detected without NULLIF(denominator, 0). "
                "Wrap the denominator in NULLIF(..., 0) to prevent division-by-zero."
            )

    # 3. Hint when value_format == 'percentage' looks like SUM() of a non-ratio.
    if value_format == "percentage":
        for sum_node in parsed.find_all(exp.Sum):
            if not any(True for _ in parsed.find_all(exp.Div)):
                cols = list(sum_node.find_all(exp.Column))
                if len(cols) == 1:
                    issues.append(
                        f"Format mismatch: percentage KPI should use AVG() or a ratio with "
                        f'NULLIF(..., 0), not SUM("{cols[0].name}").'
                    )
                    break

    return list(dict.fromkeys(issues))


def rewrite_safe_divisions(sql: str) -> str:
    """AST-rewrite bare column divisions ``a / b`` into ``a / NULLIF(b, 0)`` safely."""
    try:
        parsed = sqlglot.parse_one(sql, read="duckdb")
    except sqlglot.errors.ParseError:
        return sql

    changed = False
    for div_node in list(parsed.find_all(exp.Div)):
        denom = div_node.expression
        if isinstance(denom, exp.Literal) and denom.is_number:
            continue
        if isinstance(denom, exp.Nullif) or denom.find(exp.Nullif) is not None:
            continue
        if denom.find(exp.Column) is not None:
            wrapped = exp.Nullif(this=denom.copy(), expression=exp.Literal.number(0))
            div_node.set("expression", wrapped)
            changed = True

    if not changed:
        return sql
    return parsed.sql(dialect="duckdb")


def has_finite_numeric_rows(rows: list[dict[str, object]]) -> bool:
    """Verify rows contain no NaN or Infinity float values."""
    for row in rows:
        for val in row.values():
            if isinstance(val, float) and not math.isfinite(val):
                return False
    return True


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def build_deterministic_fallback_blueprint(
    *,
    dataset_name: str,
    duckdb_columns: list[dict[str, str]],
    column_roles: dict[str, str],
) -> DashboardBlueprint:
    """Build a 100% real DuckDB safety-floor dashboard when Stage 2 produces 0 valid widgets."""
    kpis: list[KPIBlueprint] = [
        KPIBlueprint(
            kpi_id="kpi_fallback_rows",
            title="Total Records",
            metric_column=None,
            value_format="number",
            sql="SELECT COUNT(*) AS value FROM dataset_cleaned",
            positive_is_good=True,
        )
    ]
    charts: list[ChartBlueprint] = []

    additive_cols = [
        c["name"] for c in duckdb_columns if column_roles.get(c["name"]) == "additive_measure"
    ]
    non_add_cols = [
        c["name"] for c in duckdb_columns if column_roles.get(c["name"]) == "non_additive_measure"
    ]
    cat_cols = [
        c["name"] for c in duckdb_columns if column_roles.get(c["name"]) == "categorical_dimension"
    ]
    time_cols = [c["name"] for c in duckdb_columns if column_roles.get(c["name"]) == "temporal"]
    id_cols = [c["name"] for c in duckdb_columns if column_roles.get(c["name"]) == "identifier"]

    if additive_cols:
        m = additive_cols[0]
        qm = _quote_ident(m)
        kpis.append(
            KPIBlueprint(
                kpi_id="kpi_fallback_sum",
                title=f"Total {m}",
                metric_column=m,
                value_format="number",
                sql=f"SELECT COALESCE(SUM({qm}), 0) AS value FROM dataset_cleaned",
                positive_is_good=True,
            )
        )
    elif non_add_cols:
        m = non_add_cols[0]
        qm = _quote_ident(m)
        kpis.append(
            KPIBlueprint(
                kpi_id="kpi_fallback_avg",
                title=f"Average {m}",
                metric_column=m,
                value_format="number",
                sql=(
                    f"SELECT ROUND(AVG({qm}), 4) AS value "
                    f"FROM dataset_cleaned WHERE {qm} IS NOT NULL"
                ),
                positive_is_good=True,
            )
        )

    if id_cols:
        idc = id_cols[0]
        qid = _quote_ident(idc)
        kpis.append(
            KPIBlueprint(
                kpi_id="kpi_fallback_unique_ids",
                title=f"Unique {idc}",
                metric_column=idc,
                value_format="number",
                sql=f"SELECT COUNT(DISTINCT {qid}) AS value FROM dataset_cleaned",
                positive_is_good=True,
            )
        )
    elif cat_cols:
        cc = cat_cols[0]
        qc = _quote_ident(cc)
        kpis.append(
            KPIBlueprint(
                kpi_id="kpi_fallback_unique_cats",
                title=f"Unique {cc}",
                metric_column=cc,
                value_format="number",
                sql=(
                    f"SELECT COUNT(DISTINCT {qc}) AS value "
                    f"FROM dataset_cleaned WHERE {qc} IS NOT NULL"
                ),
                positive_is_good=True,
            )
        )

    order_idx = 0
    if cat_cols:
        dim = cat_cols[0]
        qd = _quote_ident(dim)
        if additive_cols:
            m = additive_cols[0]
            qm = _quote_ident(m)
            sql_bar = (
                f"SELECT COALESCE(CAST({qd} AS VARCHAR), 'Unspecified') AS category, "
                f"COALESCE(SUM({qm}), 0) AS metric_value "
                f"FROM dataset_cleaned GROUP BY 1 ORDER BY 2 DESC LIMIT 12"
            )
            y_label = f"Total {m}"
        else:
            sql_bar = (
                f"SELECT COALESCE(CAST({qd} AS VARCHAR), 'Unspecified') AS category, "
                f"COUNT(*) AS metric_value "
                f"FROM dataset_cleaned GROUP BY 1 ORDER BY 2 DESC LIMIT 12"
            )
            y_label = "Record Count"
        charts.append(
            ChartBlueprint(
                chart_id="ch_fallback_top_cat",
                title=f"{y_label} by {dim}",
                subtitle="Deterministic safety-floor breakdown from verified DuckDB query",
                chart_type="bar",
                sql=sql_bar,
                x_axis=AxisEncoding(field="category", label=dim, type="category"),
                y_axes=[AxisEncoding(field="metric_value", label=y_label, type="value")],
                series=[
                    SeriesEncoding(
                        field="metric_value",
                        label=y_label,
                        value_format="number",
                        color_slot=1,
                    )
                ],
                cross_filter_column=dim,
                layout=ChartLayout(col_span=6, row_span=3, order=order_idx),
            )
        )
        order_idx += 1

    if time_cols:
        tc = time_cols[0]
        qt = _quote_ident(tc)
        if additive_cols:
            m = additive_cols[0]
            qm = _quote_ident(m)
            sql_ts = (
                f"SELECT CAST(DATE_TRUNC('month', TRY_CAST({qt} AS TIMESTAMP)) AS DATE) AS period, "
                f"COALESCE(SUM({qm}), 0) AS metric_value "
                f"FROM dataset_cleaned WHERE TRY_CAST({qt} AS TIMESTAMP) IS NOT NULL "
                f"GROUP BY 1 ORDER BY 1 ASC LIMIT 120"
            )
            y_label = f"Monthly {m}"
        else:
            sql_ts = (
                f"SELECT CAST(DATE_TRUNC('month', TRY_CAST({qt} AS TIMESTAMP)) AS DATE) AS period, "
                f"COUNT(*) AS metric_value "
                f"FROM dataset_cleaned WHERE TRY_CAST({qt} AS TIMESTAMP) IS NOT NULL "
                f"GROUP BY 1 ORDER BY 1 ASC LIMIT 120"
            )
            y_label = "Monthly Records"
        charts.append(
            ChartBlueprint(
                chart_id="ch_fallback_trend",
                title=f"{y_label} Trend",
                subtitle="Deterministic chronological series from verified DuckDB query",
                chart_type="line",
                sql=sql_ts,
                x_axis=AxisEncoding(field="period", label=tc, type="time"),
                y_axes=[AxisEncoding(field="metric_value", label=y_label, type="value")],
                series=[
                    SeriesEncoding(
                        field="metric_value",
                        label=y_label,
                        value_format="number",
                        color_slot=2,
                    )
                ],
                drill_hierarchy=["year", "quarter", "month", "day"],
                layout=ChartLayout(col_span=6, row_span=3, order=order_idx),
            )
        )

    return DashboardBlueprint(
        title=f"{dataset_name} Overview",
        domain="generic",
        kpis=kpis,
        charts=charts,
    )
