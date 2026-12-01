"""Interactive (Bokeh) timeseries rendering.

Replaces the static matplotlib *pane* with an interactive Bokeh chart while
keeping feature parity with ``plotting_joseph.plot_time_series``:

- One Bokeh figure per panel (each primary variable), in ``var_specs`` order.
- Overlays (``add_to``) are drawn on their parent's figure, optionally on a
  secondary right-hand y axis (``add_second_axis``).
- ``align_zero`` aligns the zero points of the primary and secondary axes as
  the *initial* ranges (the same math as the matplotlib backend; once the user
  zooms/pans, the axes can be moved freely).
- ``compute_corr`` annotates the panel with Pearson/Spearman correlations.
- Threshold bands (``lower_treshold`` / ``upper_treshold`` / percentiles and
  ``apply_shading_to_all``), ``show_seasons`` markers, NaN interpolation
  (``interpolate``) and ``rolling_mean`` transforms are supported.
- All panels of a location share one x-range, so wheel zoom, box zoom, pan and
  reset stay in sync. Hover tooltips show the time and value.

The matplotlib path (``plot_location_timeseries``) remains available for PNG
downloads.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

import bokeh.layouts as bl
import numpy as np
import pandas as pd
from bokeh.models import (
    BoxZoomTool,
    HoverTool,
    Legend,
    LegendItem,
    LinearAxis,
    PanTool,
    Range1d,
    ResetTool,
    WheelZoomTool,
)
from bokeh.plotting import figure

logger = logging.getLogger(__name__)

DEFAULT_HEIGHT = 320
DEFAULT_POINT_SIZE = 10
DEFAULT_POINT_LINEWIDTH = 0.5
_BAND_ALPHA = 0.15


def _inferred_specs(data: pd.DataFrame, time_col: str, location_id_col: str) -> list[dict]:
    """Build default specs like plotting_joseph: one panel per numeric column."""
    exclude = {time_col, location_id_col}
    inferred = [
        c
        for c in data.columns
        if c not in exclude and pd.api.types.is_numeric_dtype(data[c])
    ]
    return [
        {
            "name": v,
            "label": v.replace("_", " ").upper(),
            "color": "royalblue",
        }
        for v in inferred
    ]


def _split_specs(var_specs: list[dict]) -> tuple[list[dict], dict[str, list[dict]]]:
    """Split specs into primary panels and overlays keyed by parent name."""
    panel_specs = []
    overlays_by_parent: dict[str, list[dict]] = {}
    for spec in var_specs:
        parent = spec.get("add_to")
        if parent is None:
            panel_specs.append(spec)
        else:
            overlays_by_parent.setdefault(parent, []).append(spec)
    return panel_specs, overlays_by_parent


def _validate_corr_requests(overlays_by_parent: dict[str, list[dict]]) -> None:
    """Reject multiple corr overlays on one panel (parity with plotting_joseph)."""
    for parent_name, overlay_list in overlays_by_parent.items():
        corr_requests = [s for s in overlay_list if s.get("compute_corr", False)]
        if len(corr_requests) > 1:
            raise ValueError(
                f"Cannot compute correlation for panel '{parent_name}': multiple "
                f"overlays request correlation."
            )
        if len(corr_requests) == 1 and len(overlay_list) > 1:
            raise ValueError(
                f"Cannot compute correlation for panel '{parent_name}': requires "
                f"exactly 2 lines total (1 parent + 1 overlay), but "
                f"{len(overlay_list)} overlays were added."
            )


def _non_nan_segments(time: pd.Series, values: pd.Series):
    """Yield (times, values) arrays for contiguous non-NaN runs of ``values``."""
    values_np = values.to_numpy(dtype=float)
    time_np = time.to_numpy(dtype="datetime64[ns]")
    is_na = np.isnan(values_np)
    i = 0
    n = len(values_np)
    while i < n:
        if is_na[i]:
            i += 1
            continue
        start = i
        while i < n and not is_na[i]:
            i += 1
        yield time_np[start:i], values_np[start:i]


def _threshold_spans(
    time: pd.Series, values: pd.Series, threshold: float, below: bool
) -> list[tuple]:
    """Contiguous (x0, x1) spans where values satisfy the threshold."""
    values_np = values.to_numpy(dtype=float)
    time_np = time.to_numpy(dtype="datetime64[ns]")
    mask = ~np.isnan(values_np) & (
        values_np < threshold if below else values_np > threshold
    )
    spans: list[tuple] = []
    i = 0
    n = len(mask)
    while i < n:
        if mask[i]:
            start = i
            while i < n and mask[i]:
                i += 1
            spans.append((time_np[start], time_np[i - 1]))
        else:
            i += 1
    return spans


def _series_values(b: pd.DataFrame, spec: dict) -> pd.Series:
    """Values for a spec: raw or NaN-interpolated like plotting_joseph."""
    values = b[spec["name"]]
    if spec.get("interpolate", False):
        values = values.interpolate()
    return values


def _apply_transform(b: pd.DataFrame, var: str, transform: dict) -> pd.Series:
    """Apply a named transform (mirror plotting_joseph.apply_transform)."""
    if transform["type"] == "rolling_mean":
        return b[var].rolling(window=transform["window"], center=True).mean()
    raise ValueError(f"Unknown transform type: {transform.get('type')}")


def _aligned_ranges(
    data1_min: float,
    data1_max: float,
    data2_min: float,
    data2_max: float,
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Zero-aligned (ylim1, ylim2) like plotting_joseph._align_axes_zero.

    Returns just the initial ranges; zooming afterwards is free.
    """
    range1 = data1_max - data1_min
    range2 = data2_max - data2_min

    if range1 > 0:
        p1 = abs(data1_min) / range1 if data1_min < 0 < data1_max else None
    else:
        p1 = None
    if range2 > 0:
        p2 = abs(data2_min) / range2 if data2_min < 0 < data2_max else None
    else:
        p2 = None

    if p1 is not None and p2 is not None:
        p = (p1 + p2) / 2
    elif p1 is not None:
        p = p1
    elif p2 is not None:
        p = p2
    else:
        if (data1_min > 0 and data2_min > 0) or (data1_max < 0 and data2_max < 0):
            p = 0.0 if data1_min > 0 and data2_min > 0 else 1.0
        else:
            p = 0.5

    p = min(max(p, 0.01), 0.99)

    range1_final = (
        max(
            abs(data1_min) / p if data1_min < 0 else 0,
            data1_max / (1 - p) if data1_max > 0 else 0,
        )
        * 1.02
    )
    range2_final = (
        max(
            abs(data2_min) / p if data2_min < 0 else 0,
            data2_max / (1 - p) if data2_max > 0 else 0,
        )
        * 1.02
    )
    return (-p * range1_final, (1 - p) * range1_final), (
        -p * range2_final,
        (1 - p) * range2_final,
    )


