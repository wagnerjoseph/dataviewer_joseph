"""Configuration for dataviewer_joseph."""

from dataclasses import dataclass
from pathlib import Path


@dataclass
class DataConfig:
    """Configuration for data paths and schema.

    All column/subfolder names are configurable so the viewer works with
    arbitrary use cases and data layouts.

    Attributes:
        root: Root directory containing lookup and split folders
        id_column: Name of location identifier column
        lookup_file: Name of the lookup file with location coordinates
        metrics_subfolder: Subfolder containing per-variable map data parquet files
        timeseries_subfolder: Subfolder containing timeseries parquet files per tile
        additional_data_subfolder: Subfolder containing additional per-location data
        lat_col: Name of latitude column in lookup
        lon_col: Name of longitude column in lookup
        tile_col: Name of tile identifier column in lookup
        config_subfolder: Subfolder where saved var configs are stored
        facet_vocab: Optional vocabulary that activates variable grouping.
            Maps a facet name (e.g. ``"group"``, ``"scale"``, ``"model"``)
            to the token values that identify it in column names, e.g.
            ``{"group": ["lai", "swvl1"], "scale": ["year", "month"],
            "model": ["linear", "tree", "ridge"]}``. In the default loose
            mode names are split on ``"_"`` and a name carries the facet
            value if any of its tokens is in the vocabulary. When ``None``
            (default) no grouping UI is shown and the viewer works with
            plain flat variable lists.
        facet_parse: Parsing mode of the vocabulary. ``None`` (default) =
            loose token scan (first-match per facet, leftover tokens become
            the auto ``metric`` facet). ``"strict"`` = names must match the
            grammar ``[group_] variable [metric] [model] [track] [scale]``
            fully; a name that does not parse is unbound ("Other") — see
            ``dataviewer_joseph.facets``. Loaded from
            ``dataviewer_meta.json`` when not given.
    """

    root: Path
    id_column: str = "location_id"
    lookup_file: str = "ers_tile_id_location_id.parquet"
    metrics_subfolder: str = "metrics_global_plot"
    timeseries_subfolder: str = "timeseries"
    additional_data_subfolder: str = "additional_data"
    lat_col: str = "lat"
    lon_col: str = "lon"
    tile_col: str = "tile_id"
    config_subfolder: str = "config"
    facet_vocab: dict[str, list[str]] | None = None
    facet_parse: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.root, str):
            self.root = Path(self.root)
        self.root = self.root.expanduser().resolve()
        meta = self._load_meta()
        if self.facet_vocab is None:
            vocab = meta.get("facet_vocab")
            if isinstance(vocab, dict):
                self.facet_vocab = vocab
        if self.facet_parse is None:
            parse = meta.get("facet_parse")
            if isinstance(parse, str):
                self.facet_parse = parse

    @property
    def strict_facets(self) -> bool:
        """True when the facet vocabulary must use the strict grammar."""
        return self.facet_parse == "strict"

    def _load_meta(self) -> dict:
        """Read ``dataviewer_meta.json`` next to the lookup table, if any.

        ``generate_dummy_data(faceted=True)`` (and any preparer) may write
        it so the viewer enables its variable-grouping UI for an existing
        data directory without passing the vocabulary/parse mode in code.
        An explicit ``facet_vocab`` argument always wins.
        """
        import json

        meta_path = self.root / "dataviewer_meta.json"
        try:
            if meta_path.is_file():
                data = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
        return {}

    @property
    def lookup_path(self) -> Path:
        """Path to the lookup file."""
        return self.root / self.lookup_file

    @property
    def config_dir(self) -> Path:
        """Directory where saved var configs are stored."""
        return self.root / self.config_subfolder
