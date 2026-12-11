"""The image a folder's record names, and the spots in its frame, as napari gets them"""

import json
import shutil
import warnings
from pathlib import Path
from typing import Any, cast

import dask.array as da
import numpy as np
import pytest
from looptrace_layout import (
    HALF_BOX,
    VOXEL_UM,
    Spot,
    make_experiment,
    write_record,
    write_store,
)

from looptrace_regionals_vis import get_package_examples_folder
from looptrace_regionals_vis.image_store import (
    IMAGE_AXES,
    ImageStoreError,
    find_store,
    open_store,
    read_record,
    record_paths,
    store_shape,
)
from looptrace_regionals_vis.reader import PixelModeWarning, get_reader

SHAPE = (4, 3, 6, 32, 40)  # t, c, z, y, x
SCALE = (1.0, *VOXEL_UM)
UNITS = ("minute", "micrometer", "micrometer", "micrometer")
CHANNELS = ["DAPI", "Cy5 FISH", "Cy3 FISH"]
# Two spots in channel 1, one near the image's top slice; one rejected for being too
# close, in channel 1 too
SPOTS = [
    Spot(index=0, timepoint=2, channel=1, z=3.2, y=10.4, x=20.6),
    Spot(index=1, timepoint=1, channel=1, z=5.0, y=25.0, x=33.0, trace=1),
]
REJECTED = [Spot(index=7, timepoint=0, channel=1, z=3.2, y=10.4, x=20.6)]
# A spot in another channel
OTHER_CHANNEL = Spot(index=2, timepoint=3, channel=2, z=1.0, y=5.0, x=8.0, trace=2)


def read(folder) -> list[tuple[Any, dict[str, Any], str]]:
    reader = get_reader(folder)
    assert reader is not None
    return cast("list[tuple[Any, dict[str, Any], str]]", reader(folder))


def by_type(layers, kind):
    return [(data, params) for data, params, k in layers if k == kind]


# The store's image


def test_a_store_s_image_is_lazy_and_in_its_ome_frame(tmp_path):
    write_store(tmp_path / "P0001.zarr", shape=SHAPE, channel_names=CHANNELS)
    image = open_store(tmp_path / "P0001.zarr")
    assert isinstance(image.pixels, da.Array)
    assert image.shape == SHAPE
    assert image.scale == SCALE
    assert image.units == UNITS
    assert image.channel_names == tuple(CHANNELS)
    assert image.channel_colors == (None, None, None)


def test_a_store_without_multiscales_is_in_pixels(tmp_path):
    write_store(tmp_path / "P0001.zarr", shape=SHAPE, multiscales=False)
    image = open_store(tmp_path / "P0001.zarr")
    # The axes come from the array's dimension names.
    assert image.scale == (1.0, 1.0, 1.0, 1.0)
    assert image.units == ("pixel",) * 4
    assert image.channel_names == (None, None, None)


def test_a_store_s_channel_colors_are_its_omero_colors(tmp_path):
    write_store(
        tmp_path / "P0001.zarr",
        shape=SHAPE,
        channel_colors=["0000FF", "FF0000", "00FF00"],
    )
    image = open_store(tmp_path / "P0001.zarr")
    assert image.channel_colors == ((0, 0, 1), (1, 0, 0), (0, 1, 0))


def test_a_store_whose_image_isn_t_t_c_z_y_x_can_t_be_shown(tmp_path):
    store = tmp_path / "P0001.zarr"
    write_store(store, shape=SHAPE)
    metadata = json.loads((store / "zarr.json").read_text())
    multiscale = metadata["attributes"]["ome"]["multiscales"][0]
    multiscale["axes"] = [{"name": n} for n in ("c", "t", "z", "y", "x")]
    (store / "zarr.json").write_text(json.dumps(metadata))
    with pytest.raises(ImageStoreError):
        open_store(store)


# The layers


