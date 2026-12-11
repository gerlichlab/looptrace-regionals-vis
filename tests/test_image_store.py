"""Finding the image store a field of view's folder records, as looptrace 0.27.0 writes it"""

import json
import shutil
from pathlib import Path, PurePosixPath

import pytest
from looptrace_layout import Spot, make_experiment, write_record, write_store

from looptrace_regionals_vis.image_store import (
    ImageStoreRecord,
    ImageStoreRecordError,
    find_store,
    is_store,
    read_record,
    record_paths,
    store_candidates,
    store_shape,
)
from looptrace_regionals_vis.reader import get_reader

SHAPE = (3, 2, 5, 16, 20)
SPOTS = [Spot(index=0, timepoint=1, channel=1, z=2.0, y=8.0, x=10.0)]
# A path on the machine looptrace ran on, which the test's machine doesn't have
ELSEWHERE = "/groups/lab/experiments/006743/images_zarr3/seq_images_zarr/P0001.zarr"


# The record


def test_a_record_gives_the_stores_path_and_shape(tmp_path):
    path = write_record(tmp_path, store=ELSEWHERE, shape=SHAPE)
    assert read_record(path) == ImageStoreRecord(
        path=PurePosixPath(ELSEWHERE), shape=SHAPE
    )


def test_a_record_may_leave_out_the_shape(tmp_path):
    path = write_record(tmp_path, store=ELSEWHERE)
    assert read_record(path).shape is None


def test_a_record_s_other_keys_are_ignored(tmp_path):
    path = tmp_path / "P0001.image_store.json"
    path.write_text(json.dumps({"image_store": ELSEWHERE, "later": [1, 2]}))
    assert read_record(path).path == PurePosixPath(ELSEWHERE)


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        "[]",
        "{}",
        json.dumps({"image_store": ""}),
        json.dumps({"image_store": 3}),
        json.dumps({"image_store": ELSEWHERE, "image_shape": "3 2 5"}),
        json.dumps({"image_store": ELSEWHERE, "image_shape": [3, 2.5]}),
        json.dumps({"image_store": ELSEWHERE, "image_shape": [True, 2]}),
    ],
)
def test_a_record_that_can_t_be_read_raises_its_own_error(tmp_path, content):
    path = tmp_path / "P0001.image_store.json"
    path.write_text(content)
    with pytest.raises(ImageStoreRecordError):
        read_record(path)


def test_a_folder_s_records_are_the_files_named_so(tmp_path):
    write_record(tmp_path, store=ELSEWHERE)
    (tmp_path / "notes.image_store.json.txt").write_text("")
    (tmp_path / "sub.image_store.json").mkdir()
    assert [p.name for p in record_paths(tmp_path)] == [
        f"{tmp_path.name}.image_store.json"
    ]


def test_a_folder_with_one_record_is_read(tmp_path):
    folder = tmp_path / "P0001"
    folder.mkdir()
    write_record(folder, store=ELSEWHERE)
    assert callable(get_reader(folder))


def test_a_folder_with_two_records_is_refused(tmp_path):
    # A folder names one store at most, as it holds one table of a kind.
    folder = tmp_path / "P0001"
    folder.mkdir()
    write_record(folder, store=ELSEWHERE)
    (folder / "P0002.image_store.json").write_text(json.dumps({"image_store": "x"}))
    assert get_reader(folder) is None


# Where the store is looked for


def test_the_store_is_looked_for_at_its_path_then_in_the_folder_then_above(tmp_path):
    folder = tmp_path / "exp" / "Analysis_001" / "B13" / "viz" / "P0001"
    folder.mkdir(parents=True)
    record = ImageStoreRecord(path=PurePosixPath(ELSEWHERE), shape=None)
    candidates = store_candidates(folder, record)
    assert candidates[:2] == [Path(ELSEWHERE), folder / "P0001.zarr"]
    layout = Path("images_zarr3", "seq_images_zarr", "P0001.zarr")
    above = [p.parent.parent.parent for p in candidates[2:]]
    assert [p.relative_to(p.parent.parent.parent) for p in candidates[2:]] == [
        layout
    ] * len(above)
    # Nearest first, up to the root, each folder once.
    assert above[:5] == list(folder.absolute().parents)[:5]
    assert len(candidates) == len(set(candidates))


