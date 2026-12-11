"""Finding the image store a field of view's folder names

From looptrace 0.27.0, the folder of a field of view's regional spots holds a record
of where the field of view's image store is, ``P0001.image_store.json``:

.. code-block:: json

    {
      "image_store": "/groups/<lab>/<experiment>/images_zarr3/seq_images_zarr/P0001.zarr",
      "image_shape": [91, 2, 51, 2048, 2048]
    }

``image_store`` is the store's path as the run reached it, and ``image_shape`` the
shape of its (t, c, z, y, x) array, which looptrace leaves out only when it can't read
the store's array metadata. The store is looked for at the recorded path, then inside
the folder, then, as ``images_zarr3/seq_images_zarr/P0001.zarr`` (the recorded path's
last three parts), in each folder above the folder: a share mounted under another
path, or an experiment folder moved or copied whole, still has the store there. The
first store found whose array has the recorded shape is the folder's.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Optional, cast

import dask.array as da
import zarr

# The record's file name ends in this; its first part is the folder's name, P0001.
RECORD_SUFFIX = ".image_store.json"
STORE_PATH_KEY = "image_store"
SHAPE_KEY = "image_shape"
# How many of the recorded path's last parts say where the store is in an experiment
# folder: images_zarr3/seq_images_zarr/P0001.zarr.
_LAYOUT_PART_COUNT = 3


# The axes of looptrace's image stores, and those the spots are drawn in, which lack c
STORE_AXES = ("t", "c", "z", "y", "x")
IMAGE_AXES = ("t", "z", "y", "x")
# An axis without a unit is in pixels, as napari-ome-zarr takes it.
DEFAULT_UNIT = "pixel"

RGB = tuple[float, float, float]


class ImageStoreRecordError(ValueError):
    """A record of the image store that can't be read"""


class ImageStoreError(ValueError):
    """A store whose image can't be shown with the spots"""


@dataclass(frozen=True, kw_only=True)
class ImageStoreRecord:
    """A field of view's record of its image store.

    Parameters
    ----------
    path : PurePosixPath
        The store's path as the looptrace run reached it, on the machine it ran on.
    shape : tuple of int, optional
        The shape of the store's (t, c, z, y, x) array, None if the record gives none.

    """

    path: PurePosixPath
    shape: Optional[tuple[int, ...]]


@dataclass(frozen=True, kw_only=True)
class StoreSearch:
    """Where a field of view's image store was looked for, and where it was found.

    Parameters
    ----------
    store : Path, optional
        The store found, None if none was.
    tried : list of tuple[Path, str]
        Each place looked at before the store was found, or every place if none was,
        with what was there.

    """

    store: Optional[Path]
    tried: list[tuple[Path, str]]


def record_paths(folder: Path) -> list[Path]:
    """List the records of an image store directly in a folder.

    Parameters
    ----------
    folder : Path
        The folder to look in.

    Returns
    -------
    list of Path
        Each file whose name ends in ``.image_store.json``, sorted by name.

    """
    return sorted(
        p for p in folder.iterdir() if p.name.endswith(RECORD_SUFFIX) and p.is_file()
    )


