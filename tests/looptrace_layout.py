"""Image stores and folders of regional spots laid out as looptrace 0.27.0 writes them.

A store is a zarr group in format 3, as looptrace's conversion writes it: the OME
metadata (OME-Zarr 0.5) under ``ome``, the ND2 sample with each channel's name under
``metadata``, the (t, c, z, y, x) array at ``0``, with its dimension names, a chunk per
z-plane and a shard per z-stack, and the ``nd2_metadata`` group beside it. A field of
view's folder of regional spots, ``regional_spots_visualization/P0001/``, sits in the
analysis folder's B13 block, in a nuclei branch's folder when the run has branches,
and holds the field of view's tables and its record of the store.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import numpy as np
import zarr

AXES = ("t", "c", "z", "y", "x")
VOXEL_UM = (0.3, 0.1075, 0.1075)  # z, y, x
# A voxel holds a background value between these, but at a spot's center.
BACKGROUND = (100, 200)
MARKER = 60000


@dataclass(frozen=True)
class Spot:
    """A regional spot of a test folder: its index, timepoint, channel and center."""

    index: int
    timepoint: int
    channel: int
    z: float
    y: float
    x: float
    trace: int = 0
    nucleus: int = 1

    def center_voxel(self) -> tuple[int, int, int, int, int]:
        """The (t, c, z, y, x) voxel of the spot's center."""
        return (
            self.timepoint,
            self.channel,
            round(self.z),
            round(self.y),
            round(self.x),
        )


# Half a box's size in each of z, y and x, in pixels.
HALF_BOX = (1.5, 3.0, 3.0)


def write_store(
    store: Path,
    *,
    shape: Sequence[int],
    spots: Sequence[Spot] = (),
    voxel_um: Sequence[float] = VOXEL_UM,
    channel_names: Optional[Sequence[str]] = None,
    channel_colors: Optional[Sequence[str]] = None,
    multiscales: bool = True,
) -> np.ndarray:
    """Write a store as looptrace does, and give the pixels written.

    Each voxel holds a background value, but each spot's center voxel, at its
    timepoint and channel, which holds ``MARKER`` plus the spot's index. Given
    ``channel_colors``, the store's OME metadata has an ``omero`` block with them,
    which looptrace doesn't write. Without ``multiscales``, the store has OME metadata
    without multiscales, as a store converted from one without them has.
    """
    store.parent.mkdir(parents=True, exist_ok=True)
    root = zarr.open_group(str(store), mode="w", zarr_format=3)
    ome: dict[str, Any] = {"version": "0.5"}
    if multiscales:
        ome["multiscales"] = [
            {
                "name": f"seq_images_zarr_{store.name}",
                "datasets": [
                    {
                        "path": "0",
                        "coordinateTransformations": [
                            {"type": "scale", "scale": [1.0, 1.0, *voxel_um]}
                        ],
                    }
                ],
                "axes": [
                    {"name": "t", "type": "time", "unit": "minute"},
                    {"name": "c", "type": "channel"},
                    {"name": "z", "type": "space", "unit": "micrometer"},
                    {"name": "y", "type": "space", "unit": "micrometer"},
                    {"name": "x", "type": "space", "unit": "micrometer"},
                ],
            }
        ]
    if channel_colors is not None:
        ome["omero"] = {
            "channels": [
                {"color": color, "label": f"channel {i}", "active": True}
                for i, color in enumerate(channel_colors)
            ],
            "rdefs": {"model": "color"},
        }
    root.attrs["ome"] = ome
    root.attrs["metadata"] = {
        "channelCount": shape[1],
        **{
            f"channel_{i}": {"name": name} for i, name in enumerate(channel_names or [])
        },
    }
    n_t, _, n_z, n_y, n_x = shape
    array = root.create_array(
        name="0",
        shape=tuple(shape),
        chunks=(1, 1, 1, n_y, n_x),
        shards=(1, 1, n_z, n_y, n_x),
        dtype=np.uint16,
        fill_value=0,
        dimension_names=AXES,
    )
    rng = np.random.default_rng(0)
    pixels = rng.integers(*BACKGROUND, size=tuple(shape), dtype=np.uint16)
    for spot in spots:
        voxel = spot.center_voxel()
        if all(0 <= v < n for v, n in zip(voxel, shape, strict=True)):
            pixels[voxel] = MARKER + spot.index
    array[:] = pixels
    root.create_group("nd2_metadata").attrs["files"] = [{} for _ in range(n_t)]
    root.attrs["looptrace_conversion_complete"] = True
    return pixels


def write_record(
    folder: Path, *, store: str, shape: Optional[Sequence[int]] = None
) -> Path:
    """Write a field of view's record of its image store, as looptrace does.

    looptrace runs on Linux, so the store's path is a POSIX path: a test writes one,
    with forward slashes, on Windows too.
    """
    record: dict[str, object] = {"image_store": store}
    if shape is not None:
        record["image_shape"] = list(shape)
    path = folder / f"{folder.name}.image_store.json"
    path.write_text(json.dumps(record, indent=2) + "\n")
    return path


