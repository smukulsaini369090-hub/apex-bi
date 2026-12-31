"""Executive exports: pure-Python PDF (ReportLab), 16:9 PPTX, high-DPI charts, & safe data."""

from __future__ import annotations

import csv
import io
import math
import re
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape

import matplotlib
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from openpyxl import Workbook
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image as RLImage,
)
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from contracts.models import (
    AnomalyPoint,
    ChartSpec,
    DashboardSpec,
    DataHealthReport,
    DatasetProfile,
    GlobalFilter,
    KPISpec,
    LineageMeta,
    TargetView,
)
from engine.errors import InvalidRequestError
from engine.sql_sandbox import load_filtered_polars_df
from engine.storage import (
    WorkspacePaths,
    load_dashboard_spec,
    load_pinned_widgets,
    load_workspace_meta,
)

matplotlib.use("Agg")

# Porcelain Light print-safe palette (colorblind-safe categorical slots).
_INK = "#14151A"
_INK_MUTED = "#5A5F6D"
_CANVAS = "#FAF9F6"
_WHITE = "#FFFFFF"
_BORDER = "#E6E4DD"
_ACCENT = "#0B7285"
_SUCCESS = "#0CA678"
_DANGER = "#C92A2A"
_WARNING = "#D97706"
_SERIES_COLORS = ["#0B7285", "#0CA678", "#D97706", "#C92A2A", "#6741D9", "#1971C2"]

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_UNSAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_MAX_EXPORT_ROWS = 250_000


def neutralize_spreadsheet_cell(value: object) -> object:
    """Neutralize Excel/Sheets formula injection on string cells starting with triggers."""
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def build_content_disposition(stem: str, ext: str) -> str:
    """Build RFC 5987 sanitized Content-Disposition header value."""
    clean_stem = _UNSAFE_FILENAME_RE.sub("_", stem.strip()).strip("._-")
    if not clean_stem:
        clean_stem = "apex_bi_export"
    clean_stem = clean_stem[:72]
    safe_ext = re.sub(r"[^a-z0-9]+", "", ext.lower()) or "bin"
    ascii_name = f"{clean_stem}.{safe_ext}"
    utf8_name = quote(ascii_name, safe=".-_")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{utf8_name}"


def _format_kpi_value(kpi: KPISpec) -> str:
    val = kpi.value
    if val is None:
        return "—"
    if isinstance(val, str):
        return val
    if not math.isfinite(val):
        return "—"
    fmt = kpi.value_format
    if fmt == "currency":
        sym = "$"
        if kpi.currency_code == "INR":
            sym = "₹"
        elif kpi.currency_code == "EUR":
            sym = "€"
        elif kpi.currency_code == "GBP":
            sym = "£"
        if abs(val) >= 1_000_000:
            return f"{sym}{val / 1_000_000:,.2f}M"
        if abs(val) >= 10_000:
            return f"{sym}{val / 1_000:,.1f}K"
        return f"{sym}{val:,.2f}"
    if fmt == "percentage":
        return f"{val:.2f}%"
    if fmt == "compact_number":
        if abs(val) >= 1_000_000:
            return f"{val / 1_000_000:,.2f}M"
        if abs(val) >= 1_000:
            return f"{val / 1_000:,.1f}K"
    return f"{val:,.2f}" if abs(val) % 1 else f"{int(val):,}"


def _to_float(val: object) -> float:
    if isinstance(val, bool) or val is None:
        return 0.0
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else 0.0
    try:
        f = float(str(val).replace(",", ""))
        return f if math.isfinite(f) else 0.0
    except ValueError:
        return 0.0


