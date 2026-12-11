"""Tools for creating the reader of regional points data"""

import importlib
import logging
import warnings
from collections import Counter
from collections.abc import Callable, Sequence
from enum import Enum
from pathlib import Path
from typing import Any, Literal, Optional, cast

import pandas as pd
from gertils.types import NucleusNumber, TraceIdFrom0
from pandas.errors import EmptyDataError

from .bounding_box import BoundingBox3D
from .image_store import (
    IMAGE_AXES,
    RGB,
    ImageStoreError,
    ImageStoreRecordError,
    StoreImage,
    find_store,
    open_store,
    read_record,
    record_paths,
)
from .point import FloatLike, Point3D
from .roi import (
    MergeContributorRoi,
    MergedRoi,
    NonNuclearRoi,
    ProximityRejectedRoi,
    SingletonRoi,
)
from .settings import (
    display_roi_id_for_singletons,
    get_maximum_number_of_proximity_partners_to_display,
)
from .types import Channel, LayerParams, PathLike, PathOrPaths, RoiId, Timepoint

# Aliases
# A layer's data, its parameters and its type: the shapes' vertices, or the image.
FullDataLayer = tuple[Any, LayerParams, Literal["image", "shapes"]]
# get_reader gives a reader only for a single folder, the one the reader is called with.
Reader = Callable[[PathLike], list[FullDataLayer]]
# A row of a table, from column name to value. pandas types each value by its column.
Record = dict[str, Any]
Roi = (
    MergeContributorRoi
    | MergedRoi
    | NonNuclearRoi
    | ProximityRejectedRoi
    | SingletonRoi
)

# Constants
COLOR_PARAMS_KEY = "edge_color"
# Each kind of spot's layer, named for what it shows, as the user guide's legend names
# the kinds by their colors
LAYER_NAMES: dict[type[Roi], str] = {
    MergeContributorRoi: "merge contributors",
    ProximityRejectedRoi: "proximity rejected",
    NonNuclearRoi: "outside nuclei",
    SingletonRoi: "singletons",
    MergedRoi: "merged",
}
SHAPE_PARAMS_KEY = "shape_type"
TEXT_SIZE = 8

# The columns read from a table of regional spots, named as looptrace 0.27.0 names them
SPOT_INDEX_COLUMN = "spot_index"
TIME_COLUMN = "timepoint"
CHANNEL_COLUMN = "spot_channel"
Z_COLUMN = "z_center_px"
Y_COLUMN = "y_center_px"
X_COLUMN = "x_center_px"
BOX_CENTER_COLUMN_NAMES = [Z_COLUMN, Y_COLUMN, X_COLUMN]
Z_MIN_COLUMN = "z_min_px"
Z_MAX_COLUMN = "z_max_px"
Y_MIN_COLUMN = "y_min_px"
Y_MAX_COLUMN = "y_max_px"
X_MIN_COLUMN = "x_min_px"
X_MAX_COLUMN = "x_max_px"
MERGE_OUTPUT_COLUMN = "merge_output_index"
NEIGHBORS_COLUMN = "neighbor_indices"
NUCLEUS_COLUMN = "nucleus_id"
TOO_CLOSE_SPOTS_COLUMN = "too_close_spot_indices"
TRACE_ID_COLUMN = "trace_id"
TRACE_PARTNERS_COLUMN = "trace_partner_indices"
# The columns that list spot indices, separated by spaces
SPOT_INDICES_COLUMNS = (NEIGHBORS_COLUMN, TOO_CLOSE_SPOTS_COLUMN, TRACE_PARTNERS_COLUMN)
# Each column's name in the tables of looptrace 0.26.x and earlier releases, and its
# name from 0.27.0 on
LEGACY_COLUMN_NAMES: dict[str, str] = {
    "index": SPOT_INDEX_COLUMN,
    "spotChannel": CHANNEL_COLUMN,
    "zc": Z_COLUMN,
    "yc": Y_COLUMN,
    "xc": X_COLUMN,
    "zMin": Z_MIN_COLUMN,
    "zMax": Z_MAX_COLUMN,
    "yMin": Y_MIN_COLUMN,
    "yMax": Y_MAX_COLUMN,
    "xMin": X_MIN_COLUMN,
    "xMax": X_MAX_COLUMN,
    "mergeOutput": MERGE_OUTPUT_COLUMN,
    "neighbors": NEIGHBORS_COLUMN,
    "nucleusNumber": NUCLEUS_COLUMN,
    "tooCloseRois": TOO_CLOSE_SPOTS_COLUMN,
    "traceId": TRACE_ID_COLUMN,
    "tracePartners": TRACE_PARTNERS_COLUMN,
}
# The columns that list spot indices are read as text, under either naming. pandas
# ignores a dtype for a column that a table lacks, so a dtype for one naming's columns
# alone would leave the other naming's to be read as numbers.
_SPOT_INDICES_DTYPES: dict[str, type] = dict.fromkeys(
    [
        *SPOT_INDICES_COLUMNS,
        *(
            old
            for old, new in LEGACY_COLUMN_NAMES.items()
            if new in SPOT_INDICES_COLUMNS
        ),
    ],
    str,
)