_COLUMNS = (
    "spot_index,field_of_view,timepoint,spot_channel,z_center_px,y_center_px,"
    "x_center_px,z_min_px,z_max_px,y_min_px,y_max_px,x_min_px,x_max_px"
)
_STEPS = "proximity_assessed.post_merge.nuclei_labeled.nuclei_filtered"


def _spot_columns(spot: Spot, fov: str) -> str:
    half_z, half_y, half_x = HALF_BOX
    return (
        f"{spot.index},{fov},{spot.timepoint},{spot.channel},"
        f"{spot.z},{spot.y},{spot.x},"
        f"{spot.z - half_z},{spot.z + half_z},{spot.y - half_y},{spot.y + half_y},"
        f"{spot.x - half_x},{spot.x + half_x}"
    )


def write_tables(
    folder: Path, *, spots: Sequence[Spot], rejected: Sequence[Spot] = ()
) -> None:
    """Write a field of view's tables, as looptrace 0.27.0 names them and their columns.

    The spots go into the table with trace IDs, each its own singleton, in a nucleus
    or outside every nucleus as its ``nucleus`` says, and ``rejected`` into the
    table of spots rejected for being too close to another; the table of merge
    contributors has a header alone.
    """
    folder.mkdir(parents=True, exist_ok=True)
    fov = folder.name
    stem = f"{fov}.regional_spots.proximity_assessed"
    rows = [
        _COLUMNS
        + ",neighbor_indices,nucleus_id,trace_id,trace_group,trace_partner_indices,has_all_trace_partners"
    ]
    rows.extend(
        f"{_spot_columns(spot, fov)},,{spot.nucleus},{spot.trace},,," for spot in spots
    )
    (
        folder / f"{fov}.regional_spots.{_STEPS}.proximity_accepted.with_trace_ids.csv"
    ).write_text("\n".join(rows) + "\n")
    rows = [_COLUMNS + ",too_close_spot_indices"]
    rows.extend(f"{_spot_columns(spot, fov)},{spots[0].index}" for spot in rejected)
    (folder / f"{fov}.regional_spots.{_STEPS}.proximity_rejected.csv").write_text(
        "\n".join(rows) + "\n"
    )
    (folder / f"{stem}.merge_or_discard_contributors.csv").write_text(
        _COLUMNS + ",merge_output_index\n"
    )


@dataclass(frozen=True)
class Experiment:
    """An experiment folder: its store, and the folder of its field of view's spots."""

    root: Path
    store: Path
    fov_folder: Path
    pixels: np.ndarray


def make_experiment(
    root: Path,
    *,
    shape: Sequence[int],
    spots: Sequence[Spot],
    rejected: Sequence[Spot] = (),
    branch: Optional[str] = None,
    record: bool = True,
    channel_names: Optional[Sequence[str]] = None,
    channel_colors: Optional[Sequence[str]] = None,
    multiscales: bool = True,
) -> Experiment:
    """Lay out an experiment folder as looptrace 0.27.0 does, for field of view P0001.

    The store is ``images_zarr3/seq_images_zarr/P0001.zarr``, and the field of view's
    folder ``Analysis_001/[branch/]B13_REGIONAL_SPOT_POOLING/regional_spots_visualization/P0001``,
    with a record of the store, by its absolute path, unless ``record`` is false.
    """
    store = root / "images_zarr3" / "seq_images_zarr" / "P0001.zarr"
    pixels = write_store(
        store,
        shape=shape,
        spots=[*spots, *rejected],
        channel_names=channel_names,
        channel_colors=channel_colors,
        multiscales=multiscales,
    )
    analysis = root / "Analysis_001"
    if branch is not None:
        analysis /= branch
    fov_folder = (
        analysis
        / "B13_REGIONAL_SPOT_POOLING"
        / "regional_spots_visualization"
        / "P0001"
    )
    write_tables(fov_folder, spots=spots, rejected=rejected)
    if record:
        write_record(fov_folder, store=store.absolute().as_posix(), shape=shape)
    return Experiment(root=root, store=store, fov_folder=fov_folder, pixels=pixels)


def copy_tables(folder: Path, target: Path) -> Path:
    """Copy a folder's tables alone, without its record of the image store or the store.

    The bundled example folder holds a store and a record of it, so it opens with its
    image; a copy of its tables opens in pixels, as a folder from before looptrace
    0.27.0 does, which the tests of the tables' reading compare with the legacy tables.
    """
    target.mkdir(parents=True, exist_ok=True)
    for table in sorted(folder.glob("*.csv")):
        (target / table.name).write_bytes(table.read_bytes())
    return target