def render_chart_png(spec: ChartSpec, *, width_px: int = 1100, height_px: int = 520) -> bytes:
    """Render any canonical ChartSpec headlessly to high-DPI PNG via matplotlib Agg."""
    dpi = 160
    fig = Figure(figsize=(width_px / dpi, height_px / dpi), dpi=dpi, facecolor=_WHITE)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.set_facecolor(_WHITE)

    rows = spec.data or []
    x_field = spec.x_axis.field
    labels = [str(r.get(x_field, ""))[:22] for r in rows[:32]]
    xs = np.arange(len(labels))
    primary_field = spec.series[0].field if spec.series else x_field

    if not rows:
        ax.text(
            0.5,
            0.5,
            "No verified rows returned for this chart.",
            ha="center",
            va="center",
            fontsize=10,
            color=_INK_MUTED,
            transform=ax.transAxes,
        )
        ax.set_axis_off()
    elif spec.chart_type in ("line", "area", "kpi_sparkline"):
        for idx, s in enumerate(spec.series):
            vals = [_to_float(r.get(s.field)) for r in rows[:32]]
            color = _SERIES_COLORS[idx % len(_SERIES_COLORS)]
            ax.plot(xs, vals, color=color, linewidth=2.0, marker="o", markersize=3, label=s.label)
            if spec.chart_type in ("area", "kpi_sparkline"):
                ax.fill_between(xs, vals, color=color, alpha=0.14)
        if len(spec.series) > 1:
            ax.legend(frameon=False, fontsize=8, loc="upper right")
    elif spec.chart_type == "waterfall":
        deltas = [_to_float(r.get(primary_field)) for r in rows[:32]]
        bottoms: list[float] = []
        heights: list[float] = []
        bar_colors: list[str] = []
        running = 0.0
        for d in deltas:
            if d >= 0:
                bottoms.append(running)
                heights.append(d)
                bar_colors.append(_SUCCESS)
            else:
                bottoms.append(running + d)
                heights.append(abs(d))
                bar_colors.append(_DANGER)
            running += d
        ax.bar(xs, heights, bottom=bottoms, color=bar_colors, width=0.62, edgecolor=_WHITE)
        ax.axhline(0, color=_BORDER, linewidth=0.9)
    elif spec.chart_type == "stacked_bar":
        bottom = np.zeros(len(labels), dtype=float)
        for idx, s in enumerate(spec.series):
            vals = np.asarray([_to_float(r.get(s.field)) for r in rows[:32]], dtype=float)
            color = _SERIES_COLORS[idx % len(_SERIES_COLORS)]
            ax.bar(xs, vals, bottom=bottom, color=color, width=0.62, label=s.label)
            bottom += vals
        if len(spec.series) > 1:
            ax.legend(frameon=False, fontsize=8, loc="upper right")
    elif spec.chart_type == "combo_dual_axis":
        s0 = spec.series[0]
        v0 = [_to_float(r.get(s0.field)) for r in rows[:32]]
        ax.bar(xs, v0, color=_SERIES_COLORS[0], width=0.58, alpha=0.88, label=s0.label)
        if len(spec.series) > 1:
            ax2 = ax.twinx()
            s1 = spec.series[1]
            v1 = [_to_float(r.get(s1.field)) for r in rows[:32]]
            ax2.plot(xs, v1, color=_SERIES_COLORS[2], linewidth=2.0, marker="o", markersize=3)
            ax2.spines["top"].set_visible(False)
            ax2.spines["left"].set_visible(False)
            ax2.spines["right"].set_color(_BORDER)
            ax2.tick_params(colors=_INK_MUTED, labelsize=7)
    elif spec.chart_type == "scatter":
        xv = [_to_float(r.get(x_field)) for r in rows[:200]]
        yv = [_to_float(r.get(primary_field)) for r in rows[:200]]
        ax.scatter(xv, yv, color=_ACCENT, alpha=0.72, s=22)
    elif spec.chart_type == "heatmap":
        y_field = spec.y_axes[0].field if spec.y_axes else primary_field
        x_u = list(dict.fromkeys(str(r.get(x_field, "")) for r in rows))[:12]
        y_u = list(dict.fromkeys(str(r.get(y_field, "")) for r in rows))[:12]
        mat = np.zeros((max(1, len(y_u)), max(1, len(x_u))), dtype=float)
        for r in rows:
            xi = str(r.get(x_field, ""))
            yi = str(r.get(y_field, ""))
            if xi in x_u and yi in y_u:
                mat[y_u.index(yi), x_u.index(xi)] = _to_float(r.get(primary_field))
        ax.imshow(mat, aspect="auto", cmap="GnBu")
        ax.set_xticks(np.arange(len(x_u)))
        ax.set_xticklabels([v[:10] for v in x_u], fontsize=7, rotation=25, ha="right")
        ax.set_yticks(np.arange(len(y_u)))
        ax.set_yticklabels([v[:12] for v in y_u], fontsize=7)
    else:
        # bar, funnel, treemap, boxplot rendered as crisp horizontal/vertical ordered bars.
        vals = [_to_float(r.get(primary_field)) for r in rows[:20]]
        lbls = [str(r.get(x_field, ""))[:24] for r in rows[:20]]
        if spec.chart_type == "funnel":
            pairs = sorted(zip(lbls, vals, strict=True), key=lambda p: p[1], reverse=True)
            lbls = [p[0] for p in pairs]
            vals = [p[1] for p in pairs]
            y_pos = np.arange(len(lbls))[::-1]
            ax.barh(y_pos, vals, color=_SERIES_COLORS[: len(lbls)] or [_ACCENT], height=0.66)
            ax.set_yticks(y_pos)
            ax.set_yticklabels(lbls, fontsize=8, color=_INK)
        else:
            x_sub = np.arange(len(lbls))
            bar_cols = [_SERIES_COLORS[i % len(_SERIES_COLORS)] for i in range(len(lbls))]
            ax.bar(x_sub, vals, color=bar_cols, width=0.62)
            ax.set_xticks(x_sub)
            ax.set_xticklabels(lbls, fontsize=7, rotation=25, ha="right", color=_INK_MUTED)

    if rows and spec.chart_type not in (
        "scatter",
        "heatmap",
        "funnel",
        "bar",
        "treemap",
        "boxplot",
    ):
        step = max(1, len(labels) // 8)
        ax.set_xticks(xs[::step])
        ax.set_xticklabels(labels[::step], fontsize=7, rotation=25, ha="right", color=_INK_MUTED)

    if rows and spec.chart_type not in ("heatmap",):
        ax.grid(axis="y", color=_BORDER, linestyle="--", linewidth=0.6, alpha=0.8)
        ax.set_axisbelow(True)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(_BORDER)
        ax.spines["bottom"].set_color(_BORDER)
        ax.tick_params(colors=_INK_MUTED, labelsize=7.5)

    ax.set_title(spec.title, fontsize=10.5, fontweight="bold", color=_INK, loc="left", pad=10)
    fig.tight_layout(pad=1.2)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, facecolor=_WHITE)
    return buf.getvalue()