class InputFileContentType(Enum):
    """The processing steps undergone by data in a file or in memory"""

    MergeContributors = ".merge_or_discard_contributors.csv"
    ProximityRejects = ".proximity_rejected.csv"
    NucleiLabeled = ".with_trace_ids.csv"

    @classmethod
    def from_filename(cls, fn: str) -> Optional["InputFileContentType"]:
        """Attempt to infer processing status from given filename."""
        chunks = fn.split(".")
        if not _names_spots(fn):
            logging.debug("The file name does not say it holds regional spots: %s", fn)
            return None
        if chunks[-1] != "csv":
            logging.debug("No CSV extension on filename '%s'", fn)
            return None
        for member in cls:
            if fn.endswith(member.value):
                return member
        return None

    @classmethod
    def from_filepath(cls, fp: Path) -> Optional["InputFileContentType"]:
        """Attempt to infer processing status from given filepath."""
        return cls.from_filename(fp.name)


def get_reader(path: PathOrPaths) -> Optional[Reader]:
    """Get a parser with which to build layer data from a folder of tables.

    The main interface for the napari plugin reader contribution. napari calls this
    with the path it is to open, then calls the parser, if it gets one, with the
    same path. The parser builds a layer for each kind of ROI in the folder's tables.

    Parameters
    ----------
    path : PathOrPaths
        Path to the folder with data to visualise.

    Returns
    -------
    Reader or None
        A parser for the folder, or None for a sequence of paths, for a path
        that is no existing folder, such as a single file, and for a folder
        with more than one table of a kind, with more than one table of
        ROIs of no kind the plugin reads, or with more than one record of its
        image store.

    """

    def do_not_parse(msg: str, *, level: int = logging.DEBUG) -> None:
        logging.log(msg=msg, level=level)

    # Check that the given path is indeed a single extant folder.
    if isinstance(path, str):
        path = Path(path)
    if not isinstance(path, Path):
        do_not_parse(f"Can only parse Path, not {type(path).__name__}")
        return None
    if not path.is_dir():
        do_not_parse("Path to parse must exist as directory.")
        return None

    refusal = _why_refused(path)
    if refusal is not None:
        do_not_parse(refusal)
        return None

    # Create the parser.
    def build_layers(folder: PathLike) -> list[FullDataLayer]:
        folder = Path(folder)
        rois_by_type = _read_rois(folder)
        image, why_not = _find_image(folder, rois_by_type)
        if image is None:
            # The spots alone, in pixels, with a channel axis, as before there was a
            # record of the image store.
            if why_not is not None and rois_by_type:
                warnings.warn(
                    PixelModeWarning(_pixel_mode_note(folder, why_not)), stacklevel=2
                )
            return [_shapes_layer(t, rois, image=None) for t, rois in rois_by_type]
        # The image, a layer per channel, and the spots in its frame: a layer per kind,
        # and per channel too if the spots are in more than one.
        spot_channels = sorted({r.channel for _, rois in rois_by_type for r in rois})
        layers = _image_layers(image, spot_channels=spot_channels)
        for roi_type, rois in rois_by_type:
            for channel in spot_channels:
                in_channel = [r for r in rois if r.channel == channel]
                if not in_channel:
                    continue
                layer = _shapes_layer(
                    roi_type,
                    in_channel,
                    image=image,
                    channel=channel if len(spot_channels) > 1 else None,
                )
                if layer[0]:
                    layers.append(layer)
        return layers

    return build_layers


class PixelModeWarning(UserWarning):
    """The spots of a folder are drawn in pixels, without the image.

    napari shows a warning as a notification in its window, and in the terminal.
    """


