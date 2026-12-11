"""Each spot sits on its voxel of the image, through napari's own transforms

A folder is opened as napari opens a dropped folder, with no window: each vertex of
each shape is taken to world coordinates by its layer, and back to data coordinates
by the image layer of its spot's channel, where it must be the vertex's own (t, z, y,
x). The image holds a marker at each spot's center voxel, which the center of the
spot's shape on its center slice lands on.

The tests run where napari is installed, as on macOS, and are skipped elsewhere.
"""

import shutil

import numpy as np
import pytest
from looptrace_layout import MARKER, Spot, make_experiment

from looptrace_regionals_vis import get_package_examples_folder

pytest.importorskip("napari")
npe2 = pytest.importorskip("npe2")
ViewerModel = pytest.importorskip("napari.components").ViewerModel

SHAPE = (4, 3, 6, 32, 40)  # t, c, z, y, x
SPOTS = [
    Spot(index=0, timepoint=2, channel=1, z=3.2, y=10.4, x=20.6),
    Spot(index=1, timepoint=1, channel=1, z=4.0, y=25.0, x=33.0, trace=1),
    Spot(index=2, timepoint=3, channel=2, z=1.0, y=5.0, x=8.0, trace=2),
]
REJECTED = [Spot(index=7, timepoint=0, channel=1, z=3.2, y=10.4, x=20.6)]
PLUGIN = "looptrace-regionals-vis"


@pytest.fixture(scope="module", autouse=True)
def installed_plugins():
    # napari.Viewer finds the installed plugins when it starts; a ViewerModel
    # alone doesn't.
    npe2.PluginManager.instance().discover()


def spot_of(center, spots) -> Spot:
    """The spot whose box a shape's center is the center of, by timepoint, y and x."""
    t, y, x = center[0], center[-2], center[-1]
    (spot,) = [
        s
        for s in spots
        if s.timepoint == round(t) and abs(s.y - y) < 1e-9 and abs(s.x - x) < 1e-9  # noqa: PLR2004
    ]
    return spot


def check_every_spot_on_its_voxel(viewer, pixels, spots) -> int:
    """Check each shape's vertices and center against its channel's image layer."""
    images = {
        layer.metadata["channel"]: layer
        for layer in viewer.layers
        if layer._type_string == "image"  # noqa: SLF001
    }
    markers = 0
    for layer in viewer.layers:
        if layer._type_string != "shapes":  # noqa: SLF001
            continue
        for shape in layer.data:
            center = np.mean(shape, axis=0)
            spot = spot_of(center, spots)
            image = images[spot.channel]
            for vertex in shape:
                world = layer.data_to_world(vertex)
                np.testing.assert_allclose(
                    image.world_to_data(world), vertex, atol=1e-9
                )
            voxel = np.round(image.world_to_data(layer.data_to_world(center))).astype(
                int
            )
            t, z, y, x = voxel
            assert (t, spot.channel, y, x) == (
                spot.timepoint,
                spot.channel,
                round(spot.y),
                round(spot.x),
            )
            if z == round(spot.z):
                assert pixels[t, spot.channel, z, y, x] == MARKER + spot.index
                markers += 1
    return markers


@pytest.mark.parametrize("branch", [None, "inside_nuclei"])
def test_every_spot_sits_on_its_voxel(tmp_path, branch):
    exp = make_experiment(
        tmp_path, shape=SHAPE, spots=SPOTS, rejected=REJECTED, branch=branch
    )
    viewer = ViewerModel()
    viewer.open(str(exp.fov_folder), plugin=PLUGIN)
    # Each spot's center slice is in the image, so each spot's marker is hit once.
    spots = [*SPOTS, *REJECTED]
    assert check_every_spot_on_its_voxel(viewer, exp.pixels, spots) == len(spots)
    assert viewer.dims.axis_labels == ("t", "z", "y", "x")
    assert viewer.dims.nsteps == (SHAPE[0], *SHAPE[2:])


