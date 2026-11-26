"""Tests for facet (subgroup) handling."""

from dataviewer_joseph.facets import FacetSchema, tokenize

VOCAB = {
    "group": ["lai", "swvl1"],
    "scale": ["year", "month"],
    "model": ["linear", "tree", "ridge"],
}

# The strict vocabulary written by the backscatter prepare (scripts/
# dataviewer.py) — tokens of the grammar ``[group_]variable[metric]
# [model][track][scale]``; ``swvl1_obs`` is a two-word value, years and
# "all" are metric values.
STRICT_VOCAB = {
    "group": ["lai", "swvl1"],
    "variable": ["corr", "deviation", "prediction", "bias", "value",
                 "order", "extreme", "rmse"],
    "scale": ["year", "month"],
    "model": ["linear", "ridge", "gam", "tree", "hybrid"],
    "track": ["swvl1", "swvl1_obs"],
    "metric": ["all", "dev", "z", "iqr", "bias"],
}

STRICT_MAP_NAMES = sorted(
    [
        "lai_extreme_2000", "lai_extreme_2001", "lai_extreme_2002",
        "lai_extreme_2007", "lai_extreme_2010", "lai_extreme_2011",
        "lai_extreme_all",
        "swvl1_extreme_2000", "swvl1_extreme_2001", "swvl1_extreme_2002",
        "swvl1_extreme_2007", "swvl1_extreme_2010", "swvl1_extreme_2011",
        "swvl1_extreme_all",
        "lai_corr_month_linear", "lai_corr_year_linear",
        "swvl1_corr_month_linear", "swvl1_corr_year_linear",
        "lai_deviation_month", "lai_deviation_year",
        "swvl1_deviation_month", "swvl1_deviation_year",
        "rmse_swvl1", "rmse_swvl1_obs", "bias_swvl1", "bias_swvl1_obs",
        "other_best_window_swvl1", "other_best_window_swvl1_obs",
    ]
)

STRICT_TS_NAMES = sorted(
    [
        "backscatter",
        "bias_linear_swvl1_obs_month", "bias_linear_swvl1_obs_year",
        "extreme_z_year", "extreme_iqr_year",
        "lai_deviation_month", "lai_deviation_year", "lai_value_month",
        "order_bias_month", "lai_order_dev_month", "swvl1_order_dev_month",
        "other_ey_abs_bias", "other_ey_iqr_dev_lai",
        "other_ey_iqr_dev_swvl1", "other_ey_iqr_peak_dev",
        "other_ey_mean_bias", "other_ey_n_months", "other_ey_rmse",
        "other_ey_z_absbias", "other_ey_z_bias", "other_ey_z_dev_lai",
        "other_ey_z_dev_swvl1", "other_ey_z_peak_dev", "other_ey_z_rmse",
        "prediction_gam_swvl1_obs_month", "prediction_hybrid_swvl1_obs_month",
        "prediction_linear_swvl1_month", "prediction_linear_swvl1_obs_month",
        "prediction_ridge_swvl1_obs_month", "prediction_tree_swvl1_obs_month",
        "swvl1_deviation_month", "swvl1_deviation_year",
        "swvl1_obs_value_month", "swvl1_value_month",
    ]
)

MAP_NAMES = sorted(
    [
        "lai_deviation_year",
        "lai_deviation_month",
        "swvl1_deviation_year",
        "swvl1_deviation_month",
        "rho_bias_lai_year",
        "prediction_linear",
        "prediction_tree",
        "bias_ridge",
    ]
)


def test_tokenize():
    assert tokenize("lai_deviation_year") == ["lai", "deviation", "year"]
    assert tokenize(" Rho_Bias_lai ") == ["rho", "bias", "lai"]
    assert tokenize("") == []


def test_schema_detects_facets():
    schema = FacetSchema(MAP_NAMES, VOCAB)
    assert schema.active()
    assert schema.facet_values("group") == ["lai", "swvl1"]
    assert schema.facet_values("scale") == ["month", "year"]
    assert schema.facet_values("model") == ["linear", "ridge", "tree"]
    assert schema.facet_values("metric") == ["bias", "deviation", "prediction", "rho"]

    assert schema.value_of("lai_deviation_year", "group") == "lai"
    assert schema.value_of("lai_deviation_year", "scale") == "year"
    assert schema.value_of("prediction_linear", "model") == "linear"
    assert schema.value_of("bias_ridge", "group") is None


def test_metric_contains_matching():
    schema = FacetSchema(MAP_NAMES, VOCAB)
    assert schema.has_metric_value("rho_bias_lai_year", "rho")
    assert schema.has_metric_value("rho_bias_lai_year", "bias")
    assert not schema.has_metric_value("lai_deviation_year", "rho")
    # Multi-token metrics end up in both token buckets.
    assert "rho_bias_lai_year" in schema.filter_names({"metric": "rho"})
    assert "rho_bias_lai_year" in schema.filter_names({"metric": "bias"})