def _pixel_mode_note(folder: Path, why: str) -> str:
    """Say why a folder's spots are drawn without the image, and how to see it.

    Parameters
    ----------
    folder : Path
        The folder of a field of view's tables.
    why : str
        Why the image isn't shown.

    Returns
    -------
    str
        The note: why, and what to drag into napari to see the image.

    """
    store = f"{folder.name}.zarr"
    copy = (
        f" Or put a copy of the store in the folder, as {store}, and open the folder again."
        if record_paths(folder)
        else ""
    )
    return (
        f"The regional spots of {folder.name} are drawn in pixels, with a channel axis,"
        f" without the image: {why}. To see them on the image, drag the store's image"
        f" array, [EXPERIMENT]/images_zarr3/seq_images_zarr/{store}/0, into napari and"
        " open it with napari builtins; the store opened with napari-ome-zarr doesn't"
        f" line up with them.{copy}"
    )


def _read_rois(folder: Path) -> list[tuple[type[Roi], list[Roi]]]:
    """Read the spots of a folder's tables, kind by kind.

    Parameters
    ----------
    folder : Path
        The folder of a field of view's tables.

    Returns
    -------
    list of tuple[type[Roi], list[Roi]]
        Each kind of spot the tables hold, with its spots, in the order of the
        tables and, within the table with trace IDs, of the kinds' first spots.

    """
    # Map (uniquely!) each data kind/status to a file to parse.
    file_by_kind: dict[InputFileContentType, Path] = {}
    for fp in filter(_is_plausible_input_file, folder.iterdir()):
        kind = InputFileContentType.from_filepath(fp)
        if kind is None:
            continue
        if kind in file_by_kind:
            # should already be guarded by the decision to parse or not, so it's exceptional.
            raise KeyError(
                f"Data kind {kind} already found in {folder}: {file_by_kind[kind]}"
            )  # pragma: no cover
        file_by_kind[kind] = fp

    result: list[tuple[type[Roi], list[Roi]]] = []
    # Each file type may have a particular parse strategy.
    for file_type, file_path in file_by_kind.items():
        logging.debug("Processing data for file type %s: %s", file_type.name, file_path)
        # Each list holds only ROIs of the type it's keyed by.
        rois_by_type: dict[type[Roi], list[Roi]]
        if file_type == InputFileContentType.MergeContributors:
            rois_by_type = {
                MergeContributorRoi: list(_parse_merge_contributors(file_path))
            }
        elif file_type == InputFileContentType.NucleiLabeled:
            rois_by_type = {}
            for r in _parse_non_contributor_non_proximal_rois(file_path):
                rois_by_type.setdefault(type(r), []).append(r)
        elif file_type == InputFileContentType.ProximityRejects:
            rois_by_type = {
                ProximityRejectedRoi: [
                    ProximityRejectedRoi(
                        id=i,
                        timepoint=t,
                        channel=c,
                        bounding_box=b,
                        neighbors=ns,
                    )
                    for i, ns, t, c, b in _parse_proximity_rejects(file_path)
                ]
            }
        else:
            raise RuntimeError(
                f"Unexpected file type (can't determine ROI type)! {file_type}"
            )
        for roi_type, rois in rois_by_type.items():
            if not rois:
                logging.warning(f"No ROIs of type {roi_type}")  # noqa: G004
                continue
            result.append((roi_type, rois))
    return result


def _find_image(
    folder: Path, rois_by_type: list[tuple[type[Roi], list[Roi]]]
) -> tuple[Optional[StoreImage], Optional[str]]:
    """Find and open the image store a folder's record names.

    Parameters
    ----------
    folder : Path
        The folder of a field of view's tables.
    rois_by_type : list of tuple[type[Roi], list[Roi]]
        The folder's spots, kind by kind.

    Returns
    -------
    tuple[StoreImage or None, str or None]
        The store's image, or None, with why: the folder names no store, its record
        can't be read, the store isn't found, can't be shown, or the spots lie beyond
        its image.

    """
    records = record_paths(folder)
    if not records:
        return None, (
            "the folder names no image store, as looptrace before 0.27.0 named none"
        )
    try:
        record = read_record(records[0])
    except ImageStoreRecordError as error:
        return None, str(error)
    search = find_store(folder, record)
    if search.store is None:
        places = "; ".join(f"{place}: {what}" for place, what in search.tried)
        return None, (
            f"its image store, {record.path.name}, is at none of the places looked at"
            f" ({places})"
        )
    try:
        image = open_store(search.store)
    except (ImageStoreError, OSError, KeyError, TypeError) as error:
        return None, f"the image store {search.store} can't be shown: {error}"
    n_t, n_c = image.shape[0], image.shape[1]
    beyond = sorted(
        {
            (r.timepoint, r.channel)
            for _, rois in rois_by_type
            for r in rois
            if not (0 <= r.timepoint < n_t and 0 <= r.channel < n_c)
        }
    )
    if beyond:
        return None, (
            f"the image store {search.store} has {n_t} timepoints and {n_c} channels,"
            f" but spots lie at (timepoint, channel) {beyond}"
        )
    return image, None


