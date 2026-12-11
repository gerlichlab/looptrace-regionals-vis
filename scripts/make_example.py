"""Write the image store of the example folder, and the folder's record of it.

The example folder, ``looptrace_regionals_vis/examples``, holds a field of view's
tables of regional spots as looptrace 0.27.0 publishes them. This script writes beside
them a made-up image of the field of view, so that the folder opens with its image:

* ``P0001.zarr``, a store as looptrace 0.27.0 writes one: a zarr group in format 3,
  with the OME metadata (OME-Zarr 0.5) under ``ome``, the channels' names under
  ``metadata``, the (t, c, z, y, x) array at ``0`` with its dimension names, a chunk per
  z-plane and a shard per z-stack, compressed with Blosc zstd 5 and bit shuffle, and the
  ``nd2_metadata`` group. The image holds a Gaussian spot at each spot's center, in its
  channel and at its timepoint, and a bead in the other channel, on a background of
  0, the store's fill value. zarr writes no plane of the fill value alone, so the other
  timepoints, and the planes far from every spot, take no room, and the store stays
  small.
* ``P0001.image_store.json``, the record looptrace writes into the folder. Its path is
  one on the cluster that a user's machine doesn't have, so the plugin finds the copy
  in the folder, as a user's copy of a folder taken elsewhere would be found.

The store's shape, and where its spots are, come from the tables. The script is
deterministic: the same tables give the same store. Run it from the repository's root::

    python scripts/make_example.py
"""

import csv
import json
import math
import shutil
from pathlib import Path

import numpy as np
import zarr
from zarr.codecs import BloscCodec

EXAMPLES = (
    Path(__file__).resolve().parent.parent / "looptrace_regionals_vis" / "examples"
)
STORE_NAME = "P0001.zarr"
# A path on the cluster, which no user's machine has
RECORDED_STORE = (
    "/groups/example_lab/experiments/example/images_zarr3/seq_images_zarr/P0001.zarr"
)
VOXEL_UM = (0.3, 0.1075, 0.1075)  # z, y, x
CHANNEL_NAMES = ("Cy5", "Cy3")  # the spots' channel, and the bead's
# The store's fill value: zarr writes no chunk of it alone.
BACKGROUND = 0
SPOT_AMPLITUDE = 900.0
BEAD_AMPLITUDE = 3000.0
SIGMA_Z = 1.2  # slices
SIGMA_XY = 1.6  # pixels
# How far a Gaussian is drawn, in sigmas: beyond, it's below 1.1% of its peak. Each
# plane it reaches is written, so the reach sets the store's size.
REACH = 3
# A bead in the other channel, at the spots' timepoint: (z, y, x)
BEADS = ((15.0, 900.0, 1200.0),)


def spots_by_time_and_channel() -> dict[
    tuple[int, int], list[tuple[float, float, float]]
]:
    """Each timepoint and channel's spot centers, (z, y, x), from every table, once each."""
    centers: dict[tuple[int, int], set[tuple[float, float, float]]] = {}
    for table in sorted(EXAMPLES.glob("*.csv")):
        with table.open(newline="") as fh:
            for row in csv.DictReader(fh):
                key = (int(row["timepoint"]), int(row["spot_channel"]))
                z, y, x = (round(float(row[f"{axis}_center_px"]), 6) for axis in "zyx")
                centers.setdefault(key, set()).add((z, y, x))
    return {key: sorted(found) for key, found in sorted(centers.items())}


def image_shape() -> tuple[int, int, int, int, int]:
    """The smallest (t, c, z, y, x) that holds every spot's box: from the tables."""
    columns = ("timepoint", "z_max_px", "y_max_px", "x_max_px")
    tops = dict.fromkeys(columns, 0.0)
    for table in sorted(EXAMPLES.glob("*.csv")):
        with table.open(newline="") as fh:
            for row in csv.DictReader(fh):
                tops = {c: max(top, float(row[c])) for c, top in tops.items()}
    return (
        int(tops["timepoint"]) + 1,
        len(CHANNEL_NAMES),
        math.floor(tops["z_max_px"]) + 1,
        math.floor(tops["y_max_px"]) + 1,
        math.floor(tops["x_max_px"]) + 1,
    )