def test_filter_combinations_interchangeable():
    schema = FacetSchema(MAP_NAMES, VOCAB)
    assert schema.filter_names() == MAP_NAMES
    assert schema.filter_names({}) == MAP_NAMES
    assert schema.filter_names({"group": "lai"}) == [
        "lai_deviation_month",
        "lai_deviation_year",
        "rho_bias_lai_year",
    ]
    assert schema.filter_names({"group": "lai", "scale": "year"}) == [
        "lai_deviation_year",
        "rho_bias_lai_year",
    ]
    # Model-only filter works independently of group/scale.
    assert schema.filter_names({"model": "linear"}) == ["prediction_linear"]
    assert schema.filter_names({"scale": "month", "model": "tree"}) == []
    # Group + metric combination (no hierarchy)
    assert schema.filter_names({"group": "swvl1", "metric": "deviation"}) == [
        "swvl1_deviation_month",
        "swvl1_deviation_year",
    ]


def test_single_token_names_not_metrics():
    schema = FacetSchema(["lat", "time", "lai", "lai_mean_bias"], VOCAB)
    assert schema.facet_values("metric") == ["bias", "mean"]


def test_flat_mode_without_vocab():
    schema = FacetSchema(["a_la_composit", "mae", "rmse"], None)
    assert not schema.active()
    assert schema.filter_names({"group": "lai"}) == []
    assert schema.filter_names() == ["a_la_composit", "mae", "rmse"]
    assert schema.group_tree() == {"__all__": ["a_la_composit", "mae", "rmse"]}


def test_empty_vocab_inactive():
    schema = FacetSchema(["lage_year", "swvl1_month"], {})
    assert not schema.active()


def test_group_tree_nesting_and_fallback():
    schema = FacetSchema(MAP_NAMES, VOCAB)
    tree = schema.group_tree()  # group -> scale -> model -> names by default
    assert set(tree) == {"lai", "swvl1", "(unspecified)"}
    assert set(tree["lai"]) == {"year", "month"}
    # Third nesting level is the "model" facet; these names have none.
    assert set(tree["lai"]["year"]) == {"(unspecified)"}
    assert set(tree["lai"]["year"]["(unspecified)"]) == {
        "lai_deviation_year",
        "rho_bias_lai_year",
    }
    assert tree["swvl1"]["year"]["(unspecified)"] == ["swvl1_deviation_year"]
    # Names without a group token land in the fallback bucket; they have no
    # scale either, so that level is "(unspecified)" and the model facet is
    # the deepest level.
    assert set(tree["(unspecified)"]) == {"(unspecified)"}
    assert set(tree["(unspecified)"]["(unspecified)"]) == {
        "linear",
        "ridge",
        "tree",
    }
    assert tree["(unspecified)"]["(unspecified)"]["linear"] == [
        "prediction_linear"
    ]
    assert tree["(unspecified)"]["(unspecified)"]["ridge"] == ["bias_ridge"]


def test_group_tree_one_level():
    schema = FacetSchema(["lai_year", "lai_month", "swvl1_year"], VOCAB)
    tree = schema.group_tree(["group"])
    assert set(tree) == {"lai", "swvl1"}
    assert set(tree["lai"]) == {"lai_month", "lai_year"}
    assert tree["swvl1"] == ["swvl1_year"]


def test_group_tree_no_facet_order():
    schema = FacetSchema(["lai_year"], VOCAB)
    assert schema.group_tree() == {"__all__": ["lai_year"]}


# --------------------------------------------------------------------------- #
# strict grammar                                                              #
# --------------------------------------------------------------------------- #
def test_strict_map_bindings():
    schema = FacetSchema(STRICT_MAP_NAMES, STRICT_VOCAB, strict=True)
    assert schema.value_of("lai_corr_year_linear", "group") == "lai"
    assert schema.value_of("lai_corr_year_linear", "variable") == "corr"
    assert schema.value_of("lai_corr_year_linear", "scale") == "year"
    assert schema.value_of("lai_corr_year_linear", "model") == "linear"
    # Track is positional-after-variable: swvl1 is the track here, the
    # swvl1_obs compound stays one unit.
    assert schema.value_of("rmse_swvl1", "variable") == "rmse"
    assert schema.value_of("rmse_swvl1", "track") == "swvl1"
    assert schema.value_of("rmse_swvl1_obs", "track") == "swvl1_obs"
    assert schema.value_of("bias_swvl1_obs", "track") == "swvl1_obs"
    # Extreme maps: group + variable + numeric year (metric).
    assert schema.value_of("lai_extreme_2000", "variable") == "extreme"
    assert schema.value_of("swvl1_extreme_2011", "group") == "swvl1"
    assert schema.has_metric_value("lai_extreme_2000", "2000")
    assert schema.has_metric_value("lai_extreme_all", "all")