def _image_layers(
    image: StoreImage, *, spot_channels: Sequence[int]
) -> list[FullDataLayer]:
    """Give a layer of the image per channel, as napari-ome-zarr does.

    Parameters
    ----------
    image : StoreImage
        The field of view's image.
    spot_channels : Sequence[int]
        The channels the spots are in. Only these layers are shown, or every one if
        there is no spot.

    Returns
    -------
    list of FullDataLayer
        A layer per channel: (t, z, y, x), scaled by the store, in the channel's
        color by the store, or gray, added to the others.

    """
    layers: list[FullDataLayer] = []
    for channel, (name, color) in enumerate(
        zip(image.channel_names, image.channel_colors, strict=True)
    ):
        params: LayerParams = {
            "name": f"image (channel {channel}{f', {name}' if name else ''})",
            "scale": image.scale,
            "units": image.units,
            "axis_labels": IMAGE_AXES,
            "blending": "additive",
            "colormap": _colormap(color),
            "visible": not spot_channels or channel in spot_channels,
            "multiscale": False,
            "metadata": {"channel": channel},
        }
        pixels = cast("object", image.pixels[:, channel])
        layers.append((pixels, params, "image"))
    return layers


def _colormap(color: Optional[RGB]) -> object:
    """A channel's colormap, from black to its color, or gray if it has none.

    napari takes a color of its own only as its Colormap, which the plugin imports only
    in napari, which is where the layers are shown.
    """
    if color is None:
        return "gray"
    try:
        colormaps = importlib.import_module("napari.utils.colormaps")
    except ImportError:
        return "gray"
    hex_color = "".join(f"{round(c * 255):02x}" for c in color)
    return colormaps.Colormap([[0, 0, 0, 1], [*color, 1]], name=f"#{hex_color}")


def _shapes_layer(
    roi_type: type[Roi],
    rois: Sequence[Roi],
    *,
    image: Optional[StoreImage],
    channel: Optional[int] = None,
) -> FullDataLayer:
    """Give the layer of a kind of spot: a shape per spot and z-slice.

    Parameters
    ----------
    roi_type : type[Roi]
        The kind of spot.
    rois : Sequence[Roi]
        The spots, all of the kind.
    image : StoreImage, optional
        The image the spots are drawn on, in its frame, (t, z, y, x), with no z-slice
        beyond it; without one, the spots are drawn in pixels, (t, c, z, y, x).
    channel : int, optional, default: None
        The channel the spots are in, to name the layer by, when the spots of a folder
        are in more than one.

    Returns
    -------
    FullDataLayer
        The shapes' vertices, the layer's parameters, and its type.

    """
    depth = None if image is None else image.shape[2]
    # A ROI's z-slices are listed once, and its shapes and its label are taken from
    # the one list, so a layer's shapes and features can't differ in number.
    slices_by_roi = [
        list(r.bounding_box.iter_z_slices_nonnegative(depth=depth)) for r in rois
    ]
    corners: list[list[list[int | FloatLike]]] = []
    shapes: list[str] = []
    for r, slices in zip(rois, slices_by_roi, strict=True):
        leading = [r.timepoint] if image is not None else [r.timepoint, r.channel]
        for q1, q2, q3, q4, is_center_slice in slices:
            corners.append([[*leading, *_point_to_list(pt)] for pt in [q1, q2, q3, q4]])
            shapes.append("rectangle" if is_center_slice else "ellipse")
    logging.debug("Point count for ROI type %s: %d", roi_type.__name__, len(corners))

    layer_color: str = rois[0].color
    name = LAYER_NAMES[roi_type]
    params: LayerParams = {
        "name": name if channel is None else f"{name} (channel {channel})",
        "shape_type": shapes,
        "face_color": "transparent",
        COLOR_PARAMS_KEY: layer_color,
    }
    if image is not None:
        params.update(
            {"scale": image.scale, "units": image.units, "axis_labels": IMAGE_AXES}
        )

    # Label each ROI as its kind is labeled, if any ROI has a label.
    labels = _labels(rois)
    if any(labels):
        params.update(
            {
                "features": {
                    "label": [
                        label
                        for slices, label in zip(slices_by_roi, labels, strict=True)
                        for _ in slices
                    ]
                },
                "text": {
                    "string": "{label}",
                    "size": TEXT_SIZE,
                    "color": layer_color,
                },
            }
        )
    return corners, params, "shapes"


