"""Validation of what this plugin will or will not attempt to parse"""

import itertools
import shutil
from pathlib import Path

import pytest

from looptrace_regionals_vis import (
    get_package_examples_folder,
    list_package_example_files,
)
from looptrace_regionals_vis.reader import InputFileContentType, get_reader
from looptrace_regionals_vis.roi import (
    MergeContributorRoi,
    MergedRoi,
    NonNuclearRoi,
    ProximityRejectedRoi,
    SingletonRoi,
)

# The example folder's tables, named as looptrace 0.27.0 names them, and the same
# spots in the tables of a release before v0.24, named as it named them and their columns
EXAMPLE_FILES: list[Path] = list_package_example_files()
LEGACY_EXAMPLES_FOLDER: Path = get_package_examples_folder() / "legacy"
LEGACY_EXAMPLE_FILES: list[Path] = sorted(LEGACY_EXAMPLES_FOLDER.iterdir())
ROI_TYPES_BY_FILE_TYPE: dict[InputFileContentType, set[type]] = {
    InputFileContentType.MergeContributors: {MergeContributorRoi},
    InputFileContentType.ProximityRejects: {ProximityRejectedRoi},
    InputFileContentType.NucleiLabeled: {
        NonNuclearRoi,
        SingletonRoi,
        MergedRoi,
    },
}

NUM_ROI_TYPES = len(
    [MergeContributorRoi, ProximityRejectedRoi, NonNuclearRoi, SingletonRoi, MergedRoi]
)


def test_cannot_read_list_of_files():
    assert get_reader(EXAMPLE_FILES) is None, (
        "Expected inability to parse list of filepaths, but got non-null reader!"
    )


@pytest.mark.parametrize("wrap", [str, Path])
@pytest.mark.parametrize(
    "examples_folder", [get_package_examples_folder(), LEGACY_EXAMPLES_FOLDER]
)
def test_would_read_collectivity_of_package_examples(wrap, examples_folder):
    folder = wrap(examples_folder)
    assert callable(get_reader(folder)), (
        f"Expected a callable reader for path {folder} but didn't get one!"
    )


@pytest.mark.parametrize(
    "examples_folder", [get_package_examples_folder(), LEGACY_EXAMPLES_FOLDER]
)
def test_package_examples_give_a_layer_for_each_kind_of_spot(examples_folder):
    read_data = get_reader(examples_folder)
    assert read_data is not None
    layers = read_data(examples_folder)
    assert len(layers) == NUM_ROI_TYPES


def test_path_which_is_not_extant_directory_cannot_be_parsed(tmp_path):
    assert get_reader(tmp_path / "P0001") is None


@pytest.mark.parametrize("wrap", [str, Path])
@pytest.mark.parametrize(
    ("example_files", "paths_to_mutate"),
    [
        (files, combo)
        for files in (EXAMPLE_FILES, LEGACY_EXAMPLE_FILES)
        for k in range(1 + len(files))
        for combo in itertools.combinations(files, k)
    ],
)
def test_non_csv_files_are_skipped(tmp_path, wrap, example_files, paths_to_mutate):
    expected_roi_type_loss = sum(
        # Each example file's name gives its type, so ft is never None.
        len(ROI_TYPES_BY_FILE_TYPE[ft])  # pyright: ignore[reportArgumentType]
        for ft in map(InputFileContentType.from_filepath, paths_to_mutate)
    )

    pairs_to_copy: list[tuple[Path, Path]] = []
    for src in example_files:
        fn = (src.with_suffix(".tsv") if src in paths_to_mutate else src).name
        pairs_to_copy.append((src, tmp_path / fn))
    for src, dst in pairs_to_copy:
        shutil.copy(src, dst)

    read_data = get_reader(wrap(tmp_path))
    assert read_data is not None
    layers = read_data(tmp_path)

    # Input data means every ROI type should be found.
    assert len(layers) == NUM_ROI_TYPES - expected_roi_type_loss


@pytest.mark.parametrize("wrap", [str, Path])
def test_a_folder_named_as_looptrace_v0_24_names_it_is_read(tmp_path, wrap):
    # looptrace v0.24 names a field of view's tables P0001.rois.<steps>.csv, where
    # earlier releases wrote P0001_rois.<steps>.csv; the columns are the same.
    for fp in LEGACY_EXAMPLE_FILES:
        shutil.copy(fp, tmp_path / fp.name.replace("_rois.", ".rois.", 1))
    assert all(".rois." in p.name for p in tmp_path.iterdir())

    read_data = get_reader(wrap(tmp_path))
    assert read_data is not None
    layers = read_data(tmp_path)

    assert len(layers) == NUM_ROI_TYPES


@pytest.mark.parametrize("wrap", [str, Path])
@pytest.mark.parametrize(
    ("example_files", "unparsable_name"),
    [
        (EXAMPLE_FILES, "P0001.regional_spots.proximity_assessed.csv"),
        (LEGACY_EXAMPLE_FILES, "P0001_rois.unfiltered.csv"),
    ],
)
def test_csv_with_unparsable_data_processing_status_is_skipped(
    tmp_path, wrap, example_files, unparsable_name
):
    for fp in example_files:
        shutil.copy(fp, tmp_path)
    (tmp_path / unparsable_name).touch()

    read_data = get_reader(wrap(tmp_path))
    assert read_data is not None
    layers = read_data(tmp_path)

    # Input data means every ROI type should be found.
    assert len(layers) == NUM_ROI_TYPES


@pytest.mark.parametrize("wrap", [str, Path])
@pytest.mark.parametrize(
    ("filenames", "check_result"),
    [
        (
            ("P0001_rois.csv", "P0001_filler_rois.csv", "P0001.proximity_accepted.csv"),
            lambda r: r is None,
        ),
        (("P0001_rois.csv", "P0001.proximity_accepted.csv"), callable),
        (
            (
                "P0001.regional_spots.with_trace_ids.csv",
                "P0001.regional_spots.proximity_assessed.with_trace_ids.csv",
            ),
            lambda r: r is None,
        ),
        (
            (
                "P0001.regional_spots.with_trace_ids.csv",
                "P0001.rois.with_trace_ids.csv",
            ),
            lambda r: r is None,
        ),
    ],
)
def test_repeated_data_processing_status_in_folder_to_read_prevents_parse(
    tmp_path, wrap, filenames, check_result
):
    for fn in filenames:
        (tmp_path / fn).touch()
    result = get_reader(wrap(tmp_path))
    assert check_result(result)