def draw_plane(
    plane: np.ndarray,
    z: int,
    centers: list[tuple[float, float, float]],
    amplitude: float,
) -> None:
    """Add a Gaussian at each center to the plane of slice z, within REACH sigmas of it."""
    reach = math.ceil(REACH * SIGMA_XY)
    for cz, cy, cx in centers:
        if abs(z - cz) > REACH * SIGMA_Z:
            continue
        y0, y1 = (
            max(0, math.floor(cy) - reach),
            min(plane.shape[0], math.floor(cy) + reach + 1),
        )
        x0, x1 = (
            max(0, math.floor(cx) - reach),
            min(plane.shape[1], math.floor(cx) + reach + 1),
        )
        yy, xx = np.ogrid[y0:y1, x0:x1]
        plane[y0:y1, x0:x1] += amplitude * np.exp(
            -((z - cz) ** 2) / (2 * SIGMA_Z**2)
            - ((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * SIGMA_XY**2)
        )


def write_store(store: Path) -> tuple[int, ...]:
    """Write the store, and give its array's shape."""
    shape = image_shape()
    _, n_c, n_z, n_y, n_x = shape
    shutil.rmtree(store, ignore_errors=True)
    root = zarr.open_group(str(store), mode="w", zarr_format=3)
    root.attrs["ome"] = {
        "version": "0.5",
        "multiscales": [
            {
                "name": f"seq_images_zarr_{store.name}",
                "datasets": [
                    {
                        "path": "0",
                        "coordinateTransformations": [
                            {"type": "scale", "scale": [1.0, 1.0, *VOXEL_UM]}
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
        ],
    }
    root.attrs["metadata"] = {
        "channelCount": n_c,
        **{f"channel_{i}": {"name": name} for i, name in enumerate(CHANNEL_NAMES)},
    }
    array = root.create_array(
        name="0",
        shape=shape,
        chunks=(1, 1, 1, n_y, n_x),
        shards=(1, 1, n_z, n_y, n_x),
        dtype=np.uint16,
        fill_value=BACKGROUND,
        compressors=BloscCodec(cname="zstd", clevel=5, shuffle="bitshuffle"),
        dimension_names=("t", "c", "z", "y", "x"),
    )
    spots = spots_by_time_and_channel()
    stacks = {key: (centers, SPOT_AMPLITUDE) for key, centers in spots.items()}
    # The bead, in the other channel, at the timepoint of the first spots
    (first_t, first_c), *_ = spots
    stacks[(first_t, (first_c + 1) % n_c)] = (list(BEADS), BEAD_AMPLITUDE)
    for (t, c), (centers, amplitude) in sorted(stacks.items()):
        stack = np.empty((n_z, n_y, n_x), dtype=np.uint16)
        for z in range(n_z):
            plane = np.full((n_y, n_x), BACKGROUND, dtype=np.float64)
            draw_plane(plane, z, centers, amplitude)
            stack[z] = np.rint(plane).astype(np.uint16)
        # A shard is written whole, as looptrace writes a z-stack.
        array[t, c] = stack
    root.create_group("nd2_metadata").attrs["files"] = []
    root.attrs["looptrace_conversion_complete"] = True
    return shape


def main() -> None:
    """Write the example store and record into the example folder."""
    shape = write_store(EXAMPLES / STORE_NAME)
    record = {"image_store": RECORDED_STORE, "image_shape": list(shape)}
    (EXAMPLES / "P0001.image_store.json").write_text(
        json.dumps(record, indent=2) + "\n"
    )
    size = sum(
        p.stat().st_size for p in (EXAMPLES / STORE_NAME).rglob("*") if p.is_file()
    )
    print(f"Wrote {EXAMPLES / STORE_NAME}, shape {shape}, {size} bytes")


if __name__ == "__main__":
    main()