def _load_export_context(
    paths: WorkspacePaths,
) -> tuple[
    str,
    str,
    DatasetProfile,
    DataHealthReport,
    DashboardSpec | None,
    list[ChartSpec],
]:
    meta = load_workspace_meta(paths)
    dataset_name = str(meta["dataset_name"])
    version_hash = str(meta.get("cleaned_version_hash") or meta["raw_version_hash"])
    profile = DatasetProfile.model_validate_json(
        str(meta.get("profile_cleaned_json") or meta["profile_raw_json"])
    )
    health = DataHealthReport.model_validate_json(
        str(meta.get("health_cleaned_json") or meta["health_raw_json"])
    )
    dash_row = load_dashboard_spec(paths)
    dashboard = (
        DashboardSpec.model_validate_json(str(dash_row["dashboard_json"])) if dash_row else None
    )
    pinned = [ChartSpec.model_validate_json(raw) for raw in load_pinned_widgets(paths)]
    return dataset_name, version_hash, profile, health, dashboard, pinned


def _collect_lineage_entries(
    dashboard: DashboardSpec | None,
    pinned: list[ChartSpec],
) -> list[tuple[str, LineageMeta]]:
    entries: list[tuple[str, LineageMeta]] = []
    if dashboard:
        for kpi in dashboard.kpis:
            if kpi.lineage is not None:
                entries.append((f"KPI: {kpi.title}", kpi.lineage))
        for chart in dashboard.charts:
            if chart.lineage is not None:
                entries.append((f"Chart: {chart.title}", chart.lineage))
    for chart in pinned:
        if chart.lineage is not None:
            entries.append((f"Pinned: {chart.title}", chart.lineage))
    return entries


