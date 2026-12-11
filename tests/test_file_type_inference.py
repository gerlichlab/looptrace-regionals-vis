"""Tests for the correctness of inference of data processing status from filepath"""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import hypothesis as hyp
import pytest
from hypothesis import strategies as st

from looptrace_regionals_vis import find_package_files
from looptrace_regionals_vis.reader import InputFileContentType


@dataclass(kw_only=True, frozen=True)
class FileTypeInferenceParameterization:
    """Bundle filename suffix, extension, and expected inference of processing status.

    Parameters
    ----------
    suffix : str
        Part of the filename just before the extension.
    extension : str
        The extension to use for the filename/filepath.
    expectation : InputFileContentType or None
        The expected inferred processing status (if one's expected).

    """

    suffix: str
    extension: str
    expectation: Optional[InputFileContentType]

    def make_filename(self, *, prefix: str) -> str:
        """Create a filename by concatenating given prefix with stored suffix and extension."""
        return prefix + self.suffix + self.extension

    def make_filepath(self, *, folder: Path, prefix: str) -> Path:
        """Create a filename by joining given concatenation of given prefix, stored suffix and extension with given folder."""
        return folder / self.make_filename(prefix=prefix)


@pytest.mark.parametrize(
    "filepath",
    [
        p
        for p in [
            *find_package_files("examples"),
            *find_package_files("examples/legacy"),
        ]
        if p.suffix == ".csv"
    ],
)
def test_each_package_example_table_is_resolvable(filepath):
    assert InputFileContentType.from_filepath(filepath) is not None, (
        f"Could not infer processing status from filepath: {filepath}"
    )


@hyp.given(arg=st.one_of(st.text(), st.integers(), st.just(None)))
def test_from_filepath_requires_path(arg):
    with pytest.raises(AttributeError):
        InputFileContentType.from_filepath(arg)


@pytest.mark.parametrize(
    ("get_status", "prep_arg"),
    [
        (InputFileContentType.from_filename, lambda _, fn: fn),
        (InputFileContentType.from_filepath, lambda folder, fn: folder / fn),
    ],
)
@pytest.mark.parametrize(
    "file_type_inference_params",
    [
        FileTypeInferenceParameterization(suffix=suffix, extension=ext, expectation=exp)
        for suffix, ext, exp in [
            ("", ".unfiltered.csv", None),
            ("", ".proximity_accepted.csv", None),
            ("", ".proximity_rejected.csv", None),
            ("", ".proximity_accepted.nuclei_labeled.csv", None),
            ("", ".proximity_rejected.nuclei_labeled.csv", None),
            ("", ".with_trace_ids.csv", None),
            ("", ".merge_contributors.csv", None),
            ("", ".merge_or_discard_contributors.csv", None),
            ("_rois", "", None),
            ("_rois", ".CSV", None),
            ("_rois", ".merge_contributors.csv", None),
            (
                "_rois",
                ".merge_or_discard_contributors.csv",
                InputFileContentType.MergeContributors,
            ),
            ("_rois", ".proximity_rejected.csv", InputFileContentType.ProximityRejects),
            ("_rois", ".proximity_accepted.csv", None),
            ("_rois", ".proximity_rejected.nuclei_labeled.csv", None),
            ("_rois", ".proximity_accepted.nuclei_labeled.csv", None),
            ("_rois", ".with_trace_ids.csv", InputFileContentType.NucleiLabeled),
            ("_rois", ".csv", None),
            ("_rois", ".nuclei_labeled.proximity_accepted.csv", None),
            # looptrace 0.27.0 on: "regional_spots" a name part of its own,
            # P0001.regional_spots.<steps>.csv
            (
                ".regional_spots",
                ".merge_or_discard_contributors.csv",
                InputFileContentType.MergeContributors,
            ),
            (
                ".regional_spots",
                ".proximity_rejected.csv",
                InputFileContentType.ProximityRejects,
            ),
            (
                ".regional_spots",
                ".with_trace_ids.csv",
                InputFileContentType.NucleiLabeled,
            ),
            (
                ".regional_spots.proximity_assessed",
                ".merge_or_discard_contributors.csv",
                InputFileContentType.MergeContributors,
            ),
            (
                (
                    ".regional_spots.proximity_assessed.post_merge.nuclei_labeled"
                    ".nuclei_filtered.proximity_accepted"
                ),
                ".with_trace_ids.csv",
                InputFileContentType.NucleiLabeled,
            ),
            (".regional_spots", ".proximity_accepted.csv", None),
            (".regional_spots", ".CSV", None),
            (".regional_spots", "", None),
            # looptrace v0.24 to 0.26.x: "rois" a name part of its own, P0001.rois.<steps>.csv
            (
                ".rois",
                ".merge_or_discard_contributors.csv",
                InputFileContentType.MergeContributors,
            ),
            (".rois", ".proximity_rejected.csv", InputFileContentType.ProximityRejects),
            (".rois", ".with_trace_ids.csv", InputFileContentType.NucleiLabeled),
            (".rois", ".proximity_accepted.csv", None),
            (".rois", ".CSV", None),
            # Not "rois" or "regional_spots" itself, nor either past the second part.
            (".filler_rois", ".with_trace_ids.csv", None),
            (".roisx", ".with_trace_ids.csv", None),
            (".detected.rois", ".with_trace_ids.csv", None),
            (".seq_images_zarr_regional_spots", ".with_trace_ids.csv", None),
            (".regional_spotsx", ".with_trace_ids.csv", None),
            (".detected.regional_spots", ".with_trace_ids.csv", None),
        ]
    ],
)
def test_rois_suffix_is_required(
    tmp_path, get_status, prep_arg, file_type_inference_params
):
    suffix: str = file_type_inference_params.suffix
    extension: str = file_type_inference_params.extension
    arg = prep_arg(tmp_path, f"P0001{suffix}{extension}")
    observed = get_status(arg)
    assert observed == file_type_inference_params.expectation


@pytest.mark.parametrize(
    "filename",
    [
        # A field of view's tables in looptrace's analysis folders, not its napari
        # folder: the field of view is no first part, so they are not read.
        "regional_spots.FOV_1.proximity_assessed.merge_or_discard_contributors.csv",
        "rois.FOV_1.proximity_assessed.merge_or_discard_contributors.csv",
        # The merged tables, of every field of view
        "prefix.seq_images_zarr_regional_spots.proximity_assessed.merge_or_discard_contributors.csv",
        "prefix.seq_images_zarr_rois.proximity_assessed.merge_or_discard_contributors.csv",
    ],
)
def test_a_table_outside_a_napari_folder_is_not_read(filename):
    assert InputFileContentType.from_filename(filename) is None