def _padded_range(data_min: float, data_max: float) -> tuple[float, float]:
    """Data bounds padded by 5%, with a fallback for flat/singular ranges."""
    if (
        data_min is None
        or data_max is None
        or not np.isfinite(data_min)
        or not np.isfinite(data_max)
    ):
        return (0.0, 1.0)
    span = data_max - data_min
    if span <= 0:
        pad = abs(data_max) * 0.05 if data_max != 0 else 0.5
        return (data_min - pad, data_max + pad)
    return (data_min - span * 0.05, data_max + span * 0.05)


def _min_max(values: pd.Series) -> tuple[float, float]:
    finite = values.to_numpy(dtype=float)
    finite = finite[np.isfinite(finite)]
    if finite.size == 0:
        return None, None
    return float(np.min(finite)), float(np.max(finite))


def _axis_bounds(specs: list[dict], b: pd.DataFrame) -> tuple[float, float]:
    """Padded min/max across all series (incl. transforms) of an axis."""
    mins, maxs = [], []
    for spec in specs:
        lo, hi = _min_max(_series_values(b, spec))
        if lo is not None:
            mins.append(lo)
            maxs.append(hi)
        for transform in spec.get("transforms", []):
            t_lo, t_hi = _min_max(_apply_transform(b, spec["name"], transform))
            if t_lo is not None:
                mins.append(t_lo)
                maxs.append(t_hi)
    data_min = min(mins) if mins else None
    data_max = max(maxs) if maxs else None
    return _padded_range(data_min, data_max)


