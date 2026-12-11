"""Tests for this package's example files"""

import importlib.resources as importlib_resources
import string
from unittest import mock

import hypothesis as hyp
import pytest
from hypothesis import strategies as st

import looptrace_regionals_vis
from looptrace_regionals_vis import find_package_files

# Windows reserves these names, in any case, for devices: a path ending in one
# is a device, not a missing folder, and asking for it fails differently.
_WINDOWS_DEVICE_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

gen_non_extant_resource_folder = st.text(
    alphabet=string.ascii_letters + string.digits + "_-"
).filter(
    lambda sub: (
        sub.upper() not in _WINDOWS_DEVICE_NAMES
        and not importlib_resources.files(looptrace_regionals_vis)
        .joinpath(sub)
        .is_dir()
    )
)


# The example folder's three tables, its record of its image store and its README, and
# the legacy folder's three tables. A folder, such as the example's store, is no file.
@pytest.mark.parametrize(
    ("subfolder", "exp_file_count"), [("examples", 5), ("examples/legacy", 3)]
)
def test_package_example_files_count(subfolder, exp_file_count):
    """Test various properties of the finding of package example files."""
    examples = find_package_files(subfolder)
    assert len(examples) == exp_file_count, (
        f"Expected {exp_file_count} example files but got {len(examples)}"
    )
    assert all(fp.is_file() for fp in examples), (
        "Not all example files are seen as extant files!"
    )


@hyp.given(subfolder=gen_non_extant_resource_folder)
def test_non_extant_subfolder_search_raises_expected_error(subfolder):
    """The randomised subfolder won't exist in the resources bundled with this package."""
    with pytest.raises(FileNotFoundError):
        find_package_files(subfolder)


@hyp.given(subfolder=gen_non_extant_resource_folder)
@hyp.settings(suppress_health_check=(hyp.HealthCheck.function_scoped_fixture,))
def test_empty_subfolder_search_raises_expected_error(tmp_path, subfolder):
    """Here we patch the resource-finding call so that we simulate injecting an empty folder into the package resources."""
    filemock = mock.MagicMock()
    filemock.joinpath.return_value = tmp_path
    with (
        mock.patch(
            "looptrace_regionals_vis.importlib_resources.files", return_value=filemock
        ),
        pytest.raises(ValueError),  # noqa: PT011
    ):
        find_package_files(subfolder)