def test_the_image_comes_first_a_layer_per_channel_the_spot_channel_shown(tmp_path):
    exp = make_experiment(
        tmp_path, shape=SHAPE, spots=SPOTS, rejected=REJECTED, channel_names=CHANNELS
    )
    layers = read(exp.fov_folder)
    assert [k for _, _, k in layers[:3]] == ["image"] * 3
    assert all(k == "shapes" for _, _, k in layers[3:])
    images = by_type(layers, "image")
    assert [p["name"] for _, p in images] == [
        "image (channel 0, DAPI)",
        "image (channel 1, Cy5 FISH)",
        "image (channel 2, Cy3 FISH)",
    ]
    assert [p["visible"] for _, p in images] == [False, True, False]
    for channel, (data, params) in enumerate(images):
        assert isinstance(data, da.Array)
        np.testing.assert_array_equal(np.asarray(data), exp.pixels[:, channel])
        assert params["scale"] == SCALE
        assert params["units"] == UNITS
        assert params["axis_labels"] == IMAGE_AXES
        assert params["blending"] == "additive"
        assert params["colormap"] == "gray"
        assert params["metadata"] == {"channel": channel}


def test_the_spots_are_drawn_in_the_image_s_frame(tmp_path):
    exp = make_experiment(tmp_path, shape=SHAPE, spots=SPOTS, rejected=REJECTED)
    shapes = by_type(read(exp.fov_folder), "shapes")
    # One spot channel: a layer per kind, named for it alone.
    assert sorted(p["name"] for _, p in shapes) == ["proximity rejected", "singletons"]
    for data, params in shapes:
        assert params["scale"] == SCALE
        assert params["units"] == UNITS
        assert params["axis_labels"] == IMAGE_AXES
        assert all(len(vertex) == len(IMAGE_AXES) for shape in data for vertex in shape)
    singletons = next(data for data, p in shapes if p["name"] == "singletons")
    # (t, z, y, x), the channel left out, in pixels: napari applies the scale. Spot
    # 0's box starts at z 1.7, so its first slice is 1.
    assert singletons[0] == [
        [2, 1.0, 10.4 - HALF_BOX[1], 20.6 + HALF_BOX[2]],
        [2, 1.0, 10.4 - HALF_BOX[1], 20.6 - HALF_BOX[2]],
        [2, 1.0, 10.4 + HALF_BOX[1], 20.6 - HALF_BOX[2]],
        [2, 1.0, 10.4 + HALF_BOX[1], 20.6 + HALF_BOX[2]],
    ]


def test_no_z_slice_is_drawn_beyond_the_image(tmp_path):
    # Spot 1's box goes from z 3.5 to 6.5, and the image has 6 slices, 0 to 5.
    exp = make_experiment(tmp_path, shape=SHAPE, spots=SPOTS)
    shapes = by_type(read(exp.fov_folder), "shapes")
    singletons = next(data for data, p in shapes if p["name"] == "singletons")
    zs = sorted({shape[0][1] for shape in singletons if shape[0][0] == 1})
    assert zs == [3.0, 4.0, 5.0]
    # In pixels, without the image, the slice beyond it is drawn, as before.
    write_record(exp.fov_folder, store="/nowhere/P0001.zarr")
    shutil.rmtree(exp.store)
    shapes = by_type(read(exp.fov_folder), "shapes")
    singletons = next(data for data, p in shapes if p["name"] == "singletons")
    assert sorted({s[0][2] for s in singletons if s[0][0] == 1}) == [3, 4, 5, 6]


def test_spots_in_two_channels_get_a_layer_per_kind_and_channel(tmp_path):
    exp = make_experiment(
        tmp_path, shape=SHAPE, spots=[*SPOTS, OTHER_CHANNEL], rejected=REJECTED
    )
    layers = read(exp.fov_folder)
    assert [p["visible"] for _, p in by_type(layers, "image")] == [False, True, True]
    shapes = {p["name"]: data for data, p in by_type(layers, "shapes")}
    assert sorted(shapes) == [
        "proximity rejected (channel 1)",
        "singletons (channel 1)",
        "singletons (channel 2)",
    ]
    assert {s[0][0] for s in shapes["singletons (channel 2)"]} == {3}
    assert {s[0][0] for s in shapes["singletons (channel 1)"]} == {1, 2}