def _add_threshold_bands(
    fig: Any,
    b: pd.DataFrame,
    spec: dict,
    time_col: str,
    axis_bounds: tuple[float, float],
) -> None:
    """Shade bands where the spec's series crosses its thresholds."""
    entries = []
    if spec.get("lower_treshold") is not None:
        value, color = spec["lower_treshold"]
        entries.append((value, color, True))
    if spec.get("upper_treshold") is not None:
        value, color = spec["upper_treshold"]
        entries.append((value, color, False))
    values_np = _series_values(b, spec).to_numpy(dtype=float)
    if spec.get("lower_percentile") is not None:
        pct, color = spec["lower_percentile"]
        entries.append((float(np.nanpercentile(values_np, pct)), color, True))
    if spec.get("upper_percentile") is not None:
        pct, color = spec["upper_percentile"]
        entries.append((float(np.nanpercentile(values_np, pct)), color, False))

    lo, hi = axis_bounds
    time = b[time_col]
    values = _series_values(b, spec)
    for threshold_value, color, below in entries:
        for x0, x1 in _threshold_spans(time, values, threshold_value, below):
            fig.varea(
                x=[x0, x1],
                y1=[lo, lo],
                y2=[hi, hi],
                fill_color=color,
                fill_alpha=_BAND_ALPHA,
                name="threshold_band",
            )


def _var_correlation(b: pd.DataFrame, var1: str, var2: str) -> dict:
    """Pearson/Spearman correlation (mirror plotting_joseph.compute_correlation)."""
    clean = b[[var1, var2]].dropna()
    result = {}
    for method in ("pearson", "spearman"):
        if len(clean) < 3:
            result[method] = np.nan
            continue
        result[method] = clean.corr(method=method).loc[var1, var2]
    return result


def _draw_series(
    fig: Any,
    b: pd.DataFrame,
    spec: dict,
    time_col: str,
    y_range_name: str | None = None,
) -> list[tuple[Any, str]]:
    """Draw one spec's line/points, transforms and seasons on ``fig``.

    Returns ``(renderer, legend_label)`` pairs; callers build the legends so
    second-axis series can get their own right-hand legend.
    """
    var = spec["name"]
    color = spec.get("color", "royalblue")
    label = spec.get("label", var)
    alpha = spec.get("alpha", 1.0)
    line_width = spec.get("line_width", 1.5)
    plotstyle = spec.get("plotstyle", "line")
    point_size = spec.get("point_size", DEFAULT_POINT_SIZE)
    point_linewidth = spec.get("point_linewidth", DEFAULT_POINT_LINEWIDTH)

    values = _series_values(b, spec)
    time = b[time_col]
    size = float(np.sqrt(point_size) * 2)

    entries: list[tuple[Any, str]] = []

    def _axis_kwargs(extra: dict | None = None) -> dict:
        kw: dict = {}
        if y_range_name is not None:
            kw["y_range_name"] = y_range_name
        if extra:
            kw.update(extra)
        return kw

    for t, v in _non_nan_segments(time, values):
        if plotstyle == "line":
            entries.append((fig.line(
                t, v, color=color, line_width=line_width, alpha=alpha,
                **_axis_kwargs(),
            ), label))
        elif plotstyle == "points":
            entries.append((fig.scatter(
                t, v, color=color, size=size, alpha=alpha,
                line_width=point_linewidth, **_axis_kwargs(),
            ), label))
        else:
            entries.append((fig.line(
                t, v, color=color, line_width=line_width, alpha=alpha,
                **_axis_kwargs(),
            ), label))
            entries.append((fig.scatter(
                t, v, color=color, size=size, alpha=alpha * 0.5,
                line_width=point_linewidth, **_axis_kwargs(),
            ), label))

    for transform in spec.get("transforms", []):
        y_t = _apply_transform(b, var, transform)
        transform_label = transform.get("label", transform["type"])
        style = transform.get("style", {})
        for t, v in _non_nan_segments(time, y_t):
            if transform.get("plotstyle", "line") in ("line", "both"):
                entries.append((fig.line(
                    t, v, color=color, line_width=line_width * 0.75,
                    alpha=alpha * 0.9, line_dash="dashed",
                    **_axis_kwargs(style),
                ), transform_label))
            if transform.get("plotstyle", "line") == "points":
                entries.append((fig.scatter(
                    t, v, color=color, size=size, alpha=alpha,
                    **_axis_kwargs(),
                ), transform_label))

    if spec.get("show_seasons", False):
        months = b[time_col].dt.month
        time_np = time.to_numpy(dtype="datetime64[ns]")
        values_np = b[var].to_numpy(dtype=float)
        for mask, season_color, season_label in (
            (months.isin([6, 7, 8]).to_numpy(dtype=bool), "red", "JJA"),
            (months.isin([12, 1, 2]).to_numpy(dtype=bool), "black", "DJF"),
        ):
            if not mask.any():
                continue
            entries.append((fig.scatter(
                time_np[mask], values_np[mask], color=season_color, size=size,
                alpha=0.6, **_axis_kwargs(),
            ), season_label))

    return entries