def build_pdf_report(
    paths: WorkspacePaths,
    *,
    anomalies: list[AnomalyPoint] | None = None,
) -> tuple[bytes, str]:
    """Generate a multi-page institutional Porcelain Light boardroom PDF report."""
    dataset_name, version_hash, profile, health, dashboard, pinned = _load_export_context(paths)
    all_charts = [*(dashboard.charts if dashboard else []), *pinned]
    lineage_entries = _collect_lineage_entries(dashboard, pinned)
    report_title = dashboard.title if dashboard else f"{dataset_name} — Executive Report"
    domain_label = (dashboard.domain if dashboard else "generic").upper()
    generated_ts = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        leftMargin=0.55 * inch,
        rightMargin=0.55 * inch,
        title=report_title,
        author="APEX BI",
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle(
        "ApexH1",
        parent=styles["Heading1"],
        fontSize=20,
        leading=24,
        textColor=colors.HexColor(_INK),
        spaceAfter=6,
    )
    h2 = ParagraphStyle(
        "ApexH2",
        parent=styles["Heading2"],
        fontSize=12.5,
        leading=16,
        textColor=colors.HexColor(_INK),
        spaceBefore=12,
        spaceAfter=6,
    )
    body = ParagraphStyle(
        "ApexBody",
        parent=styles["Normal"],
        fontSize=9.2,
        leading=13.5,
        textColor=colors.HexColor(_INK),
    )
    muted = ParagraphStyle(
        "ApexMuted",
        parent=styles["Normal"],
        fontSize=8,
        leading=11,
        textColor=colors.HexColor(_INK_MUTED),
    )
    mono = ParagraphStyle(
        "ApexMono",
        parent=styles["Normal"],
        fontName="Courier",
        fontSize=6.7,
        leading=8.8,
        textColor=colors.HexColor(_INK),
    )

    story: list[object] = []

    # Cover header block
    cover_tbl = Table(
        [
            [
                Paragraph(
                    f"<b>APEX BI</b> · EXECUTIVE ANALYTICS BRIEF<br/>"
                    f"<font size=8 color='{_INK_MUTED}'>{xml_escape(domain_label)} DOMAIN · "
                    f"VERIFIED DETERMINISTIC COMPUTE</font>",
                    muted,
                )
            ]
        ],
        colWidths=[7.4 * inch],
    )
    cover_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(_CANVAS)),
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor(_BORDER)),
                ("LINEBEFORE", (0, 0), (0, -1), 3.0, colors.HexColor(_ACCENT)),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.append(cover_tbl)
    story.append(Spacer(1, 14))
    story.append(Paragraph(xml_escape(report_title), h1))
    story.append(
        Paragraph(
            f"Dataset: <b>{xml_escape(dataset_name)}</b> · "
            f"Rows: <b>{profile.row_count:,}</b> · Columns: <b>{profile.column_count}</b> · "
            f"Generated: {xml_escape(generated_ts)}<br/>"
            f"Version Hash: <font name='Courier' size=7.5>{xml_escape(version_hash)}</font>",
            muted,
        )
    )
    story.append(Spacer(1, 12))

    if dashboard and dashboard.executive_summary:
        story.append(Paragraph("Executive Summary", h2))
        story.append(Paragraph(xml_escape(dashboard.executive_summary), body))
        story.append(Spacer(1, 8))

    # Data Health 5-dimension table
    story.append(
        Paragraph(
            f"Data Health Score: {health.overall_score:.1f}/100 (Grade {xml_escape(health.grade)})",
            h2,
        )
    )
    health_rows: list[list[object]] = [["Dimension", "Score", "Weight", "Summary"]]
    for d in health.dimensions:
        health_rows.append(
            [
                d.name.title(),
                f"{d.score:.1f}",
                f"{round(d.weight * 100)}%",
                Paragraph(xml_escape(d.summary), body),
            ]
        )
    h_tbl = Table(health_rows, colWidths=[1.35 * inch, 0.75 * inch, 0.75 * inch, 4.55 * inch])
    h_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(_CANVAS)),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor(_INK_MUTED)),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8),
                ("FONTSIZE", (0, 1), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor(_BORDER)),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(h_tbl)

    # Verified KPI grid
    if dashboard and dashboard.kpis:
        story.append(Spacer(1, 10))
        story.append(Paragraph("Verified Key Performance Indicators", h2))
        kpi_cells: list[list[object]] = []
        row_buf: list[object] = []
        for kpi in dashboard.kpis:
            delta_str = ""
            if kpi.delta_pct is not None:
                arrow = "+" if kpi.delta_pct >= 0 else ""
                delta_str = (
                    f"<br/><font size=7.5 color='{_INK_MUTED}'>{arrow}{kpi.delta_pct:.2f}%</font>"
                )
            row_buf.append(
                Paragraph(
                    f"<font size=7.5 color='{_INK_MUTED}'>{xml_escape(kpi.title.upper())}</font>"
                    f"<br/><font size=13 color='{_INK}'>"
                    f"<b>{xml_escape(_format_kpi_value(kpi))}</b></font>"
                    f"{delta_str}",
                    body,
                )
            )
            if len(row_buf) == 3:
                kpi_cells.append(row_buf)
                row_buf = []
        if row_buf:
            while len(row_buf) < 3:
                row_buf.append(Paragraph("", body))
            kpi_cells.append(row_buf)
        k_tbl = Table(kpi_cells, colWidths=[2.46 * inch] * 3)
        k_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(_WHITE)),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor(_BORDER)),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor(_BORDER)),
                    ("LEFTPADDING", (0, 0), (-1, -1), 9),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(k_tbl)

    # Charts pages
    if all_charts:
        story.append(PageBreak())
        story.append(Paragraph("Verified Charts & Visual Telemetry", h2))
        for chart in all_charts:
            png_bytes = render_chart_png(chart, width_px=1120, height_px=470)
            img = RLImage(io.BytesIO(png_bytes), width=7.3 * inch, height=3.06 * inch)
            story.append(img)
            if chart.lineage:
                story.append(
                    Paragraph(
                        f"Lineage: <font name='Courier'>{xml_escape(chart.lineage.query_id)}</font>"
                        f" · {chart.lineage.engine.upper()} · "
                        f"{chart.lineage.rows_scanned:,} rows scanned · "
                        f"{chart.lineage.execution_ms:.1f} ms",
                        muted,
                    )
                )
            story.append(Spacer(1, 10))

    # Optional Anomaly highlights
    if anomalies:
        story.append(Paragraph("Detected Anomaly Highlights", h2))
        a_rows: list[list[object]] = [
            ["Period / Label", "Metric", "Observed", "Expected", "Severity"]
        ]
        for a in anomalies[:12]:
            a_rows.append(
                [
                    xml_escape(a.timestamp or a.dimension_label or a.anomaly_id),
                    xml_escape(a.metric_column),
                    f"{a.observed_value:,.2f}",
                    f"{a.expected_value:,.2f}",
                    a.severity.upper(),
                ]
            )
        a_tbl = Table(
            a_rows, colWidths=[1.8 * inch, 1.5 * inch, 1.25 * inch, 1.25 * inch, 1.6 * inch]
        )
        a_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(_CANVAS)),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor(_BORDER)),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(a_tbl)

    # Data Lineage Appendix
    story.append(PageBreak())
    story.append(Paragraph("Appendix — Verifiable Data Lineage & SQL", h2))
    if not lineage_entries:
        story.append(
            Paragraph(
                "No dashboard queries have been executed yet. Generate an autonomous dashboard "
                "to populate query lineage entries.",
                muted,
            )
        )
    else:
        lin_rows: list[list[object]] = [["Element", "Query ID", "Rows / ms", "Executed Query"]]
        for label, lin in lineage_entries[:30]:
            sql_snippet = lin.code[:280] + ("..." if len(lin.code) > 280 else "")
            lin_rows.append(
                [
                    Paragraph(xml_escape(label), muted),
                    Paragraph(
                        f"<font name='Courier' size=6.5>{xml_escape(lin.query_id)}</font>", mono
                    ),
                    Paragraph(f"{lin.rows_scanned:,} / {lin.execution_ms:.1f}ms", muted),
                    Paragraph(xml_escape(sql_snippet), mono),
                ]
            )
        l_tbl = Table(lin_rows, colWidths=[1.5 * inch, 1.15 * inch, 0.95 * inch, 3.8 * inch])
        l_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(_CANVAS)),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 7.8),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor(_BORDER)),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(l_tbl)

    def _draw_footer(canvas_obj: object, doc_obj: object) -> None:
        c = canvas_obj
        c.saveState()  # type: ignore[attr-defined]
        c.setFont("Helvetica", 7.5)  # type: ignore[attr-defined]
        c.setFillColor(colors.HexColor(_INK_MUTED))  # type: ignore[attr-defined]
        c.drawString(  # type: ignore[attr-defined]
            0.55 * inch,
            0.32 * inch,
            f"APEX BI · Verified Local Analytics · {version_hash[:12]}",
        )
        c.drawRightString(  # type: ignore[attr-defined]
            letter[0] - 0.55 * inch,
            0.32 * inch,
            f"Page {doc_obj.page}",  # type: ignore[attr-defined]
        )
        c.restoreState()  # type: ignore[attr-defined]

    doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
    return buf.getvalue(), build_content_disposition(f"{dataset_name}_executive_report", "pdf")


