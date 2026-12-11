"""Tests for the parsing of data and building of layers"""

import csv
import hashlib
import json
from typing import Any, cast

import pytest
from looptrace_layout import copy_tables

from looptrace_regionals_vis import get_package_examples_folder
from looptrace_regionals_vis.colors import (
    IBM_BLUE,
    IBM_ORANGE,
    IBM_PINK,
    IBM_PURPLE,
    IBM_YELLOW,
)
from looptrace_regionals_vis.reader import (
    COLOR_PARAMS_KEY,
    LAYER_NAMES,
    LayerParams,
    get_reader,
)
from looptrace_regionals_vis.roi import (
    MergeContributorRoi,
    MergedRoi,
    NonNuclearRoi,
    ProximityRejectedRoi,
    SingletonRoi,
)


@pytest.mark.skip("not implemented")
def test_shapes_are_as_expected():
    pass


@pytest.mark.parametrize(
    "examples_folder",
    [get_package_examples_folder(), get_package_examples_folder() / "legacy"],
)
def test_colors_are_as_expected(examples_folder):
    # Input data means every ROI type should be found.
    exp_color_by_name = {
        "merge contributors": IBM_PURPLE,
        "proximity rejected": IBM_BLUE,
        "outside nuclei": IBM_ORANGE,
        "singletons": IBM_PINK,
        "merged": IBM_YELLOW,
    }

    params: list[LayerParams] = determine_parameters(examples_folder)
    obs_color_by_name = {p["name"]: p[COLOR_PARAMS_KEY] for p in params}

    assert obs_color_by_name == exp_color_by_name


def determine_parameters(folder) -> list[LayerParams]:
    assert folder.is_dir(), f"Could not find example folder: {folder}"
    read = get_reader(folder)
    if not callable(read):
        raise RuntimeError(f"Expected to be able to read {folder} but couldn't!")  # noqa: TRY004
    try:
        layers = read(folder)
    except ValueError as e:
        raise RuntimeError("Expected successful data parse but didn't get it!") from e
    # The 0.27.0 example opens with its image too: the spots' layers alone.
    return [params for _, params, kind in layers if kind == "shapes"]


# Spots outside every nucleus are labeled by the rules of those inside one
# (gerlichlab/looptrace#462): each the ID of its trace, and a merge's result its index.
EXAMPLE_FOLDERS = {
    "0.27.0": get_package_examples_folder(),
    "0.26.x": get_package_examples_folder() / "legacy",
}


def labels_by_layer(folder) -> dict[str, list[str] | None]:
    """Each layer's distinct labels, in the order of the spots that first show them.

    None for a layer without text. A spot has a shape, and its label, on each of its
    z-slices, and spots of one trace may share a label.
    """
    result: dict[str, list[str] | None] = {}
    for params in determine_parameters(folder):
        name = str(params["name"])
        if "text" not in params:
            result[name] = None
            continue
        text = cast("dict[str, Any]", params["text"])
        features = cast("dict[str, list[str]]", params["features"])
        assert text["string"] == "{label}"
        result[name] = list(dict.fromkeys(features["label"]))
    return result


@pytest.mark.parametrize("naming", EXAMPLE_FOLDERS)
def test_spots_outside_nuclei_are_labeled_like_those_inside(naming, monkeypatch):
    monkeypatch.delenv("LOOPTRACE__DISPLAY_SINGLETON_ROI_IDS", raising=False)
    monkeypatch.delenv("LOOPTRACE__DISPLAY_PROXIMITY_REJECTS_ANNOTATION", raising=False)
    labels = labels_by_layer(EXAMPLE_FOLDERS[naming])
    assert labels[LAYER_NAMES[NonNuclearRoi]] == ["t=18", "i=13, t=20"]
    assert labels[LAYER_NAMES[MergedRoi]] == ["i=3, t=13", "i=6, t=16", "i=11, t=19"]
    # Spots 4, 5, 7, 8 and 12, two of trace 16; one label per distinct text.
    assert labels[LAYER_NAMES[SingletonRoi]] == ["t=14", "t=13", "t=16", "t=17"]
    assert labels[LAYER_NAMES[MergeContributorRoi]] == [
        "i=101",
        "i=103",
        "i=102",
        "i=100",
    ]
    assert labels[LAYER_NAMES[ProximityRejectedRoi]] is None


@pytest.mark.parametrize("naming", EXAMPLE_FOLDERS)
def test_singletons_show_their_index_inside_and_outside_nuclei(naming, monkeypatch):
    monkeypatch.setenv("LOOPTRACE__DISPLAY_SINGLETON_ROI_IDS", "1")
    labels = labels_by_layer(EXAMPLE_FOLDERS[naming])
    assert labels[LAYER_NAMES[NonNuclearRoi]] == ["t=18, i=10", "i=13, t=20"]
    assert labels[LAYER_NAMES[SingletonRoi]] == [
        "t=14, i=4",
        "t=13, i=5",
        "t=16, i=7",
        "t=17, i=8",
        "t=16, i=12",
    ]


def copy_table_with_trace_ids(folder, target, *, edit_rows=None, drop=()):
    """Copy a folder's table of spots with trace IDs, with rows edited and columns dropped."""
    (source,) = folder.glob("*.with_trace_ids.csv")
    with source.open(newline="") as table:
        header, *rows = list(csv.reader(table))
    keep = [i for i, name in enumerate(header) if name not in drop]
    if edit_rows is not None:
        rows = [edit_rows(header, row) for row in rows]
    with (target / source.name).open("w", newline="") as table:
        csv.writer(table, lineterminator="\n").writerows(
            [[row[i] for i in keep] for row in [header, *rows]]
        )


