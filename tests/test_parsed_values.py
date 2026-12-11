"""Tests of the values parsed from each kind of table, under each naming of its columns

The example folder's tables name their columns as looptrace 0.27.0 does; the legacy
example folder holds the same spots, its tables' columns named as looptrace 0.26.x and
earlier releases name them.
"""

from pathlib import Path

import pytest
from looptrace_layout import copy_tables

from looptrace_regionals_vis import get_package_examples_folder
from looptrace_regionals_vis.bounding_box import BoundingBox3D
from looptrace_regionals_vis.point import Point3D
from looptrace_regionals_vis.reader import (
    InputFileContentType,
    _parse_merge_contributors,
    _parse_non_contributor_non_proximal_rois,
    _parse_proximity_rejects,
    get_reader,
)
from looptrace_regionals_vis.roi import MergedRoi, NonNuclearRoi, SingletonRoi

EXAMPLES_FOLDER = get_package_examples_folder()
LEGACY_EXAMPLES_FOLDER = EXAMPLES_FOLDER / "legacy"
FOLDER_BY_NAMING = {"0.27.0": EXAMPLES_FOLDER, "0.26.x": LEGACY_EXAMPLES_FOLDER}

# The box of the spot with index 0, which is in the first row of the merge
# contributors' table and of the proximity rejects'
FIRST_BOX = BoundingBox3D(
    center=Point3D(z=3.907628987532479, y=231.9874778925304, x=871.9833511648726),
    zMin=-2.092371012467521,
    zMax=9.90762898753248,
    yMin=219.9874778925304,
    yMax=243.9874778925304,
    xMin=859.9833511648726,
    xMax=883.9833511648726,
)


def table_of_kind(folder: Path, kind: InputFileContentType) -> Path:
    (path,) = [
        p for p in folder.iterdir() if InputFileContentType.from_filepath(p) == kind
    ]
    return path


def test_the_example_folders_name_their_columns_differently():
    headers = {
        naming: {
            table_of_kind(folder, kind).read_text().splitlines()[0]
            for kind in InputFileContentType
        }
        for naming, folder in FOLDER_BY_NAMING.items()
    }
    assert all(h.startswith("spot_index,") for h in headers["0.27.0"])
    assert all(h.startswith("index,") for h in headers["0.26.x"])


@pytest.mark.parametrize("naming", FOLDER_BY_NAMING)
def test_merge_contributors_are_parsed(naming):
    path = table_of_kind(
        FOLDER_BY_NAMING[naming], InputFileContentType.MergeContributors
    )
    rois = _parse_merge_contributors(path)
    assert [(r.id, r.timepoint, r.channel, r.merge_index) for r in rois] == [
        (0, 79, 0, 101),
        (1, 79, 0, 103),
        (2, 79, 0, 101),
        (3, 79, 0, 102),
        (4, 79, 0, 103),
        (5, 79, 0, 100),
        (6, 79, 0, 102),
        (7, 79, 0, 100),
        (8, 79, 0, 101),
    ]
    assert rois[0].bounding_box == FIRST_BOX


@pytest.mark.parametrize("naming", FOLDER_BY_NAMING)
def test_proximity_rejects_are_parsed(naming):
    path = table_of_kind(
        FOLDER_BY_NAMING[naming], InputFileContentType.ProximityRejects
    )
    parsed = _parse_proximity_rejects(path)
    assert [(i, ns, t, c) for i, ns, t, c, _ in parsed] == [
        (0, {1, 2}, 79, 0),
        (1, {0, 2}, 79, 0),
        (2, {0, 1}, 79, 0),
        (3, {8}, 79, 0),
        (4, {5, 6, 7}, 79, 0),
        (5, {4, 6, 7}, 79, 0),
        (6, {4, 5, 7}, 79, 0),
        (7, {4, 5, 6}, 79, 0),
        (8, {3}, 79, 0),
    ]
    assert parsed[0][4] == FIRST_BOX


@pytest.mark.parametrize("naming", FOLDER_BY_NAMING)
def test_spots_with_trace_ids_are_parsed(naming):
    path = table_of_kind(FOLDER_BY_NAMING[naming], InputFileContentType.NucleiLabeled)
    rois = _parse_non_contributor_non_proximal_rois(path)
    observed = [
        (
            type(r).__name__,
            r.id,
            r.timepoint,
            r.channel,
            None if r.traceId is None else r.traceId.get,
            r.trace_partners,
            r.nucleus_number.get if isinstance(r, (SingletonRoi, MergedRoi)) else None,
            r.contributors if isinstance(r, (MergedRoi, NonNuclearRoi)) else set(),
        )
        for r in rois
    ]
    assert observed == [
        (MergedRoi.__name__, 3, 79, 0, 13, {5}, 3, {100, 101}),
        (SingletonRoi.__name__, 4, 79, 0, 14, set(), 2, set()),
        (SingletonRoi.__name__, 5, 79, 0, 13, {3}, 3, set()),
        (MergedRoi.__name__, 6, 79, 0, 16, {7, 12}, 7, {102, 110}),
        (SingletonRoi.__name__, 7, 79, 0, 16, {6, 12}, 7, set()),
        (SingletonRoi.__name__, 8, 79, 0, 17, set(), 4, set()),
        # Outside every nucleus: a singleton, and the result of a merge
        (NonNuclearRoi.__name__, 10, 79, 0, 18, set(), None, set()),
        (MergedRoi.__name__, 11, 79, 0, 19, set(), 4, {121, 131}),
        (SingletonRoi.__name__, 12, 79, 0, 16, {6, 7}, 5, set()),
        (NonNuclearRoi.__name__, 13, 79, 0, 20, set(), None, {140, 141}),
    ]
    assert rois[0].bounding_box == BoundingBox3D(
        center=Point3D(z=16.527137137619988, y=422.5165732477932, x=667.2129969610728),
        zMin=10.527137137619988,
        zMax=22.527137137619988,
        yMin=410.5165732477932,
        yMax=434.5165732477932,
        xMin=655.2129969610728,
        xMax=679.2129969610728,
    )


def test_the_two_namings_give_the_same_layers(tmp_path):
    def layers_by_name(folder: Path):
        read_data = get_reader(folder)
        assert read_data is not None
        return {params["name"]: (data, params) for data, params, _ in read_data(folder)}

    # The 0.27.0 example's tables alone, without its store, open in pixels as the
    # legacy tables do.
    tables = copy_tables(EXAMPLES_FOLDER, tmp_path / "P0001")
    assert layers_by_name(tables) == layers_by_name(LEGACY_EXAMPLES_FOLDER)