def _make_legend(entries: list[tuple[Any, str]], location: str) -> Legend:
    """Build a Legend from (renderer, label) pairs, grouping by label."""
    grouped: dict[str, list[Any]] = {}
    ordered: list[str] = []
    for renderer, label in entries:
        if label not in grouped:
            grouped[label] = []
            ordered.append(label)
        grouped[label].append(renderer)
    legend = Legend(
        items=[LegendItem(label=label, renderers=grouped[label]) for label in ordered],
        location=location,
    )
    legend.label_text_font_size = "10pt"
    legend.click_policy = "hide"
    return legend


def _add_corr_annotation(
    fig: Any,
    b: pd.DataFrame,
    primary_name: str,
    overlay_spec: dict,
    primary_bounds: tuple[float, float],
    time_col: str,
) -> None:
    """Annotate a panel with Pearson/Spearman correlation text."""
    corr = _var_correlation(b, primary_name, overlay_spec["name"])
    valid = {
        method: value
        for method, value in corr.items()
        if not np.isnan(value)
    }
    if not valid:
        return
    corr_text = "\n".join(f"{method}: {value:.3f}" for method, value in valid.items())
    time_np = b[time_col].to_numpy(dtype="datetime64[ns]")
    lo, hi = primary_bounds
    x_pos = time_np[len(time_np) // 2]
    y_pos = hi - (hi - lo) * 0.12
    text = fig.text(
        x=x_pos,
        y=y_pos,
        text=[corr_text],
        text_baseline="top",
        text_align="center",
        text_font_size="10pt",
    )
    text.glyph.background_fill_color = "white"
    text.glyph.background_fill_alpha = 0.8


def _panel_figure(
    b: pd.DataFrame,
    panel_spec: dict,
    overlays: list[dict],
    time_col: str,
    location_title: str,
    height: int,
    shared_x_range: Range1d,
    global_band_specs: list[dict] | None = None,
) -> Any:
    """Build one interactive Bokeh figure for a single panel."""
    parent_name = panel_spec["name"]
    primary_specs = [panel_spec]
    secondary_specs = []
    for overlay_spec in overlays:
        if overlay_spec.get("add_second_axis", False):
            secondary_specs.append(overlay_spec)
        else:
            primary_specs.append(overlay_spec)

    bounds_primary = _axis_bounds(primary_specs, b)
    bounds_secondary = _axis_bounds(secondary_specs, b)
    has_secondary = len(secondary_specs) > 0

    wants_align = False
    for overlay_spec in overlays:
        if overlay_spec.get("add_second_axis") and overlay_spec.get("align_zero"):
            wants_align = True
            break
    if wants_align and has_secondary:
        primary_mm = _min_max(_series_values(b, panel_spec))
        secondary_mm = _min_max(_series_values(b, secondary_specs[0]))
        for overlay_spec in secondary_specs[1:]:
            lo, hi = _min_max(_series_values(b, overlay_spec))
            if lo is not None:
                secondary_mm = (min(secondary_mm[0], lo), max(secondary_mm[1], hi))
        if primary_mm[0] is not None and secondary_mm[0] is not None:
            bounds_primary, bounds_secondary = _aligned_ranges(
                primary_mm[0], primary_mm[1], secondary_mm[0], secondary_mm[1]
            )

    wheel_zoom = WheelZoomTool(dimensions="width")
    fig = figure(
        x_axis_type="datetime",
        height=height,
        sizing_mode="stretch_width",
        title=location_title,
        toolbar_location="right",
        tools=[
            wheel_zoom,
            BoxZoomTool(dimensions="width"),
            PanTool(dimensions="width"),
            ResetTool(),
            HoverTool(
                tooltips=[
                    ("Time", "$x{%Y-%m-%d}"),
                    (panel_spec.get("label", parent_name), "$y{0.3g}"),
                ],
                formatters={"$x": "datetime"},
                mode="mouse",
            ),
        ],
        active_scroll=wheel_zoom,
    )
    fig.x_range = shared_x_range
    fig.y_range = Range1d(start=bounds_primary[0], end=bounds_primary[1])
    if has_secondary:
        fig.extra_y_ranges = {
            "right": Range1d(start=bounds_secondary[0], end=bounds_secondary[1])
        }
        secondary_label = secondary_specs[0].get(
            "label", secondary_specs[0]["name"]
        )
        fig.add_layout(
            LinearAxis(
                y_range_name="right",
                axis_label=secondary_label,
                axis_label_text_font_size="10pt",
            ),
            "right",
        )
    fig.title.text_font_size = "13pt"
    fig.grid.grid_line_alpha = 0.3

    own_specs = primary_specs + secondary_specs
    for spec in own_specs:
        axis_bounds = bounds_secondary if spec in secondary_specs else bounds_primary
        _add_threshold_bands(fig, b, spec, time_col, axis_bounds)

    for global_spec in global_band_specs or []:
        if global_spec in own_specs:
            continue
        _add_threshold_bands(fig, b, global_spec, time_col, bounds_primary)

    left_entries: list[tuple[Any, str]] = []
    right_entries: list[tuple[Any, str]] = []
    for spec in primary_specs:
        left_entries.extend(_draw_series(fig, b, spec, time_col))
    for spec in secondary_specs:
        right_entries.extend(_draw_series(fig, b, spec, time_col, y_range_name="right"))

    # Legends live inside the plot area (center anchor) so they overlay the
    # chart instead of shrinking it.
    if left_entries:
        fig.add_layout(_make_legend(left_entries, "top_left"), "center")
    if right_entries:
        fig.add_layout(_make_legend(right_entries, "top_right"), "center")

    for overlay_spec in overlays:
        if overlay_spec.get("compute_corr", False):
            _add_corr_annotation(
                fig, b, parent_name, overlay_spec, bounds_primary, time_col
            )
    return fig


def _to_timestamp(value: Any) -> pd.Timestamp | None:
    """Convert a Range1d value (float epoch-ms or datetime-like) to Timestamp."""
    if isinstance(value, (int, float)):
        return pd.Timestamp(value, unit="ms")
    if isinstance(value, (pd.Timestamp, datetime)):
        return pd.Timestamp(value)
    return None


def _x_zoom_listener(
    x_range: Range1d, on_x_zoom: Callable[[pd.Timestamp, pd.Timestamp], None]
) -> Callable[[str, Any, Any], None]:
    """Return a range listener forwarding the range's datetimes."""

    def _cb(attr: str, old: Any, new: Any) -> None:
        start = _to_timestamp(x_range.start)
        end = _to_timestamp(x_range.end)
        if start is not None and end is not None:
            on_x_zoom(start, end)

    return _cb


def plot_timeseries_interactive(
    data: pd.DataFrame,
    var_specs: list[dict] | None = None,
    location_ids: list[int] | None = None,
    time_col: str = "time",
    location_id_col: str = "location_id",
    figure_height: int = DEFAULT_HEIGHT,
    x_range: tuple[datetime, datetime] | None = None,
    on_x_zoom: Callable[[pd.Timestamp, pd.Timestamp], None] | None = None,
) -> bl.Column:
    """Plot timeseries data as an interactive Bokeh chart.

    Parameters mirror :func:`plot_location_timeseries`; the returned Bokeh
    ``Column`` is directly displayable via ``pn.pane.Bokeh``.

    Args:
        data: DataFrame with location_id, time, and variable columns.
        var_specs: Variable specifications (see plotting_joseph's spec keys).
            If None, numeric columns are inferred as one panel each.
        location_ids: Locations to plot; defaults to all in ``data``.
        time_col: Name of the time column.
        location_id_col: Name of the location ID column.
        figure_height: Height (px) of each panel figure.
        x_range: Optional ``(start, end)`` time window to open the time axis at;
            otherwise the axis fits the data. Lets a caller restore the user's
            last zoom after a rebuild (e.g. when another location is selected).
        on_x_zoom: Optional callback invoked with ``(start, end)`` whenever the
            shared time axis is moved/zoomed — use it to remember the zoom.

    Returns:
        A bokeh Column, one figure per panel (per location).
    """
    df = data.copy()
    if time_col not in df.columns:
        raise ValueError(
            f"Time column '{time_col}' not found. Available: {df.columns.tolist()}"
        )
    if location_id_col not in df.columns:
        raise ValueError(f"Location ID column '{location_id_col}' not found")
    if not pd.api.types.is_datetime64_any_dtype(df[time_col]):
        df[time_col] = pd.to_datetime(df[time_col])

    df = df.sort_values([location_id_col, time_col])

    if var_specs is None:
        var_specs = _inferred_specs(df, time_col, location_id_col)
    panel_specs, overlays_by_parent = _split_specs(var_specs)
    _validate_corr_requests(overlays_by_parent)

    if location_ids is None:
        location_ids = sorted(int(v) for v in df[location_id_col].unique().tolist())

    global_band_specs = [
        spec for spec in var_specs if spec.get("apply_shading_to_all", False)
    ]

    figures = []
    for loc_id in location_ids:
        b = df[df[location_id_col] == loc_id]
        if b.empty:
            continue
        time_np = b[time_col].to_numpy(dtype="datetime64[ns]")
        span = pd.Timedelta(time_np[-1] - time_np[0])
        pad = span * 0.02 if span.total_seconds() > 0 else pd.Timedelta(days=1)
        data_bounds = (
            pd.Timestamp(time_np[0]) - pad,
            pd.Timestamp(time_np[-1]) + pad,
        )
        if x_range is not None:
            start_ts = _to_timestamp(x_range[0])
            end_ts = _to_timestamp(x_range[1])
            if start_ts is None or end_ts is None:
                start_ts, end_ts = data_bounds
        else:
            start_ts, end_ts = data_bounds
        shared_x_range = Range1d(start=start_ts, end=end_ts)
        if on_x_zoom is not None:
            listener = _x_zoom_listener(shared_x_range, on_x_zoom)
            shared_x_range.on_change("start", listener)
            shared_x_range.on_change("end", listener)
        for panel_spec in panel_specs:
            figures.append(
                _panel_figure(
                    b,
                    panel_spec,
                    overlays_by_parent.get(panel_spec["name"], []),
                    time_col,
                    location_title=f"location_id = {loc_id}",
                    height=figure_height,
                    shared_x_range=shared_x_range,
                    global_band_specs=global_band_specs,
                )
            )

    if not figures:
        logger.warning("No timeseries data to plot interactively.")
    return bl.column(*figures, sizing_mode="stretch_width", spacing=8)