def _rgb(hex_color: str) -> RGBColor:
    h = hex_color.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _set_slide_bg(slide: object, hex_color: str) -> None:
    bg = slide.background  # type: ignore[attr-defined]
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = _rgb(hex_color)


def build_pptx_deck(
    paths: WorkspacePaths,
    *,
    anomalies: list[AnomalyPoint] | None = None,
) -> tuple[bytes, str]:
    """Generate a 16:9 widescreen institutional PowerPoint executive deck."""
    dataset_name, version_hash, profile, health, dashboard, pinned = _load_export_context(paths)
    all_charts = [*(dashboard.charts if dashboard else []), *pinned]
    lineage_entries = _collect_lineage_entries(dashboard, pinned)
    deck_title = dashboard.title if dashboard else f"{dataset_name} — Executive Deck"
    domain_label = (dashboard.domain if dashboard else "generic").upper()
    generated_ts = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # Slide 1: Title Slide
    s1 = prs.slides.add_slide(blank)
    _set_slide_bg(s1, _CANVAS)
    tb = s1.shapes.add_textbox(Inches(0.9), Inches(1.8), Inches(11.5), Inches(1.8))
    tf = tb.text_frame
    tf.word_wrap = True
    p0 = tf.paragraphs[0]
    p0.text = f"APEX BI  ·  {domain_label} EXECUTIVE BRIEFING"
    p0.font.size = Pt(12)
    p0.font.bold = True
    p0.font.color.rgb = _rgb(_ACCENT)

    p1 = tf.add_paragraph()
    p1.text = deck_title
    p1.font.size = Pt(40)
    p1.font.bold = True
    p1.font.color.rgb = _rgb(_INK)
    p1.space_before = Pt(14)

    tb_meta = s1.shapes.add_textbox(Inches(0.9), Inches(4.5), Inches(11.5), Inches(1.2))
    tfm = tb_meta.text_frame
    tfm.word_wrap = True
    pm = tfm.paragraphs[0]
    pm.text = (
        f"Dataset: {dataset_name}  |  Rows: {profile.row_count:,}  |  "
        f"Health Score: {health.overall_score:.1f}/100 ({health.grade})"
    )
    pm.font.size = Pt(15)
    pm.font.color.rgb = _rgb(_INK_MUTED)
    pm2 = tfm.add_paragraph()
    pm2.text = f"Generated: {generated_ts}  |  Version Hash: {version_hash[:16]}…"
    pm2.font.size = Pt(11)
    pm2.font.color.rgb = _rgb(_INK_MUTED)
    pm2.space_before = Pt(8)

    # Slide 2: Executive Summary & Data Health
    s2 = prs.slides.add_slide(blank)
    _set_slide_bg(s2, _WHITE)
    t2 = s2.shapes.add_textbox(Inches(0.7), Inches(0.45), Inches(11.8), Inches(0.6))
    tp2 = t2.text_frame.paragraphs[0]
    tp2.text = "Executive Summary & Data Health"
    tp2.font.size = Pt(26)
    tp2.font.bold = True
    tp2.font.color.rgb = _rgb(_INK)

    sum_box = s2.shapes.add_textbox(Inches(0.7), Inches(1.25), Inches(11.8), Inches(1.4))
    stf = sum_box.text_frame
    stf.word_wrap = True
    sp = stf.paragraphs[0]
    sp.text = (
        dashboard.executive_summary
        if dashboard and dashboard.executive_summary
        else (
            f"Cleaned dataset contains {profile.row_count:,} verified rows across "
            f"{profile.column_count} columns with Data Health Score "
            f"{health.overall_score:.1f}/100 (Grade {health.grade})."
        )
    )
    sp.font.size = Pt(15)
    sp.font.color.rgb = _rgb(_INK)

    h_tbl = s2.shapes.add_table(
        len(health.dimensions) + 1, 4, Inches(0.7), Inches(3.0), Inches(11.9), Inches(3.6)
    ).table
    headers = ["Dimension", "Score", "Weight", "Summary"]
    for c_idx, h_text in enumerate(headers):
        cell = h_tbl.cell(0, c_idx)
        cell.text = h_text
        cell.fill.solid()
        cell.fill.fore_color.rgb = _rgb(_CANVAS)
        cell.text_frame.paragraphs[0].font.bold = True
        cell.text_frame.paragraphs[0].font.size = Pt(12)
        cell.text_frame.paragraphs[0].font.color.rgb = _rgb(_INK_MUTED)
    for r_idx, d in enumerate(health.dimensions, 1):
        vals = [d.name.title(), f"{d.score:.1f}", f"{round(d.weight * 100)}%", d.summary]
        for c_idx, v in enumerate(vals):
            cell = h_tbl.cell(r_idx, c_idx)
            cell.text = v
            cell.text_frame.paragraphs[0].font.size = Pt(11.5)
            cell.text_frame.paragraphs[0].font.color.rgb = _rgb(_INK)

    # Slide 3: KPI Overview
    if dashboard and dashboard.kpis:
        s3 = prs.slides.add_slide(blank)
        _set_slide_bg(s3, _CANVAS)
        t3 = s3.shapes.add_textbox(Inches(0.7), Inches(0.45), Inches(11.8), Inches(0.6))
        tp3 = t3.text_frame.paragraphs[0]
        tp3.text = "Verified KPI Overview"
        tp3.font.size = Pt(26)
        tp3.font.bold = True
        tp3.font.color.rgb = _rgb(_INK)

        for idx, kpi in enumerate(dashboard.kpis[:6]):
            col = idx % 3
            row = idx // 3
            left = Inches(0.7 + col * 4.05)
            top = Inches(1.45 + row * 2.55)
            card = s3.shapes.add_shape(1, left, top, Inches(3.8), Inches(2.15))  # RECTANGLE
            card.fill.solid()
            card.fill.fore_color.rgb = _rgb(_WHITE)
            card.line.color.rgb = _rgb(_BORDER)
            tfc = card.text_frame
            tfc.word_wrap = True
            tfc.margin_left = Inches(0.22)
            tfc.margin_top = Inches(0.2)
            p_lbl = tfc.paragraphs[0]
            p_lbl.text = kpi.title.upper()
            p_lbl.font.size = Pt(10.5)
            p_lbl.font.bold = True
            p_lbl.font.color.rgb = _rgb(_INK_MUTED)
            p_val = tfc.add_paragraph()
            p_val.text = _format_kpi_value(kpi)
            p_val.font.size = Pt(32)
            p_val.font.bold = True
            p_val.font.color.rgb = _rgb(_INK)
            p_val.space_before = Pt(12)
            if kpi.delta_pct is not None:
                p_d = tfc.add_paragraph()
                sign = "+" if kpi.delta_pct >= 0 else ""
                p_d.text = f"{sign}{kpi.delta_pct:.2f}% vs prior"
                p_d.font.size = Pt(12)
                p_d.font.color.rgb = _rgb(_SUCCESS if kpi.delta_pct >= 0 else _DANGER)
                p_d.space_before = Pt(6)

    # Chart slides (1 per key chart)
    for chart in all_charts[:10]:
        sc = prs.slides.add_slide(blank)
        _set_slide_bg(sc, _WHITE)
        tc = sc.shapes.add_textbox(Inches(0.7), Inches(0.4), Inches(11.8), Inches(0.65))
        tpc = tc.text_frame.paragraphs[0]
        tpc.text = chart.title
        tpc.font.size = Pt(22)
        tpc.font.bold = True
        tpc.font.color.rgb = _rgb(_INK)
        if chart.subtitle:
            sub = tc.text_frame.add_paragraph()
            sub.text = chart.subtitle
            sub.font.size = Pt(11.5)
            sub.font.color.rgb = _rgb(_INK_MUTED)

        png = render_chart_png(chart, width_px=1320, height_px=580)
        sc.shapes.add_picture(io.BytesIO(png), Inches(0.7), Inches(1.25), width=Inches(11.9))

        ft = sc.shapes.add_textbox(Inches(0.7), Inches(6.75), Inches(11.9), Inches(0.45))
        pf = ft.text_frame.paragraphs[0]
        pf.alignment = PP_ALIGN.LEFT
        if chart.lineage:
            pf.text = (
                f"Lineage: {chart.lineage.query_id}  |  {chart.lineage.engine.upper()}  |  "
                f"{chart.lineage.rows_scanned:,} rows  |  {chart.lineage.execution_ms:.1f} ms"
            )
        else:
            pf.text = "APEX BI Verified Visualization"
        pf.font.size = Pt(9.5)
        pf.font.color.rgb = _rgb(_INK_MUTED)

    # Optional Anomaly Slide
    if anomalies:
        sa = prs.slides.add_slide(blank)
        _set_slide_bg(sa, _WHITE)
        ta = sa.shapes.add_textbox(Inches(0.7), Inches(0.45), Inches(11.8), Inches(0.6))
        tpa = ta.text_frame.paragraphs[0]
        tpa.text = "Anomaly Highlights"
        tpa.font.size = Pt(24)
        tpa.font.bold = True
        tpa.font.color.rgb = _rgb(_INK)

        atbl = sa.shapes.add_table(
            min(len(anomalies), 10) + 1, 5, Inches(0.7), Inches(1.3), Inches(11.9), Inches(5.1)
        ).table
        for c_idx, hdr in enumerate(
            ["Period / Label", "Metric", "Observed", "Expected", "Severity"]
        ):
            cell = atbl.cell(0, c_idx)
            cell.text = hdr
            cell.fill.solid()
            cell.fill.fore_color.rgb = _rgb(_CANVAS)
            cell.text_frame.paragraphs[0].font.bold = True
            cell.text_frame.paragraphs[0].font.size = Pt(11)
        for r_idx, a in enumerate(anomalies[:10], 1):
            vals = [
                a.timestamp or a.dimension_label or a.anomaly_id,
                a.metric_column,
                f"{a.observed_value:,.2f}",
                f"{a.expected_value:,.2f}",
                a.severity.upper(),
            ]
            for c_idx, v in enumerate(vals):
                cell = atbl.cell(r_idx, c_idx)
                cell.text = v
                cell.text_frame.paragraphs[0].font.size = Pt(10.5)

    # Final Slide: Data Lineage Appendix
    sl = prs.slides.add_slide(blank)
    _set_slide_bg(sl, _WHITE)
    tl = sl.shapes.add_textbox(Inches(0.7), Inches(0.4), Inches(11.8), Inches(0.6))
    tpl = tl.text_frame.paragraphs[0]
    tpl.text = "Appendix — Verifiable Data Lineage"
    tpl.font.size = Pt(22)
    tpl.font.bold = True
    tpl.font.color.rgb = _rgb(_INK)

    show_entries = lineage_entries[:12]
    if show_entries:
        ltbl = sl.shapes.add_table(
            len(show_entries) + 1, 4, Inches(0.7), Inches(1.15), Inches(11.9), Inches(5.7)
        ).table
        for c_idx, hdr in enumerate(["Element", "Query ID", "Rows / ms", "SQL Snippet"]):
            cell = ltbl.cell(0, c_idx)
            cell.text = hdr
            cell.fill.solid()
            cell.fill.fore_color.rgb = _rgb(_CANVAS)
            cell.text_frame.paragraphs[0].font.bold = True
            cell.text_frame.paragraphs[0].font.size = Pt(10)
        for r_idx, (label, lin) in enumerate(show_entries, 1):
            snippet = lin.code[:115] + ("..." if len(lin.code) > 115 else "")
            for c_idx, v in enumerate(
                [
                    label[:36],
                    lin.query_id,
                    f"{lin.rows_scanned:,} / {lin.execution_ms:.1f}ms",
                    snippet,
                ]
            ):
                cell = ltbl.cell(r_idx, c_idx)
                cell.text = v
                cell.text_frame.paragraphs[0].font.size = Pt(8.5)
    else:
        nb = sl.shapes.add_textbox(Inches(0.7), Inches(1.5), Inches(11.5), Inches(1.0))
        nb.text_frame.paragraphs[0].text = "No executed dashboard queries persisted yet."
        nb.text_frame.paragraphs[0].font.color.rgb = _rgb(_INK_MUTED)

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue(), build_content_disposition(f"{dataset_name}_executive_deck", "pptx")