def test_every_spot_sits_on_its_voxel_with_the_experiment_moved(tmp_path):
    # The record's path is dead, and the store is found above the folder.
    exp = make_experiment(tmp_path / "run", shape=SHAPE, spots=SPOTS)
    moved = tmp_path / "mounted"
    shutil.move(exp.root, moved)
    viewer = ViewerModel()
    viewer.open(str(moved / exp.fov_folder.relative_to(exp.root)), plugin=PLUGIN)
    assert check_every_spot_on_its_voxel(viewer, exp.pixels, SPOTS) == len(SPOTS)


def test_in_pixels_the_spots_sit_on_the_array_opened_with_the_builtins(tmp_path):
    # A folder without a record, and the store's array, P0001.zarr/0, opened with
    # napari's builtins, as the note says.
    exp = make_experiment(tmp_path, shape=SHAPE, spots=SPOTS, record=False)
    viewer = ViewerModel()
    viewer.open(str(exp.store / "0"), plugin="napari")
    viewer.open(str(exp.fov_folder), plugin=PLUGIN)
    (image,) = [layer for layer in viewer.layers if layer._type_string == "image"]  # noqa: SLF001
    for layer in viewer.layers:
        if layer._type_string != "shapes":  # noqa: SLF001
            continue
        for shape in layer.data:
            for vertex in shape:
                world = layer.data_to_world(vertex)
                np.testing.assert_allclose(
                    image.world_to_data(world), vertex, atol=1e-9
                )


def test_a_channel_is_shown_in_the_store_s_color(tmp_path):
    exp = make_experiment(
        tmp_path,
        shape=SHAPE,
        spots=SPOTS,
        channel_colors=["0000FF", "FF8000", "00FF00"],
    )
    viewer = ViewerModel()
    viewer.open(str(exp.fov_folder), plugin=PLUGIN)
    images = [layer for layer in viewer.layers if layer._type_string == "image"]  # noqa: SLF001
    np.testing.assert_allclose(
        images[1].colormap.colors[-1], [1.0, 128 / 255, 0.0, 1.0], atol=1e-3
    )
    np.testing.assert_allclose(images[0].colormap.colors[0], [0, 0, 0, 1])


def test_a_hidden_channel_s_layer_is_hidden_in_napari(tmp_path):
    exp = make_experiment(tmp_path, shape=SHAPE, spots=SPOTS[:2])
    viewer = ViewerModel()
    viewer.open(str(exp.fov_folder), plugin=PLUGIN)
    images = [layer for layer in viewer.layers if layer._type_string == "image"]  # noqa: SLF001
    assert [layer.visible for layer in images] == [False, True, False]


def test_every_spot_of_the_bundled_example_sits_on_its_spot_in_the_image():
    """The example's store holds a Gaussian at each spot's center, in its channel."""
    folder = get_package_examples_folder()
    viewer = ViewerModel()
    viewer.open(str(folder), plugin=PLUGIN)
    images = {
        layer.metadata["channel"]: layer
        for layer in viewer.layers
        if layer._type_string == "image"  # noqa: SLF001
    }
    on_spots = 0
    for layer in viewer.layers:
        if layer._type_string != "shapes":  # noqa: SLF001
            continue
        for shape, shape_type in zip(layer.data, layer.shape_type, strict=True):
            # Every spot of the example is in channel 0.
            image = images[0]
            for vertex in shape:
                world = layer.data_to_world(vertex)
                np.testing.assert_allclose(
                    image.world_to_data(world), vertex, atol=1e-9
                )
            if shape_type != "rectangle":
                continue
            center = np.mean(shape, axis=0)
            t, z, y, x = np.round(image.world_to_data(layer.data_to_world(center)))
            # A Gaussian of 900 at the center: its nearest voxel holds well over half.
            assert int(np.asarray(image.data[int(t), int(z), int(y), int(x)])) > 450  # noqa: PLR2004
            on_spots += 1
    assert on_spots > 0