@pytest.mark.parametrize("naming", EXAMPLE_FOLDERS)
def test_a_table_without_trace_ids_still_opens(tmp_path, naming, monkeypatch):
    monkeypatch.delenv("LOOPTRACE__DISPLAY_SINGLETON_ROI_IDS", raising=False)
    copy_table_with_trace_ids(
        EXAMPLE_FOLDERS[naming],
        tmp_path,
        drop={
            "trace_id",
            "trace_group",
            "trace_partner_indices",
            "has_all_trace_partners",
            "traceId",
            "tracePartners",
        },
    )
    labels = labels_by_layer(tmp_path)
    # A merge's result still shows its index; a singleton has no label.
    assert labels == {
        LAYER_NAMES[MergedRoi]: ["i=3", "i=6", "i=11"],
        LAYER_NAMES[SingletonRoi]: None,
        LAYER_NAMES[NonNuclearRoi]: ["", "i=13"],
    }


@pytest.mark.parametrize("naming", EXAMPLE_FOLDERS)
def test_a_spot_without_a_trace_id_has_no_trace_label(tmp_path, naming, monkeypatch):
    monkeypatch.delenv("LOOPTRACE__DISPLAY_SINGLETON_ROI_IDS", raising=False)

    def blank_trace_of_spot_10(header, row):
        index = header.index("spot_index" if naming == "0.27.0" else "index")
        trace = header.index("trace_id" if naming == "0.27.0" else "traceId")
        return [
            "" if i == trace and row[index] == "10" else value
            for i, value in enumerate(row)
        ]

    copy_table_with_trace_ids(
        EXAMPLE_FOLDERS[naming], tmp_path, edit_rows=blank_trace_of_spot_10
    )
    labels = labels_by_layer(tmp_path)
    # The others' trace IDs, read as floats beside the blank, show as integers.
    assert labels[LAYER_NAMES[NonNuclearRoi]] == ["", "i=13, t=20"]
    assert labels[LAYER_NAMES[MergedRoi]] == ["i=3, t=13", "i=6, t=16", "i=11, t=19"]


# What v0.11.0 built for the example folders, each layer by its color: a digest of
# its vertices and of its parameters but its name (shape types, colors, features and
# text), with the settings for labels off and on. Both namings give the same.
V0_11_0_LAYER_DIGESTS = {
    "settings off": {
        IBM_BLUE: "bbe19bb6e9e16cda",
        IBM_PURPLE: "4695c39216865fec",
        IBM_PINK: "729f1a05b56c0fc3",
        IBM_ORANGE: "6b21608579354542",
        IBM_YELLOW: "2e5ef34f5f46bd8b",
    },
    "settings on": {
        IBM_BLUE: "5b4c79b068b6db8a",
        IBM_PURPLE: "4695c39216865fec",
        IBM_PINK: "8d3f1d82f6be1ffa",
        IBM_ORANGE: "15f5ad24a1af230e",
        IBM_YELLOW: "2e5ef34f5f46bd8b",
    },
}


def layer_digests(folder) -> dict[str, str]:
    """Each layer's digest, by its color, of all it holds but its name."""
    read = get_reader(folder)
    assert read is not None
    digests = {}
    for data, params, kind in read(folder):
        content = {
            "kind": kind,
            "vertices": [
                [[float(v) for v in vertex] for vertex in shape] for shape in data
            ],
            "params": {k: v for k, v in params.items() if k != "name"},
        }
        encoded = json.dumps(content, sort_keys=True, default=str).encode()
        digests[str(params[COLOR_PARAMS_KEY])] = hashlib.sha256(encoded).hexdigest()[
            :16
        ]
    return digests


@pytest.mark.parametrize("settings", V0_11_0_LAYER_DIGESTS)
@pytest.mark.parametrize("naming", EXAMPLE_FOLDERS)
def test_the_example_folders_give_the_layers_v0_11_0_gave(
    naming, settings, monkeypatch, tmp_path
):
    for name in (
        "LOOPTRACE__DISPLAY_SINGLETON_ROI_IDS",
        "LOOPTRACE__DISPLAY_PROXIMITY_REJECTS_ANNOTATION",
    ):
        if settings == "settings on":
            monkeypatch.setenv(name, "1")
        else:
            monkeypatch.delenv(name, raising=False)
    # The tables alone, in pixels: the 0.27.0 example's store would put its spots in
    # the image's frame.
    tables = copy_tables(EXAMPLE_FOLDERS[naming], tmp_path / "P0001")
    assert layer_digests(tables) == V0_11_0_LAYER_DIGESTS[settings]


@pytest.mark.parametrize("naming", EXAMPLE_FOLDERS)
def test_each_shape_has_its_label(naming, monkeypatch):
    monkeypatch.setenv("LOOPTRACE__DISPLAY_SINGLETON_ROI_IDS", "1")
    monkeypatch.setenv("LOOPTRACE__DISPLAY_PROXIMITY_REJECTS_ANNOTATION", "1")
    folder = EXAMPLE_FOLDERS[naming]
    read = get_reader(folder)
    assert read is not None
    for data, params, kind in read(folder):
        if kind != "shapes":
            continue
        features = cast("dict[str, list[str]]", params["features"])
        shape_types = cast("list[str]", params["shape_type"])
        assert len(features["label"]) == len(data) == len(shape_types)


def test_each_layer_is_named_for_the_spots_it_shows():
    expected = {
        MergeContributorRoi: "merge contributors",
        ProximityRejectedRoi: "proximity rejected",
        NonNuclearRoi: "outside nuclei",
        SingletonRoi: "singletons",
        MergedRoi: "merged",
    }
    assert expected == LAYER_NAMES
