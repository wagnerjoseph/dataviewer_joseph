"""Tests for the interactive (Bokeh) timeseries renderer."""

import numpy as np
import pandas as pd
import pytest
from bokeh.models import BoxZoomTool, HoverTool, PanTool, ResetTool, WheelZoomTool

from dataviewer_joseph.plotting.timeseries_interactive import (
    plot_timeseries_interactive,
)


def _make_df(n: int = 36, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    return pd.DataFrame(
        {
            "location_id": 1,
            "time": pd.date_range("2020-01-01", periods=n, freq="ME"),
            "lai": np.abs(rng.normal(2, 0.8, n)),
            "wind": rng.normal(0, 2, n),
            "rain": np.abs(rng.normal(10, 4, n)).round(2),
        }
    )


def _figures(obj):
    from bokeh.layouts import Column

    if isinstance(obj, Column):
        return [c for c in obj.children if hasattr(c, "renderers")]
    return [obj]


def _legend_labels_for(legend) -> list[str]:
    labels = []
    for item in legend.items:
        label = item.label
        labels.append(label.value if hasattr(label, "value") else str(label))
    return labels


def _ts(v) -> pd.Timestamp:
    if isinstance(v, (int, float)):
        return pd.Timestamp(v, unit="ms")
    return pd.Timestamp(v)


def _legend_labels(fig) -> list[str]:
    labels = []
    for legend in fig.legend:
        labels.extend(_legend_labels_for(legend))
    return labels


class TestPlotTimeseriesInteractive:
    def test_panels_and_legend_labels(self):
        df = _make_df()
        specs = [
            {"name": "lai", "label": "LAI", "color": "#00aa00"},
            {"name": "rain", "label": "Rain", "color": "royalblue"},
        ]
        col = plot_timeseries_interactive(df, var_specs=specs, location_ids=[1])
        figs = _figures(col)
        assert len(figs) == 2
        labels = [_legend_labels(f) for f in figs]
        assert "LAI" in labels[0]
        assert "Rain" in labels[1]

    def test_panels_share_x_range(self):
        df = _make_df()
        specs = [{"name": "lai"}, {"name": "rain"}]
        col = plot_timeseries_interactive(df, var_specs=specs, location_ids=[1])
        f0, f1 = _figures(col)
        assert f0.x_range is f1.x_range

    def test_zoom_pan_reset_hover_tools(self):
        df = _make_df()
        col = plot_timeseries_interactive(
            df,
            var_specs=[{"name": "lai"}],
            location_ids=[1],
        )
        fig = _figures(col)[0]
        tool_types = {type(t) for t in fig.toolbar.tools}
        assert WheelZoomTool in tool_types
        assert BoxZoomTool in tool_types
        assert PanTool in tool_types
        assert ResetTool in tool_types
        assert HoverTool in tool_types

    def test_zoom_tools_x_axis_only(self):
        df = _make_df()
        col = plot_timeseries_interactive(
            df,
            var_specs=[{"name": "lai"}],
            location_ids=[1],
        )
        fig = _figures(col)[0]
        for tool in fig.toolbar.tools:
            if isinstance(tool, (WheelZoomTool, BoxZoomTool, PanTool)):
                assert tool.dimensions == "width"

    def test_second_axis_extra_y_range(self):
        df = _make_df()
        specs = [
            {"name": "lai", "label": "LAI"},
            {
                "name": "wind",
                "label": "Wind",
                "add_to": "lai",
                "add_second_axis": True,
            },
        ]
        col = plot_timeseries_interactive(df, var_specs=specs, location_ids=[1])
        fig = _figures(col)[0]
        assert "right" in fig.extra_y_ranges
        secondary = [r for r in fig.renderers if r.y_range_name == "right"]
        assert secondary, "entered secondary-axis renderers"

    def test_second_axis_has_visible_right_axis(self):
        df = _make_df()
        specs = [
            {"name": "lai", "label": "LAI"},
            {
                "name": "wind",
                "label": "Wind",
                "add_to": "lai",
                "add_second_axis": True,
            },
        ]
        col = plot_timeseries_interactive(df, var_specs=specs, location_ids=[1])
        fig = _figures(col)[0]
        from bokeh.models import LinearAxis

        right_axes = [
            r for r in fig.right if isinstance(r, LinearAxis)
        ]
        assert right_axes, "expected a right-hand LinearAxis"
        assert right_axes[0].y_range_name == "right"
        assert right_axes[0].axis_label == "Wind"

    def test_second_axis_series_legend_on_right(self):
        df = _make_df()
        specs = [
            {"name": "lai", "label": "LAI"},
            {
                "name": "wind",
                "label": "Wind",
                "add_to": "lai",
                "add_second_axis": True,
            },
        ]
        col = plot_timeseries_interactive(df, var_specs=specs, location_ids=[1])
        fig = _figures(col)[0]
        legends = {legend.location: legend for legend in fig.legend}
        assert "top_left" in legends
        assert "top_right" in legends
        left_labels = _legend_labels_for(legends["top_left"])
        right_labels = _legend_labels_for(legends["top_right"])
        assert "LAI" in left_labels
        assert "Wind" in right_labels
        assert "Wind" not in left_labels

    def test_align_zero_initial_ranges(self):
        df = _make_df()
        specs = [
            {"name": "lai", "label": "LAI"},
            {
                "name": "wind",
                "label": "Wind",
                "add_to": "lai",
                "add_second_axis": True,
                "align_zero": True,
            },
        ]
        col = plot_timeseries_interactive(df, var_specs=specs, location_ids=[1])
        fig = _figures(col)[0]
        assert fig.y_range.start < 0 < fig.y_range.end
        right = fig.extra_y_ranges["right"]
        assert right.start < 0 < right.end

    def test_threshold_bands(self):
        df = _make_df()
        specs = [
            {
                "name": "lai",
                "label": "LAI",
                "lower_percentile": (20, "#0000ff"),
                "upper_treshold": (3.5, "red"),
            },
        ]
        col = plot_timeseries_interactive(df, var_specs=specs, location_ids=[1])
        fig = _figures(col)[0]
        bands = [r for r in fig.renderers if r.name == "threshold_band"]
        assert bands, "expected threshold band renderers"

    def test_apply_shading_to_all_panels(self):
        df = _make_df()
        specs = [
            {"name": "lai", "label": "LAI"},
            {
                "name": "rain",
                "label": "Rain",
                "upper_treshold": (14, "red"),
                "apply_shading_to_all": True,
            },
        ]
        col = plot_timeseries_interactive(df, var_specs=specs, location_ids=[1])
        figs = _figures(col)
        for fig in figs:
            assert [r for r in fig.renderers if r.name == "threshold_band"]

    def test_correlation_annotation(self):
        df = _make_df()
        specs = [
            {"name": "lai", "label": "LAI"},
            {
                "name": "wind",
                "label": "Wind",
                "add_to": "lai",
                "compute_corr": True,
            },
        ]
        col = plot_timeseries_interactive(df, var_specs=specs, location_ids=[1])
        fig = _figures(col)[0]
        texts = [r for r in fig.renderers if type(r.glyph).__name__ == "Text"]
        assert len(texts) == 1
        # glyph.text is a Field; the source's data should be accessible
        src = texts[0].data_source
        assert any("pearson" in str(s) for s in src.data.get("text", []))

    def test_transform_rolling_mean(self):
        df = _make_df()
        specs = [
            {"name": "rain", "transforms": [{"type": "rolling_mean", "window": 3}]},
        ]
        col = plot_timeseries_interactive(df, var_specs=specs, location_ids=[1])
        fig = _figures(col)[0]
        assert any("rolling_mean" in label for label in _legend_labels(fig))

    def test_nan_gaps_in_line(self):
        df = _make_df()
        df.loc[df.index[3:5], "lai"] = np.nan
        col = plot_timeseries_interactive(
            df, var_specs=[{"name": "lai"}], location_ids=[1]
        )
        fig = _figures(col)[0]
        lines = [r for r in fig.renderers if type(r.glyph).__name__ == "Line"]
        assert len(lines) == 2

    def test_inferred_specs_when_none(self):
        df = _make_df()
        col = plot_timeseries_interactive(df, var_specs=None, location_ids=[1])
        figs = _figures(col)
        assert len(figs) == 3

    def test_input_not_mutated(self):
        df = _make_df()
        original = df.copy()
        specs = [
            {"name": "lai", "lower_percentile": (20, "blue")},
            {"name": "wind", "add_to": "lai", "add_second_axis": True},
        ]
        plot_timeseries_interactive(df, var_specs=specs, location_ids=[1])
        pd.testing.assert_frame_equal(df, original)
        assert specs[0]["lower_percentile"] == (20, "blue")

    def test_missing_time_column_raises(self):
        df = pd.DataFrame({"location_id": [1], "lai": [1.0]})
        with pytest.raises(ValueError, match="Time column"):
            plot_timeseries_interactive(df, location_ids=[1])

    def test_x_window_restore_and_zoom_callback(self):
        df = _make_df()
        window = (pd.Timestamp("2021-01-01"), pd.Timestamp("2021-12-01"))
        captured = []
        col = plot_timeseries_interactive(
            df,
            var_specs=[{"name": "lai"}],
            location_ids=[1],
            x_range=window,
            on_x_zoom=lambda s, e: captured.append((s, e)),
        )
        fig = _figures(col)[0]
        assert _ts(fig.x_range.start) == window[0]
        assert _ts(fig.x_range.end) == window[1]

        fig.x_range.start = pd.Timestamp("2021-05-01")
        fig.x_range.end = pd.Timestamp("2021-08-01")
        assert captured
        assert captured[-1] == (pd.Timestamp("2021-05-01"), pd.Timestamp("2021-08-01"))

    def test_download_still_uses_matplotlib_path(self, data_config):
        from dataviewer_joseph.data import DataIndex, load_timeseries_for_location
        from dataviewer_joseph.plotting.timeseries import plot_location_timeseries

        index = DataIndex(data_config)
        location_id = index.locations["location_id"].iloc[0]
        ts_data = load_timeseries_for_location(
            data_config, "split_2020_2022", location_id
        )
        figs = plot_location_timeseries(
            data=ts_data, location_ids=[location_id], show_plot=False
        )
        assert isinstance(figs, list), "matplotlib download path still works"

    def test_multiple_locations(self):
        df = _make_df()
        df2 = df.copy()
        df2["location_id"] = 2
        combined = pd.concat([df, df2], ignore_index=True)
        col = plot_timeseries_interactive(
            combined,
            var_specs=[{"name": "lai"}],
            location_ids=[1, 2],
        )
        figs = _figures(col)
        assert len(figs) == 2
        assert figs[0].x_range is not figs[1].x_range
