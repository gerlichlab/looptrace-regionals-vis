"""Tools for creating the reader of regional points data"""

import logging
from collections import Counter
from collections.abc import Callable, Sized
from enum import Enum
from pathlib import Path
from typing import Any, Literal, Optional, cast

import pandas as pd
from gertils.types import NucleusNumber, TraceIdFrom0
from pandas.errors import EmptyDataError

from .bounding_box import BoundingBox3D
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
FullDataLayer = tuple[list[list[list[int | FloatLike]]], LayerParams, Literal["shapes"]]
IdAndContributors = tuple[RoiId, set[RoiId]]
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


def get_reader(path: PathOrPaths) -> Optional[Reader]:  # noqa: PLR0915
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
        with more than one table of a kind, or with more than one table of
        ROIs of no kind the plugin reads.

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

    # See if the contents of the folder have at most 1 of each kind of data.
    count_by_kind = Counter(
        InputFileContentType.from_filepath(f)
        for f in path.iterdir()
        if _is_plausible_input_file(f)
    )
    if any(n != 1 for n in count_by_kind.values()):
        do_not_parse(
            f"Count of file by data kind doesn't support reading from {path}: {count_by_kind}"
        )
        return None

    # Create the parser.
    def build_layers(folder: PathLike) -> list[FullDataLayer]:  # noqa: PLR0915
        # Map (uniquely!) each data kind/status to a file to parse.
        file_by_kind: dict[InputFileContentType, Path] = {}
        for fp in filter(_is_plausible_input_file, Path(folder).iterdir()):
            kind = InputFileContentType.from_filepath(fp)
            if kind is None:
                continue
            if kind in file_by_kind:
                # should already be guarded by the decision to parse or not, so it's exceptional.
                raise KeyError(
                    f"Data kind {kind} already found in {folder}: {file_by_kind[kind]}"
                )  # pragma: no cover
            file_by_kind[kind] = fp

        layers: list[FullDataLayer] = []

        # Each file type may have a particular parse strategy.
        for file_type, file_path in file_by_kind.items():
            logging.debug(
                "Processing data for file type %s: %s", file_type.name, file_path
            )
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

            # For some file types, this loop is trivial (single-element rois_by_type).
            for roi_type, rois in rois_by_type.items():
                try:
                    layer_color: str = rois[0].color
                except IndexError:
                    logging.warning(f"No ROIs of type {roi_type}")  # noqa: G004
                    continue

                # 1. build up the points for a layer.
                corners: list[list[list[int | FloatLike]]] = []
                shapes: list[str] = []
                for r in rois:
                    for (
                        q1,
                        q2,
                        q3,
                        q4,
                        is_center_slice,
                    ) in r.bounding_box.iter_z_slices_nonnegative():
                        corners.append(
                            [
                                [r.timepoint, r.channel, *_point_to_list(pt)]
                                for pt in [q1, q2, q3, q4]
                            ]
                        )
                        shapes.append("rectangle" if is_center_slice else "ellipse")
                logging.debug(
                    "Point count for ROI type %s: %d", roi_type.__name__, len(corners)
                )

                # 2. Build up collection of layer parameters.
                params: dict[str, object] = {
                    # We need these parameters regardless of the ROI type
                    "name": roi_type.__name__,
                    "shape_type": shapes,
                    "face_color": "transparent",
                    COLOR_PARAMS_KEY: layer_color,
                }

                features: dict[str, Sized] = {}
                format_string_parts: list[str] = []

                # 3. Add text if necessary based on ROI type.
                # Add the merge index for merge input or output record.
                # Add the trace ID whenever > 1 ROI is in the same trace.
                if roi_type in [MergeContributorRoi, MergedRoi, SingletonRoi]:
                    if roi_type in [MergeContributorRoi, MergedRoi]:
                        features.update(
                            {
                                "mergeId": [
                                    r.id if isinstance(r, MergedRoi) else r.merge_index
                                    for r in cast(
                                        "list[MergeContributorRoi | MergedRoi]", rois
                                    )
                                    for _ in r.bounding_box.iter_z_slices_nonnegative()
                                ]
                            }
                        )
                        # NB: this is more like "ID after merge step", so it applies
                        # even to the singleton ROIs.
                        format_string_parts.append("i={mergeId}")
                    if roi_type in [MergedRoi, SingletonRoi]:
                        logging.debug(
                            "Adding trace IDs to display for ROIs of type: %s",
                            roi_type.__name__,
                        )
                        features.update(
                            {
                                "traceId": [
                                    r.traceId.get
                                    for r in cast(
                                        "list[MergedRoi | SingletonRoi]", rois
                                    )
                                    for _ in r.bounding_box.iter_z_slices_nonnegative()
                                ]
                            }
                        )
                        format_string_parts.append("t={traceId}")
                    if roi_type == SingletonRoi:
                        if display_roi_id_for_singletons():
                            logging.debug(
                                "Adding ROI ID to display for ROIs of type: %s",
                                roi_type.__name__,
                            )
                            features.update(
                                {
                                    "roiId": [
                                        r.id
                                        for r in cast("list[SingletonRoi]", rois)
                                        for _ in r.bounding_box.iter_z_slices_nonnegative()
                                    ]
                                }
                            )
                            # NB: this ROI set is disjoint with other which generates a i=... format string
                            format_string_parts.append("i={roiId}")
                        else:
                            logging.debug(
                                "Skipping addition of ROI IDs for ROIs of type: %s",
                                roi_type.__name__,
                            )
                elif roi_type == ProximityRejectedRoi:
                    # Checked at run time, though the setting is annotated as an int.
                    match cast(
                        "object", get_maximum_number_of_proximity_partners_to_display()
                    ):
                        case 0:
                            logging.debug(
                                "Skipping annotation for ROIs of type: %s",
                                roi_type.__name__,
                            )
                        case int(max_neighbors):
                            logging.debug(
                                "Adding annotation for ROIs of type: %s",
                                roi_type.__name__,
                            )
                            features = {
                                "proximityAnnotation": [
                                    f"{r.id}: {_get_proximity_rejects_neighbors_text(r, limit=max_neighbors)}"
                                    for r in cast("list[ProximityRejectedRoi]", rois)
                                    for _ in r.bounding_box.iter_z_slices_nonnegative()
                                ]
                            }
                            format_string_parts.append("{proximityAnnotation}")
                        case x:
                            raise TypeError(
                                f"Expected an integer for maximum number of proximity partners to display, but got {type(x).__name__}"
                            )

                if features:
                    if not format_string_parts:
                        raise RuntimeError(
                            "Features is nonempty but format string parts is empty"
                        )
                    text_properties: dict[str, object] = {
                        "string": ", ".join(format_string_parts),
                        "size": TEXT_SIZE,
                        "color": layer_color,
                    }
                    params.update({"features": features, "text": text_properties})
                    logging.debug(
                        "Feature counts: %s",
                        ", ".join(f"{k} -> {len(vs)}" for k, vs in features.items()),
                    )

                # 4. Add the layer to the growing collection.
                layers.append((corners, params, "shapes"))

        return layers

    return build_layers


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
    rois: list[NonNuclearRoi | SingletonRoi | MergedRoi] = []
    try:
        data = _read_spots_table(path)
    except EmptyDataError:
        logging.warning("Empty data file: %s", path)
        return []
    for _, row in data.iterrows():
        (
            roiId,
            time,
            channel,
            box,
            traceId,
            trace_partners,
            maybe_nuc_num,
            maybe_id_and_contribs,
        ) = _parse_nucleus_labeled_record(row)
        roi: NonNuclearRoi | SingletonRoi | MergedRoi
        match (maybe_nuc_num, maybe_id_and_contribs):
            case (None, _):
                roi = NonNuclearRoi(timepoint=time, channel=channel, bounding_box=box)
            case (nuc_num, None):
                roi = SingletonRoi(
                    id=roiId,
                    timepoint=time,
                    channel=channel,
                    bounding_box=box,
                    traceId=traceId,
                    trace_partners=trace_partners,
                    nucleus_number=nuc_num,
                )
            case (nuc_num, (main_id, contrib_ids)):
                roi = MergedRoi(
                    id=main_id,
                    timepoint=time,
                    channel=channel,
                    bounding_box=box,
                    nucleus_number=nuc_num,
                    traceId=traceId,
                    trace_partners=trace_partners,
                    contributors=contrib_ids,
                )
            case _:
                raise Exception(  # noqa: TRY002
                    f"Could not determine how to build ROI! maybe_nuc_num={maybe_nuc_num}, maybe_id_and_contribs={maybe_id_and_contribs}"
                )
        rois.append(roi)
    return rois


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
) -> tuple[
    RoiId,
    Timepoint,
    Channel,
    BoundingBox3D,
    TraceIdFrom0,
    set[RoiId],
    Optional[NucleusNumber],
    Optional[IdAndContributors],
]:
    record: Record = _record(row)

    roiId: RoiId = record[SPOT_INDEX_COLUMN]
    traceId: TraceIdFrom0 = TraceIdFrom0(record[TRACE_ID_COLUMN])
    trace_partners: set[RoiId] = _parse_roi_ids_field(record, key=TRACE_PARTNERS_COLUMN)

    raw_nuc_num: int = record[NUCLEUS_COLUMN]
    maybe_nuc_num: Optional[NucleusNumber] = (
        None if raw_nuc_num == 0 else NucleusNumber(raw_nuc_num)
    )

    merge_column_name = NEIGHBORS_COLUMN
    id_and_contribs: Optional[IdAndContributors]
    raw_merge_indices = record[merge_column_name]
    if (
        raw_merge_indices is None
        or raw_merge_indices == ""
        or pd.isna(raw_merge_indices)
    ):
        id_and_contribs = None
    else:
        roi_id: RoiId = record[SPOT_INDEX_COLUMN]
        contribs = _parse_roi_ids_field(record, key=merge_column_name)
        id_and_contribs = (roi_id, contribs)

    time, channel, box = _parse_time_channel_box_trio(record)

    return (
        roiId,
        time,
        channel,
        box,
        traceId,
        trace_partners,
        maybe_nuc_num,
        id_and_contribs,
    )


def _parse_roi_ids_field(
    row: Record,
    *,
    key: str,
    intra_field_delimiter: str = " ",
) -> set[RoiId]:
    raw_value = row[key]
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
