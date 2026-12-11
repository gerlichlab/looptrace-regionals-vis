"""Regression tests related to the parsing of the ROIs with trace IDs

Where no trace has more than two spots, each spot's trace partners are a single index
or none, and pandas reads such a column as floating-point numbers unless it's told to
read it as text. It's told so by the column's name, which differs between looptrace
0.27.0 and earlier releases, so each test reads a table of each naming.
"""

import csv
from pathlib import Path

import pytest

from looptrace_regionals_vis import get_package_examples_folder
from looptrace_regionals_vis.reader import (
    LAYER_NAMES,
    _parse_non_contributor_non_proximal_rois,
    get_reader,
)
from looptrace_regionals_vis.roi import MergedRoi, NonNuclearRoi, SingletonRoi

# The table's header, its columns named as looptrace 0.27.0 names them, and as 0.26.x
# and earlier releases do
HEADER_BY_NAMING = {
    "0.27.0": "spot_index,field_of_view,timepoint,spot_channel,z_center_px,y_center_px,x_center_px,intensity_mean,z_min_px,z_max_px,y_min_px,y_max_px,x_min_px,x_max_px,neighbor_indices,nucleus_id,trace_id,trace_partner_indices",
    "0.26.x": "index,fieldOfView,timepoint,spotChannel,zc,yc,xc,intensityMean,zMin,zMax,yMin,yMax,xMin,xMax,neighbors,nucleusNumber,traceId,tracePartners",
}

# The example table of spots with trace IDs, under each naming
EXAMPLE_TABLE_BY_NAMING = {
    "0.27.0": get_package_examples_folder()
    / "P0001.regional_spots.proximity_assessed.post_merge.nuclei_labeled.nuclei_filtered.proximity_accepted.with_trace_ids.csv",
    "0.26.x": get_package_examples_folder()
    / "legacy"
    / "P0001_rois.with_trace_ids.csv",
}


@pytest.mark.parametrize("naming", HEADER_BY_NAMING)
def test_parse_succeeds_when_each_roi_has_at_most_one_trace_partner(
    tmp_path, naming
) -> None:
    """When no trace has more than two ROIs, so each ROI has one trace partner or none, the parse must still work."""
    lines = f"""{HEADER_BY_NAMING[naming]}
3,P0001.zarr,79,0,16.527137137619988,422.5165732477932,667.2129969610728,157.0530303030303,10.527137137619988,22.527137137619988,410.5165732477932,434.5165732477932,655.2129969610728,679.2129969610728,100 101,3,13,5
4,P0001.zarr,79,0,16.950424004488077,118.88259896330818,349.6540530977019,161.81065410400436,10.950424004488076,22.95042400448808,106.88259896330818,130.88259896330817,337.6540530977019,361.6540530977019,,2,14,
5,P0001.zarr,79,0,18.177805530982404,445.4564669785048,607.9657421380375,160.33961681087763,12.177805530982404,24.177805530982404,433.4564669785048,457.4564669785048,595.9657421380375,619.9657421380375,,3,13,3
8,P0001.zarr,79,0,17.294947508199503,1701.3423124347908,1665.0076588607058,152.65736930345983,11.294947508199504,23.294947508199503,1689.3423124347908,1713.3423124347908,1653.0076588607058,1677.0076588607058,,4,17,
10,P0001.zarr,79,0,18.5289337545209,28.24453371789589,1634.215648033695,149.63521150882,12.5289337545209,24.5289337545209,16.244533717895894,40.24453371789589,1622.215648033695,1646.215648033695,,0,18,
11,P0001.zarr,79,0,18.266489401564822,533.7770489058973,1747.1225533182217,159.3707150612688,12.266489401564826,24.266489401564822,521.7770489058973,545.7770489058973,1735.1225533182217,1759.1225533182217,121 131,4,19,
"""
    rois_file: Path = tmp_path / "tmp.csv"
    rois_file.write_text(lines)
    rois = _parse_non_contributor_non_proximal_rois(rois_file)
    observed = {r.id: r.trace_partners for r in rois}
    assert observed == {3: {5}, 4: set(), 5: {3}, 8: set(), 10: set(), 11: set()}


@pytest.mark.parametrize("naming", EXAMPLE_TABLE_BY_NAMING)
def test_a_folder_in_which_no_trace_has_more_than_two_spots_is_read(
    tmp_path, naming
) -> None:
    """The example folder's spots with trace IDs, but for the one trace of three spots, give their layers."""
    source = EXAMPLE_TABLE_BY_NAMING[naming]
    with source.open(newline="") as table:
        header, *rows = list(csv.reader(table))
    trace_id_position = header.index("trace_id" if naming == "0.27.0" else "traceId")
    # Trace 16 is the only one of more than two spots.
    rows = [row for row in rows if row[trace_id_position] != "16"]
    with (tmp_path / source.name).open("w", newline="") as table:
        csv.writer(table, lineterminator="\n").writerows([header, *rows])

    read_data = get_reader(tmp_path)
    assert read_data is not None
    layers = read_data(tmp_path)

    assert {params["name"] for _, params, _ in layers} == {
        LAYER_NAMES[MergedRoi],
        LAYER_NAMES[SingletonRoi],
        LAYER_NAMES[NonNuclearRoi],
    }
    rois = _parse_non_contributor_non_proximal_rois(tmp_path / source.name)
    observed = {r.id: r.trace_partners for r in rois}
    assert observed == {
        3: {5},
        4: set(),
        5: {3},
        8: set(),
        10: set(),
        11: set(),
        13: set(),
    }