def _why_refused(folder: Path) -> Optional[str]:
    """Say why a folder isn't read, or give None if it is.

    A folder holds at most one table of each kind, and names at most one image
    store.

    Parameters
    ----------
    folder : Path
        The folder napari is to open.

    Returns
    -------
    str or None
        Why the folder isn't read, or None if it is.

    """
    count_by_kind = Counter(
        InputFileContentType.from_filepath(f)
        for f in folder.iterdir()
        if _is_plausible_input_file(f)
    )
    if any(n != 1 for n in count_by_kind.values()):
        return f"Count of file by data kind doesn't support reading from {folder}: {count_by_kind}"
    records = record_paths(folder)
    if len(records) > 1:
        return f"More than one record of an image store in {folder}: {[r.name for r in records]}"
    return None


def _labels(rois: Sequence[Roi]) -> list[str]:
    """Get each ROI's text, empty for a ROI without one.

    A ROI that results from a merge shows its own index, ``i=<index>``, and a merge
    contributor the index of the merge's result. A ROI with a trace ID shows it,
    ``t=<trace ID>``, inside a nucleus or outside every nucleus alike. A singleton
    shows its index if the setting for that is on, and a ROI rejected for proximity
    its index and its neighbors' if the setting for those is on.

    Parameters
    ----------
    rois : Sequence[Roi]
        The ROIs to label.

    Returns
    -------
    list of str
        Each ROI's text, in the order of the ROIs.

    """
    show_singleton_ids: bool = display_roi_id_for_singletons()
    # Checked at run time, though the setting is annotated as an int.
    max_neighbors = cast(
        "object", get_maximum_number_of_proximity_partners_to_display()
    )
    if not isinstance(max_neighbors, int):
        raise TypeError(
            f"Expected an integer for maximum number of proximity partners to display, but got {type(max_neighbors).__name__}"
        )

    def label(roi: Roi) -> str:
        match roi:
            case MergeContributorRoi():
                return f"i={roi.merge_index}"
            case ProximityRejectedRoi():
                return (
                    f"{roi.id}: {_get_proximity_rejects_neighbors_text(roi, limit=max_neighbors)}"
                    if max_neighbors > 0
                    else ""
                )
            case MergedRoi() | SingletonRoi() | NonNuclearRoi():
                merged = isinstance(roi, MergedRoi) or (
                    isinstance(roi, NonNuclearRoi) and roi.is_merged
                )
                parts: list[str] = []
                if merged:
                    parts.append(f"i={roi.id}")
                if roi.traceId is not None:
                    parts.append(f"t={roi.traceId.get}")
                if not merged and show_singleton_ids:
                    parts.append(f"i={roi.id}")
                return ", ".join(parts)

    return [label(r) for r in rois]


def _get_proximity_rejects_neighbors_text(
    roi: ProximityRejectedRoi, *, limit: int
) -> str:
    neighbors: list[RoiId] = sorted(roi.neighbors)[:limit]
    sep: str = ","
    extra: int = len(roi.neighbors) - len(neighbors)
    return sep.join(map(str, neighbors)) + (f"{sep}+{extra}" if extra > 0 else "")


def _names_spots(filename: str) -> bool:
    """Whether a file name says the file holds a field of view's regional spots.

    looptrace 0.27.0 and later name the tables of a field of view's napari folder
    ``P0001.regional_spots.<steps>.csv``, with ``regional_spots`` a part of its own;
    v0.24 to 0.26.x ``P0001.rois.<steps>.csv``; and releases before v0.24
    ``P0001_rois.<steps>.csv``, the FOV and ``_rois`` in the first part.
    """
    parts = filename.split(".")
    # The second part, and not the last: P0001.regional_spots alone is no table.
    return parts[0].endswith("_rois") or (
        len(parts) > 2 and parts[1] in {"regional_spots", "rois"}  # noqa: PLR2004
    )