def export_dataset_bytes(
    paths: WorkspacePaths,
    *,
    fmt: Literal["csv", "xlsx", "parquet"],
    target_view: TargetView = "dataset_cleaned",
    active_filters: list[GlobalFilter] | None = None,
) -> tuple[bytes, str, str]:
    """Export filtered dataset to CSV/XLSX (formula-injection neutralized) or Zstd Parquet."""
    meta = load_workspace_meta(paths)
    dataset_name = str(meta["dataset_name"])
    suffix = "cleaned" if target_view == "dataset_cleaned" else "raw"

    df, _scanned, _vhash = load_filtered_polars_df(
        paths,
        columns=None,
        target_view=target_view,
        active_filters=active_filters or [],
        max_rows=_MAX_EXPORT_ROWS,
    )

    if fmt == "parquet":
        buf = io.BytesIO()
        df.write_parquet(buf, compression="zstd")
        return (
            buf.getvalue(),
            "application/octet-stream",
            build_content_disposition(f"{dataset_name}_{suffix}", "parquet"),
        )

    safe_headers = [str(neutralize_spreadsheet_cell(col)) for col in df.columns]

    if fmt == "csv":
        s_buf = io.StringIO()
        writer = csv.writer(s_buf, lineterminator="\n")
        writer.writerow(safe_headers)
        for row in df.iter_rows(named=False):
            writer.writerow([neutralize_spreadsheet_cell(v) for v in row])
        return (
            s_buf.getvalue().encode("utf-8"),
            "text/csv; charset=utf-8",
            build_content_disposition(f"{dataset_name}_{suffix}", "csv"),
        )

    if fmt == "xlsx":
        wb = Workbook(write_only=True)
        ws = wb.create_sheet(title="Data")
        ws.append(safe_headers)
        for row in df.iter_rows(named=False):
            ws.append([neutralize_spreadsheet_cell(v) for v in row])
        x_buf = io.BytesIO()
        wb.save(x_buf)
        return (
            x_buf.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            build_content_disposition(f"{dataset_name}_{suffix}", "xlsx"),
        )

    raise InvalidRequestError(f"Unsupported export format '{fmt}'.", code="invalid_export_format")