def test_each_spot_keeps_its_label(tmp_path):
    exp = make_experiment(tmp_path, shape=SHAPE, spots=[*SPOTS, OTHER_CHANNEL])
    shapes = {p["name"]: p for _, p in by_type(read(exp.fov_folder), "shapes")}
    assert set(shapes["singletons (channel 1)"]["features"]["label"]) == {
        "t=0",
        "t=1",
    }
    assert set(shapes["singletons (channel 2)"]["features"]["label"]) == {"t=2"}


def test_a_record_without_spots_opens_the_image_alone_every_channel_shown(tmp_path):
    exp = make_experiment(tmp_path, shape=SHAPE, spots=SPOTS)
    for table in exp.fov_folder.glob("*.csv"):
        table.write_text(table.read_text().splitlines()[0] + "\n")
    layers = read(exp.fov_folder)
    assert [k for _, _, k in layers] == ["image"] * 3
    assert all(p["visible"] for _, p, _ in layers)


def in_pixels(layers) -> bool:
    """Whether the layers are the spots alone, in pixels, with a channel axis."""
    return bool(layers) and all(
        k == "shapes"
        and "scale" not in p
        and all(
            len(vertex) == len(IMAGE_AXES) + 1 for shape in data for vertex in shape
        )
        for data, p, k in layers
    )


def test_a_folder_without_a_record_is_drawn_in_pixels(tmp_path):
    exp = make_experiment(tmp_path, shape=SHAPE, spots=SPOTS, record=False)
    assert in_pixels(read(exp.fov_folder))


def test_a_folder_whose_store_is_gone_is_drawn_in_pixels(tmp_path):
    exp = make_experiment(tmp_path, shape=SHAPE, spots=SPOTS)
    shutil.rmtree(exp.store)
    assert in_pixels(read(exp.fov_folder))


def test_a_folder_whose_record_can_t_be_read_is_drawn_in_pixels(tmp_path):
    exp = make_experiment(tmp_path, shape=SHAPE, spots=SPOTS)
    (exp.fov_folder / "P0001.image_store.json").write_text("{")
    assert in_pixels(read(exp.fov_folder))


def test_a_folder_whose_store_has_another_shape_is_drawn_in_pixels(tmp_path):
    exp = make_experiment(tmp_path, shape=SHAPE, spots=SPOTS)
    write_record(
        exp.fov_folder, store=exp.store.absolute().as_posix(), shape=(4, 3, 6, 32, 41)
    )
    assert in_pixels(read(exp.fov_folder))


def test_spots_beyond_the_store_s_image_are_drawn_in_pixels(tmp_path):
    # Without a recorded shape, a store is taken if found; a spot at a timepoint it
    # doesn't have says it's not the store of the spots.
    exp = make_experiment(
        tmp_path,
        shape=SHAPE,
        spots=[*SPOTS, Spot(index=3, timepoint=4, channel=1, z=1.0, y=5.0, x=5.0)],
    )
    write_record(exp.fov_folder, store=exp.store.absolute().as_posix())
    assert in_pixels(read(exp.fov_folder))


# The note on a folder drawn in pixels