def test_strict_map_metric_is_clean():
    schema = FacetSchema(STRICT_MAP_NAMES, STRICT_VOCAB, strict=True)
    # Only the year numbers + "all" — no leftover junk tokens.
    assert schema.facet_values("metric") == [
        "2000", "2001", "2002", "2007", "2010", "2011", "all"]
    assert schema.facet_values("group") == ["lai", "swvl1"]
    assert schema.facet_values("variable") == [
        "bias", "corr", "deviation", "extreme", "rmse"]
    # Model filter: only corr maps carry "linear" -> single value, inactive.
    assert "model" not in schema.active_facets()


def test_strict_map_open_after_scheme_responses():
    schema = FacetSchema(STRICT_MAP_NAMES, STRICT_VOCAB, strict=True)
    assert schema.filter_names({"group": "lai", "variable": "extreme"}) == [
        "lai_extreme_2000", "lai_extreme_2001", "lai_extreme_2002",
        "lai_extreme_2007", "lai_extreme_2010", "lai_extreme_2011",
        "lai_extreme_all"]
    assert schema.filter_names({"metric": "2000"}) == [
        "lai_extreme_2000", "swvl1_extreme_2000"]
    assert schema.filter_names({"metric": "all"}) == [
        "lai_extreme_all", "swvl1_extreme_all"]
    assert schema.filter_names({"group": "lai", "scale": "year"}) == [
        "lai_corr_year_linear", "lai_deviation_year"]
    assert schema.filter_names({"track": "swvl1_obs"}) == [
        "bias_swvl1_obs", "rmse_swvl1_obs"]


def test_strict_unbound_is_other():
    schema = FacetSchema(STRICT_MAP_NAMES, STRICT_VOCAB, strict=True)
    assert schema.unbound_names() == [
        "other_best_window_swvl1", "other_best_window_swvl1_obs"]
    # Old pre-rename names no longer parse -> Other, not misleading facets.
    schema = FacetSchema(["skill_rmse_swvl1", "extreme_lai_dev_2000"],
                         STRICT_VOCAB, strict=True)
    assert schema.unbound_names() == [
        "extreme_lai_dev_2000", "skill_rmse_swvl1"]


def test_strict_timeseries_bindings():
    schema = FacetSchema(STRICT_TS_NAMES, STRICT_VOCAB, strict=True)
    assert schema.value_of("prediction_linear_swvl1_obs_month",
                           "track") == "swvl1_obs"
    assert schema.value_of("prediction_linear_swvl1_month",
                           "track") == "swvl1"
    assert schema.value_of("prediction_linear_swvl1_month",
                           "model") == "linear"
    assert schema.value_of("prediction_linear_swvl1_month",
                           "scale") == "month"
    assert schema.value_of("bias_linear_swvl1_obs_year", "scale") == "year"
    assert schema.value_of("lai_deviation_month", "group") == "lai"
    assert schema.value_of("swvl1_value_month", "variable") == "value"
    # Order rows: order_bias_month keeps its pie shape (variable=order,
    # metric=bias); the group-carried ones get group + metric=dev.
    assert schema.value_of("order_bias_month", "variable") == "order"
    assert schema.has_metric_value("order_bias_month", "bias")
    assert schema.value_of("lai_order_dev_month", "group") == "lai"
    assert schema.value_of("lai_order_dev_month", "variable") == "order"
    assert schema.has_metric_value("lai_order_dev_month", "dev")
    # Extreme marks: variable=extreme, criterion as metric.
    assert schema.value_of("extreme_z_year", "variable") == "extreme"
    assert schema.value_of("extreme_z_year", "scale") == "year"
    assert schema.has_metric_value("extreme_z_year", "z")
    assert schema.has_metric_value("extreme_iqr_year", "iqr")


def test_strict_timeseries_closed():
    schema = FacetSchema(STRICT_TS_NAMES, STRICT_VOCAB, strict=True)
    assert schema.facet_values("group") == ["lai", "swvl1"]
    assert schema.facet_values("variable") == [
        "bias", "deviation", "extreme", "order", "prediction", "value"]
    assert schema.facet_values("metric") == ["bias", "dev", "iqr", "z"]
    assert sorted(schema.unbound_names()) == sorted(
        ["backscatter", "swvl1_obs_value_month"] +
        [n for n in STRICT_TS_NAMES if n.startswith("other_ey_")])
    # The whole other_ey_* block lands in Other, as designed.
    others = [n for n in schema.unbound_names()
              if n != "backscatter" and n != "swvl1_obs_value_month"]
    assert others and all(n.startswith("other_ey_") for n in others)


def test_strict_missing_grammar_falls_back():
    # A strict flag without group+variable keys degrades to the loose scan.
    schema = FacetSchema(["lai_year"], {"group": ["lai"], "scale": ["year"]},
                         strict=True)
    assert schema.value_of("lai_year", "group") == "lai"
    assert schema.value_of("lai_year", "scale") == "year"