def test_the_store_is_found_at_its_recorded_path(tmp_path):
    exp = make_experiment(tmp_path / "exp", shape=SHAPE, spots=SPOTS)
    search = find_store(exp.fov_folder, read_record(record_paths(exp.fov_folder)[0]))
    assert search.store == exp.store.absolute()
    assert search.tried == []


@pytest.mark.parametrize("branch", [None, "inside_nuclei"])
def test_a_store_whose_recorded_path_is_gone_is_found_above_the_folder(
    tmp_path, branch
):
    # As on a share mounted under another path: the experiment folder is whole, but
    # not where the run saw it.
    exp = make_experiment(tmp_path / "run", shape=SHAPE, spots=SPOTS, branch=branch)
    moved = tmp_path / "mounted" / "elsewhere"
    moved.parent.mkdir()
    shutil.move(exp.root, moved)
    folder = moved / exp.fov_folder.relative_to(exp.root)
    search = find_store(folder, read_record(record_paths(folder)[0]))
    assert search.store is not None
    assert (
        search.store.resolve()
        == (moved / "images_zarr3" / "seq_images_zarr" / "P0001.zarr").resolve()
    )
    assert search.tried[0] == (exp.store.absolute(), "no store")


def test_a_store_put_in_the_folder_is_found_before_one_above_it(tmp_path):
    exp = make_experiment(tmp_path / "exp", shape=SHAPE, spots=SPOTS)
    write_record(exp.fov_folder, store=ELSEWHERE, shape=SHAPE)
    shutil.copytree(exp.store, exp.fov_folder / "P0001.zarr")
    search = find_store(exp.fov_folder, read_record(record_paths(exp.fov_folder)[0]))
    assert search.store == exp.fov_folder / "P0001.zarr"


def test_a_store_of_another_shape_is_passed_over(tmp_path):
    exp = make_experiment(tmp_path / "exp", shape=SHAPE, spots=SPOTS)
    other = exp.fov_folder / "P0001.zarr"
    write_store(other, shape=(3, 2, 5, 16, 21))
    write_record(exp.fov_folder, store=ELSEWHERE, shape=SHAPE)
    search = find_store(exp.fov_folder, read_record(record_paths(exp.fov_folder)[0]))
    # Nothing at the recorded path, another store in the folder; above, the right one.
    assert search.store is not None
    assert search.store.resolve() == exp.store.resolve()
    assert search.tried[:2] == [
        (Path(ELSEWHERE), "no store"),
        (other, "a store of shape [3, 2, 5, 16, 21], not [3, 2, 5, 16, 20]"),
    ]


def test_without_a_recorded_shape_the_first_store_is_taken(tmp_path):
    exp = make_experiment(tmp_path / "exp", shape=SHAPE, spots=SPOTS)
    other = exp.fov_folder / "P0001.zarr"
    write_store(other, shape=(3, 2, 5, 16, 21))
    write_record(exp.fov_folder, store=ELSEWHERE)
    search = find_store(exp.fov_folder, read_record(record_paths(exp.fov_folder)[0]))
    assert search.store == other


def test_without_a_store_every_place_looked_at_is_told(tmp_path):
    exp = make_experiment(tmp_path / "exp", shape=SHAPE, spots=SPOTS)
    shutil.rmtree(exp.store)
    record = read_record(record_paths(exp.fov_folder)[0])
    search = find_store(exp.fov_folder, record)
    assert search.store is None
    assert [place for place, _ in search.tried] == store_candidates(
        exp.fov_folder, record
    )
    assert {what for _, what in search.tried} == {"no store"}


# What a store is


def test_a_store_is_a_zarr_group(tmp_path):
    write_store(tmp_path / "P0001.zarr", shape=SHAPE)
    assert is_store(tmp_path / "P0001.zarr")
    # Its array, a folder without zarr metadata, and no folder at all are not.
    assert not is_store(tmp_path / "P0001.zarr" / "0")
    assert not is_store(tmp_path)
    assert not is_store(tmp_path / "P0002.zarr")


def test_a_store_s_shape_is_that_of_its_image_array(tmp_path):
    write_store(tmp_path / "P0001.zarr", shape=SHAPE)
    assert store_shape(tmp_path / "P0001.zarr") == SHAPE


def test_a_store_without_multiscales_has_its_image_at_0(tmp_path):
    # A store converted from one without OME multiscales has none either.
    write_store(tmp_path / "P0001.zarr", shape=SHAPE, multiscales=False)
    assert store_shape(tmp_path / "P0001.zarr") == SHAPE