def read_with_one_note(folder) -> str:
    """Read a folder, and give the one note it gives, on its spots drawn in pixels."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        layers = read(folder)
    notes = [w for w in caught if issubclass(w.category, PixelModeWarning)]
    assert len(notes) == 1, [str(w.message) for w in caught]
    assert in_pixels(layers)
    return str(notes[0].message)


ARRAY_TO_DRAG = "[EXPERIMENT]/images_zarr3/seq_images_zarr/P0001.zarr/0"


def test_a_folder_without_a_record_says_to_drag_the_store_s_array(tmp_path):
    exp = make_experiment(tmp_path, shape=SHAPE, spots=SPOTS, record=False)
    note = read_with_one_note(exp.fov_folder)
    assert "The regional spots of P0001 are drawn in pixels" in note
    assert "names no image store, as looptrace before 0.27.0 named none" in note
    assert f"drag the store's image array, {ARRAY_TO_DRAG}" in note
    assert "napari builtins" in note
    assert "put a copy of the store in the folder" not in note


def test_a_folder_whose_store_is_gone_says_where_it_was_looked_for(tmp_path):
    exp = make_experiment(tmp_path, shape=SHAPE, spots=SPOTS)
    shutil.rmtree(exp.store)
    note = read_with_one_note(exp.fov_folder)
    assert "its image store, P0001.zarr, is at none of the places looked at" in note
    assert f"{exp.store}: no store" in note
    assert ARRAY_TO_DRAG in note
    assert "put a copy of the store in the folder, as P0001.zarr" in note


def test_a_folder_whose_store_has_another_shape_says_so(tmp_path):
    exp = make_experiment(tmp_path, shape=SHAPE, spots=SPOTS)
    write_record(
        exp.fov_folder, store=exp.store.absolute().as_posix(), shape=(4, 3, 6, 32, 41)
    )
    note = read_with_one_note(exp.fov_folder)
    assert "a store of shape [4, 3, 6, 32, 40], not [4, 3, 6, 32, 41]" in note


def test_a_folder_whose_record_can_t_be_read_says_so(tmp_path):
    exp = make_experiment(tmp_path, shape=SHAPE, spots=SPOTS)
    (exp.fov_folder / "P0001.image_store.json").write_text("{")
    assert "Can't read" in read_with_one_note(exp.fov_folder)


def test_spots_beyond_the_store_say_where_they_lie(tmp_path):
    exp = make_experiment(
        tmp_path,
        shape=SHAPE,
        spots=[*SPOTS, Spot(index=3, timepoint=4, channel=1, z=1.0, y=5.0, x=5.0)],
    )
    write_record(exp.fov_folder, store=exp.store.absolute().as_posix())
    note = read_with_one_note(exp.fov_folder)
    assert "has 4 timepoints and 3 channels" in note
    assert "(timepoint, channel) [(4, 1)]" in note


def test_a_folder_shown_with_its_image_gives_no_note(tmp_path):
    exp = make_experiment(tmp_path, shape=SHAPE, spots=SPOTS)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        read(exp.fov_folder)
    assert not [w for w in caught if issubclass(w.category, PixelModeWarning)]


def test_a_folder_without_spots_or_record_gives_no_note(tmp_path):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assert read(tmp_path) == []
    assert not caught


# The bundled example


def test_the_example_folder_opens_with_its_store_s_copy():
    examples = get_package_examples_folder()
    record = read_record(record_paths(examples)[0])
    # The recorded path is the cluster's, which no user's machine has.
    assert not Path(record.path).exists()
    search = find_store(examples, record)
    assert search.store == examples / "P0001.zarr"
    assert record.shape == store_shape(examples / "P0001.zarr")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        layers = read(examples)
    assert not [w for w in caught if issubclass(w.category, PixelModeWarning)]
    images = by_type(layers, "image")
    assert [(p["name"], p["visible"]) for _, p in images] == [
        ("image (channel 0, Cy5)", True),
        ("image (channel 1, Cy3)", False),
    ]
    for data, params in by_type(layers, "shapes"):
        assert params["scale"] == (1.0, 0.3, 0.1075, 0.1075)
        assert all(len(vertex) == len(IMAGE_AXES) for shape in data for vertex in shape)


def test_the_legacy_example_folder_opens_in_pixels_with_a_note():
    note = read_with_one_note(get_package_examples_folder() / "legacy")
    assert "names no image store" in note