def read_record(path: Path) -> ImageStoreRecord:
    """Read a record of the image store.

    Parameters
    ----------
    path : Path
        The record's file.

    Returns
    -------
    ImageStoreRecord
        The store's recorded path, and its array's shape if the record gives it.

    Raises
    ------
    ImageStoreRecordError
        If the file can't be read as JSON, or has no ``image_store`` path, or an
        ``image_shape`` that is no list of whole numbers.

    """
    try:
        content = cast("object", json.loads(path.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ImageStoreRecordError(f"Can't read {path}: {error}") from error
    if not isinstance(content, Mapping):
        raise ImageStoreRecordError(f"{path} holds no JSON object")
    record = cast("Mapping[str, object]", content)
    store = record.get(STORE_PATH_KEY)
    if not isinstance(store, str) or not store:
        raise ImageStoreRecordError(f"{path} names no {STORE_PATH_KEY}")
    raw_shape = record.get(SHAPE_KEY)
    shape: Optional[tuple[int, ...]] = None
    if raw_shape is not None:
        if not isinstance(raw_shape, list) or not all(
            isinstance(n, int) and not isinstance(n, bool)
            for n in cast("list[object]", raw_shape)
        ):
            raise ImageStoreRecordError(
                f"{path} gives {SHAPE_KEY} {raw_shape!r}, not a list of whole numbers"
            )
        shape = tuple(cast("list[int]", raw_shape))
    return ImageStoreRecord(path=PurePosixPath(store), shape=shape)


def store_candidates(folder: Path, record: ImageStoreRecord) -> list[Path]:
    """List the places to look for a field of view's image store, in order.

    Parameters
    ----------
    folder : Path
        The field of view's folder, which holds the record.
    record : ImageStoreRecord
        The folder's record of its image store.

    Returns
    -------
    list of Path
        The recorded path; the store's name in the folder; and the recorded path's
        last three parts, ``images_zarr3/seq_images_zarr/P0001.zarr``, in each
        folder above the folder, nearest first, as the folder is reached and as
        its links resolve. Each place once.

    """
    layout = record.path.parts[-_LAYOUT_PART_COUNT:]
    above = [*folder.absolute().parents, *folder.resolve().parents]
    candidates = [
        Path(record.path),
        folder / record.path.name,
        *(ancestor.joinpath(*layout) for ancestor in above),
    ]
    return list(dict.fromkeys(candidates))


def find_store(folder: Path, record: ImageStoreRecord) -> StoreSearch:
    """Find a field of view's image store.

    Parameters
    ----------
    folder : Path
        The field of view's folder, which holds the record.
    record : ImageStoreRecord
        The folder's record of its image store.

    Returns
    -------
    StoreSearch
        The first store, in the order of ``store_candidates``, whose array has the
        recorded shape, or any shape if the record gives none, and what was found
        at each place looked at before it.

    """
    tried: list[tuple[Path, str]] = []
    for candidate in store_candidates(folder, record):
        if not is_store(candidate):
            tried.append((candidate, "no store"))
            continue
        try:
            shape = store_shape(candidate)
        except (OSError, ValueError, KeyError, TypeError) as error:
            tried.append((candidate, f"a store whose image can't be read: {error}"))
            continue
        if record.shape is not None and shape != record.shape:
            tried.append(
                (candidate, f"a store of shape {list(shape)}, not {list(record.shape)}")
            )
            continue
        return StoreSearch(store=candidate, tried=tried)
    return StoreSearch(store=None, tried=tried)


def is_store(path: Path) -> bool:
    """Whether a path is a zarr group, in zarr format 3 or 2.

    Parameters
    ----------
    path : Path
        The path to look at.

    Returns
    -------
    bool
        Whether the path is a folder with a group's metadata.

    """
    try:
        if (path / ".zgroup").is_file():
            return True
        zarr_json = path / "zarr.json"
        if not zarr_json.is_file():
            return False
        node_type = cast(
            "object",
            json.loads(zarr_json.read_text(encoding="utf-8")).get("node_type"),
        )
    except (OSError, UnicodeDecodeError, ValueError, AttributeError):
        return False
    return node_type == "group"


def store_shape(store: Path) -> tuple[int, ...]:
    """Read the shape of a store's image array.

    Parameters
    ----------
    store : Path
        The store, a zarr group.

    Returns
    -------
    tuple of int
        The shape of the array the store's OME metadata names, or of its ``0`` if
        the metadata names none.

    """
    # The stores zarr accepts include fsspec's, and fsspec ships no type information,
    # so pyright can't know the whole signature.
    group = zarr.open_group(str(store), mode="r")  # pyright: ignore[reportUnknownMemberType]
    return image_array(group).shape


def image_array(group: zarr.Group) -> "zarr.Array[Any]":
    """Get a store's image array.

    Parameters
    ----------
    group : zarr.Group
        The store.

    Returns
    -------
    zarr.Array
        The array at the path of the first dataset of the store's OME multiscales,
        or at ``0`` if the store has no OME multiscales.

    Raises
    ------
    KeyError
        If the store holds nothing at that path.
    TypeError
        If what the store holds there is no array.

    """
    multiscale = ome_multiscale(dict(group.attrs))
    path = "0"
    if multiscale is not None:
        datasets = cast("Sequence[Mapping[str, Any]]", multiscale.get("datasets", []))
        if datasets and isinstance(datasets[0].get("path"), str):
            path = cast("str", datasets[0]["path"])
    node = group[path]
    if not isinstance(node, zarr.Array):
        raise TypeError(f"The store's {path} is no array")
    return node


def ome_multiscale(attributes: Mapping[str, Any]) -> Optional[Mapping[str, Any]]:
    """Get a store's first OME multiscale, if it has one.

    Parameters
    ----------
    attributes : Mapping[str, Any]
        The store's attributes.

    Returns
    -------
    Mapping[str, Any] or None
        The first entry of the ``multiscales`` under ``ome`` (OME-Zarr 0.5), or at the
        top (0.4), None if there is none.

    """
    ome = attributes.get("ome")
    holder = cast("Mapping[str, Any]", ome) if isinstance(ome, Mapping) else attributes
    multiscales = holder.get("multiscales")
    if isinstance(multiscales, list) and multiscales:
        first = cast("list[object]", multiscales)[0]
        if isinstance(first, Mapping):
            return cast("Mapping[str, Any]", first)
    return None


@dataclass(frozen=True, kw_only=True)
class StoreImage:
    """A field of view's image, as its store gives it, and the frame it's shown in.

    The frame is the one napari-ome-zarr gives a store's image: a layer per channel,
    (t, z, y, x), scaled and with units by the store's OME metadata. The spots, drawn
    in it too, line up with the image, and with the store opened by napari-ome-zarr.

    Parameters
    ----------
    path : Path
        The store.
    pixels : dask.array.Array
        The (t, c, z, y, x) image, read only as napari shows it.
    scale : tuple of float
        A voxel's size in t, z, y and x, by the store's OME metadata, 1 where it
        gives none.
    units : tuple of str
        The units of t, z, y and x, by the store's OME metadata, pixels where it
        gives none.
    channel_names : tuple of str or None
        Each channel's name, by the ND2 metadata looptrace keeps in the store, None
        where it gives none.
    channel_colors : tuple of RGB or None
        Each channel's color, by the store's OME metadata, None where it gives none.

    """

    path: Path
    pixels: da.Array
    scale: tuple[float, float, float, float]
    units: tuple[str, str, str, str]
    channel_names: tuple[Optional[str], ...]
    channel_colors: tuple[Optional[RGB], ...]

    @property
    def shape(self) -> tuple[int, ...]:
        """The shape of the (t, c, z, y, x) image."""
        return tuple(int(n) for n in self.pixels.shape)


def open_store(store: Path) -> StoreImage:
    """Open a field of view's image store, to show its image with the spots.

    Parameters
    ----------
    store : Path
        The store, a zarr group.

    Returns
    -------
    StoreImage
        The store's image, read lazily, in the frame napari-ome-zarr gives it.

    Raises
    ------
    ImageStoreError
        If the store's image isn't (t, c, z, y, x), by its OME axes, its array's
        dimension names or, without either, its number of dimensions.

    """
    # The stores zarr accepts include fsspec's, and fsspec ships no type information,
    # so pyright can't know the whole signature.
    group = zarr.open_group(str(store), mode="r")  # pyright: ignore[reportUnknownMemberType]
    attributes = dict(group.attrs)
    array = image_array(group)
    multiscale = ome_multiscale(attributes) or {}
    axes = _axes(multiscale, array)
    if axes != STORE_AXES:
        raise ImageStoreError(
            f"The image of {store} has axes {list(axes)}, not {list(STORE_AXES)}"
        )
    scale = _scale(multiscale)
    units = _units(multiscale)
    n_channels = array.shape[STORE_AXES.index("c")]
    return StoreImage(
        path=store,
        pixels=da.from_zarr(array),  # pyright: ignore[reportUnknownMemberType]
        scale=(scale[0], scale[2], scale[3], scale[4]),
        units=(units[0], units[2], units[3], units[4]),
        channel_names=_channel_names(attributes, n_channels),
        channel_colors=_channel_colors(attributes, n_channels),
    )


def _axes(multiscale: Mapping[str, Any], array: "zarr.Array[Any]") -> tuple[str, ...]:
    """The image's axes: by the OME metadata, or the array's dimension names."""
    raw_axes = multiscale.get("axes")
    if isinstance(raw_axes, list):
        return tuple(
            str(cast("Mapping[str, Any]", axis).get("name"))
            if isinstance(axis, Mapping)
            else str(axis)
            for axis in cast("list[object]", raw_axes)
        )
    names = cast("object", getattr(array.metadata, "dimension_names", None))
    if isinstance(names, tuple) and all(
        isinstance(n, str) for n in cast("tuple[object, ...]", names)
    ):
        return cast("tuple[str, ...]", names)
    return STORE_AXES if array.ndim == len(STORE_AXES) else ("?",) * array.ndim


def _scale(multiscale: Mapping[str, Any]) -> list[float]:
    """A voxel's size on each axis, by the first dataset's scale, 1 if it gives none."""
    datasets = cast("Sequence[Mapping[str, Any]]", multiscale.get("datasets") or [])
    transforms: Sequence[Mapping[str, Any]] = []
    if datasets:
        transforms = cast(
            "Sequence[Mapping[str, Any]]",
            datasets[0].get("coordinateTransformations") or [],
        )
    for transform in transforms:
        values = cast("object", transform.get("scale"))
        if transform.get("type") == "scale" and isinstance(values, list):
            return [float(v) for v in cast("list[float]", values)]
    return [1.0] * len(STORE_AXES)


def _units(multiscale: Mapping[str, Any]) -> list[str]:
    """Each axis' unit, by the OME axes, pixels where they give none."""
    raw_axes = multiscale.get("axes")
    units = [DEFAULT_UNIT] * len(STORE_AXES)
    if isinstance(raw_axes, list):
        for i, axis in enumerate(cast("list[object]", raw_axes)[: len(STORE_AXES)]):
            if isinstance(axis, Mapping):
                unit = cast("Mapping[str, Any]", axis).get("unit")
                if isinstance(unit, str) and unit:
                    units[i] = unit
    return units


def _channel_names(
    attributes: Mapping[str, Any], n_channels: int
) -> tuple[Optional[str], ...]:
    """Each channel's name, from the ND2 metadata looptrace keeps under ``metadata``."""
    metadata = attributes.get("metadata")
    names: list[Optional[str]] = [None] * n_channels
    if isinstance(metadata, Mapping):
        for i in range(n_channels):
            channel = cast("Mapping[str, Any]", metadata).get(f"channel_{i}")
            if isinstance(channel, Mapping):
                name = cast("Mapping[str, Any]", channel).get("name")
                if isinstance(name, str) and name:
                    names[i] = name
    return tuple(names)


def _channel_colors(
    attributes: Mapping[str, Any], n_channels: int
) -> tuple[Optional[RGB], ...]:
    """Each channel's color, from OME's ``omero`` block, as napari-ome-zarr reads it.

    A color is six hexadecimal digits, RRGGBB; the block's greyscale model leaves
    every channel without one. looptrace writes no ``omero`` block.
    """
    ome = attributes.get("ome")
    holder = cast("Mapping[str, Any]", ome) if isinstance(ome, Mapping) else attributes
    omero = holder.get("omero")
    colors: list[Optional[RGB]] = [None] * n_channels
    if not isinstance(omero, Mapping):
        return tuple(colors)
    omero = cast("Mapping[str, Any]", omero)
    rdefs = omero.get("rdefs")
    if (
        isinstance(rdefs, Mapping)
        and cast("Mapping[str, Any]", rdefs).get("model") == "greyscale"
    ):
        return tuple(colors)
    channels = omero.get("channels")
    if isinstance(channels, list):
        for i, channel in enumerate(cast("list[object]", channels)[:n_channels]):
            if not isinstance(channel, Mapping):
                continue
            color = cast("Mapping[str, Any]", channel).get("color")
            if isinstance(color, str) and len(color) == 6:  # noqa: PLR2004
                try:
                    colors[i] = cast(
                        "RGB",
                        tuple(int(color[j : j + 2], 16) / 255 for j in (0, 2, 4)),
                    )
                except ValueError:
                    continue
    return tuple(colors)