def _is_plausible_input_file(path: Path) -> bool:
    """Determine if the given path may be an input file to parse.

    Parameters
    ----------
    path : Path
        Path to test as a plausible input file.

    Returns
    -------
    bool
        The result of the compound test.

    """
    return path.is_file() and path.suffix == ".csv" and _names_spots(path.name)


def _read_spots_table(path: Path) -> pd.DataFrame:
    """Read a table of regional spots, its columns named as looptrace 0.27.0 names them.

    A table that looptrace 0.26.x or an earlier release wrote has its columns renamed.
    The columns that list spot indices, separated by spaces, are read as text. Read as
    numbers, a column of single indices and blanks, as when no trace has more than two
    spots, would be floats; and without a column of text, pandas would give each row's
    values as floats, the indices and timepoint too.

    Parameters
    ----------
    path : Path
        Path to the table to read.

    Returns
    -------
    pd.DataFrame
        The table, its columns named as looptrace 0.27.0 names them.

    Raises
    ------
    pandas.errors.EmptyDataError
        If the file is empty.

    """
    data = pd.read_csv(path, dtype=_SPOT_INDICES_DTYPES)
    return data.rename(
        columns={
            old: new
            for old, new in LEGACY_COLUMN_NAMES.items()
            if new not in data.columns
        }
    )


def _parse_non_contributor_non_proximal_rois(
    path: Path,
) -> list[NonNuclearRoi | SingletonRoi | MergedRoi]:
    try:
        data = _read_spots_table(path)
    except EmptyDataError:
        logging.warning("Empty data file: %s", path)
        return []
    return [_parse_nucleus_labeled_record(row) for _, row in data.iterrows()]


def _parse_proximity_rejects(
    path: Path,
) -> list[tuple[RoiId, set[RoiId], Timepoint, Channel, BoundingBox3D]]:
    """Read the data from the given file and parse it into bounding boxes.

    Parameters
    ----------
    path : Path
        Path to data file from which to parse bounding boxes.

    Returns
    -------
    list of tuple[RoiId, set[RoiId], Timepoint, Channel, BoundingBox3D]
        List of tuples of ID, neighbors, time, channel, and bounding box.

    """
    try:
        spot_data = _read_spots_table(path)
    except EmptyDataError:
        logging.warning("Empty data file: %s", path)
        return []
    return _parse_proximity_rejects_table(spot_data)


def _parse_proximity_rejects_table(
    rois: pd.DataFrame,
) -> list[tuple[RoiId, set[RoiId], Timepoint, Channel, BoundingBox3D]]:
    return [
        (
            record[SPOT_INDEX_COLUMN],
            _parse_neighbors(record[TOO_CLOSE_SPOTS_COLUMN]),
            *_parse_time_channel_box_trio(record),
        )
        for _, record in rois.iterrows()
    ]


def _parse_neighbors(raw_value: str) -> set[RoiId]:
    values = list(map(int, raw_value.split(" ")))
    unique = set(values)
    if len(unique) == len(values):
        return unique
    raise ValueError(f"Repeated values are present among proximal neighbors: {values}")


def _record(row: "pd.Series[Any]") -> Record:
    """A table's row as a record, keyed by the column names.

    The names are strings, but pandas types the keys of to_dict only as Hashable.
    """
    return cast("Record", row.to_dict())


def _parse_merge_contributors(path: Path) -> list[MergeContributorRoi]:
    try:
        data = _read_spots_table(path)
    except EmptyDataError:
        logging.warning("Empty data file: %s", path)
        return []
    return [_parse_merge_contributor_record(row) for _, row in data.iterrows()]


def _parse_merge_contributor_record(row: "pd.Series[Any]") -> MergeContributorRoi:
    record: Record = _record(row)
    index: RoiId = record[SPOT_INDEX_COLUMN]
    merge_column_name = MERGE_OUTPUT_COLUMN
    raw_merge_index = record[merge_column_name]
    merge_index: RoiId
    if isinstance(raw_merge_index, RoiId):
        merge_index = raw_merge_index
    elif isinstance(raw_merge_index, str):
        merge_index = RoiId(raw_merge_index)
    else:
        raise TypeError(
            f"Got {type(raw_merge_index)}, not str or {RoiId.__name__}, from '{merge_column_name}': {raw_merge_index}"
        )
    time, channel, box = _parse_time_channel_box_trio(record)
    return MergeContributorRoi(
        id=index,
        timepoint=time,
        channel=channel,
        bounding_box=box,
        merge_index=merge_index,
    )


