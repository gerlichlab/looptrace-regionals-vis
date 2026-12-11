"""Validation of what this plugin will or will not attempt to parse"""

import itertools
import shutil
from pathlib import Path

import pytest

from looptrace_regionals_vis import (
    get_package_examples_folder,
    list_package_example_files,
)
from looptrace_regionals_vis.reader import (
    LAYER_NAMES,
    InputFileContentType,
    get_reader,
)
from looptrace_regionals_vis.roi import (
    MergeContributorRoi,
    MergedRoi,
    NonNuclearRoi,
    ProximityRejectedRoi,
    SingletonRoi,
)

# The example folder's tables, named as looptrace 0.27.0 names them, and the same
# spots in the tables of a release before v0.24, named as it named them and their
# columns. Beside its tables, the example folder holds a README and a record of its
# image store.
EXAMPLE_FILES: list[Path] = sorted(
    p for p in list_package_example_files() if p.suffix == ".csv"
)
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
    # The 0.27.0 example opens with its image too, a layer per channel.
    assert len([kind for _, _, kind in layers if kind == "shapes"]) == NUM_ROI_TYPES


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


# The smallest and the largest folder, as the user guide describes them


def kind_of(path: Path) -> InputFileContentType:
    kind = InputFileContentType.from_filepath(path)
    assert kind is not None
    return kind


@pytest.mark.parametrize("example_file", EXAMPLE_FILES, ids=lambda p: kind_of(p).name)
def test_a_single_table_gives_the_layers_of_its_kind(tmp_path, example_file):
    shutil.copy(example_file, tmp_path)
    read_data = get_reader(tmp_path)
    assert read_data is not None
    layers = read_data(tmp_path)
    assert {params["name"] for _, params, _ in layers} == {
        LAYER_NAMES[t] for t in ROI_TYPES_BY_FILE_TYPE[kind_of(example_file)]
    }


@pytest.mark.parametrize("content", ["", "header"])
def test_a_folder_without_a_spot_gives_no_layer(tmp_path, content):
    for fp in EXAMPLE_FILES:
        text = fp.read_text().splitlines()[0] + "\n" if content == "header" else ""
        (tmp_path / fp.name).write_text(text)
    read_data = get_reader(tmp_path)
    assert read_data is not None
    assert read_data(tmp_path) == []


def test_an_empty_folder_gives_no_layer(tmp_path):
    read_data = get_reader(tmp_path)
    assert read_data is not None
    assert read_data(tmp_path) == []


def fill_the_largest_folder(folder: Path) -> None:
    """Write one table of each kind, and the files beside them the plugin doesn't read."""
    for fp in EXAMPLE_FILES:
        shutil.copy(fp, folder)
    (folder / "notes.txt").write_text("text")
    (folder / "P0001.regional_spots.with_trace_ids.CSV").write_text("text")
    (folder / "summary.csv").write_text("a,b\n1,2\n")
    (folder / "sub").mkdir()
    for fp in EXAMPLE_FILES:
        shutil.copy(fp, folder / "sub")
    (folder / "P0001.regional_spots.proximity_assessed.csv").write_text("a\n1\n")


def test_the_largest_folder_gives_every_layer(tmp_path):
    fill_the_largest_folder(tmp_path)
    read_data = get_reader(tmp_path)
    assert read_data is not None
    assert len(read_data(tmp_path)) == NUM_ROI_TYPES


@pytest.mark.parametrize(
    "extra_file",
    [
        # A second table of a kind
        "P0001.regional_spots.proximity_assessed.again.with_trace_ids.csv",
        "P0001_rois.with_trace_ids.csv",
        # A second table of regional spots of none of the three kinds
        "P0001.regional_spots.proximity_assessed.post_merge.csv",
    ],
)
def test_a_folder_larger_than_the_largest_is_refused(tmp_path, extra_file):
    fill_the_largest_folder(tmp_path)
    (tmp_path / extra_file).write_text("a\n1\n")
    assert get_reader(tmp_path) is None