def _parse_nucleus_labeled_record(
    row: "pd.Series[Any]",
) -> NonNuclearRoi | SingletonRoi | MergedRoi:
    record: Record = _record(row)

    roi_id: RoiId = record[SPOT_INDEX_COLUMN]
    trace_id: Optional[TraceIdFrom0] = _parse_trace_id(record)
    # A table from before trace IDs were assigned has no trace partners either.
    trace_partners: set[RoiId] = _parse_roi_ids_field(record, key=TRACE_PARTNERS_COLUMN)
    # A merge's result lists the ROIs merged into it; any other ROI lists none.
    contributors: set[RoiId] = _parse_roi_ids_field(record, key=NEIGHBORS_COLUMN)
    time, channel, box = _parse_time_channel_box_trio(record)

    raw_nuc_num: int = record[NUCLEUS_COLUMN]
    if raw_nuc_num == 0:
        return NonNuclearRoi(
            id=roi_id,
            timepoint=time,
            channel=channel,
            bounding_box=box,
            contributors=contributors,
            traceId=trace_id,
            trace_partners=trace_partners,
        )
    nucleus = NucleusNumber(raw_nuc_num)
    if contributors:
        return MergedRoi(
            id=roi_id,
            timepoint=time,
            channel=channel,
            bounding_box=box,
            contributors=contributors,
            traceId=trace_id,
            trace_partners=trace_partners,
            nucleus_number=nucleus,
        )
    return SingletonRoi(
        id=roi_id,
        timepoint=time,
        channel=channel,
        bounding_box=box,
        traceId=trace_id,
        trace_partners=trace_partners,
        nucleus_number=nucleus,
    )


def _parse_trace_id(record: Record) -> Optional[TraceIdFrom0]:
    """Get a record's trace ID, or None for a table or a row without one.

    A column of trace IDs with a blank is read as floating-point numbers, so a
    whole number of any type is taken.
    """
    raw_value = record.get(TRACE_ID_COLUMN)
    if raw_value is None or pd.isna(raw_value):
        return None
    if isinstance(raw_value, (int, float)) and float(raw_value).is_integer():
        return TraceIdFrom0(int(raw_value))
    raise TypeError(
        f"Got {type(raw_value)}, not a whole number, from '{TRACE_ID_COLUMN}': {raw_value}"
    )


def _parse_roi_ids_field(
    row: Record,
    *,
    key: str,
    intra_field_delimiter: str = " ",
) -> set[RoiId]:
    # A table may lack the column, as one from before trace IDs lacks trace partners.
    raw_value = row.get(key)
    result: set[RoiId]
    if isinstance(raw_value, int):
        result = {raw_value}
    elif isinstance(raw_value, str):
        result = set(map(int, raw_value.split(intra_field_delimiter)))
    elif pd.isna(raw_value):
        result = set()
    else:
        raise TypeError(
            f"Got {type(raw_value)}, not str or int, from '{key}': {raw_value}"
        )
    return result


def _parse_time_channel_box_trio(
    row: "Record | pd.Series[Any]",
) -> tuple[Timepoint, Channel, BoundingBox3D]:
    record: Record = row if isinstance(row, dict) else _record(row)
    time = record[TIME_COLUMN]
    channel = record[CHANNEL_COLUMN]
    box = BoundingBox3D(
        center=Point3D(z=record[Z_COLUMN], y=record[Y_COLUMN], x=record[X_COLUMN]),
        zMin=record[Z_MIN_COLUMN],
        zMax=record[Z_MAX_COLUMN],
        yMin=record[Y_MIN_COLUMN],
        yMax=record[Y_MAX_COLUMN],
        xMin=record[X_MIN_COLUMN],
        xMax=record[X_MAX_COLUMN],
    )
    return time, channel, box


def _point_to_list(pt: Point3D) -> list[FloatLike]:
    """Flatten point coordinates to list.

    Parameters
    ----------
    pt : Point3D
        Point to flatten.

    Returns
    -------
    list of FloatLike
        [z, y, x].

    """
    return [pt.z, pt.y, pt.x]
