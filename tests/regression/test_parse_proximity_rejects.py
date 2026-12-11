"""Regression tests related to the parsing of the proximity-rejected ROIs"""

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from looptrace_regionals_vis.reader import _parse_proximity_rejects

if TYPE_CHECKING:
    from looptrace_regionals_vis.types import RoiId

# The table's header, its columns named as looptrace 0.27.0 names them, and as 0.26.x
# and earlier releases do
HEADER_BY_NAMING = {
    "0.27.0": "spot_index,field_of_view,timepoint,spot_channel,z_center_px,y_center_px,x_center_px,z_min_px,z_max_px,y_min_px,y_max_px,x_min_px,x_max_px,too_close_spot_indices",
    "0.26.x": "index,fieldOfView,timepoint,spotChannel,zc,yc,xc,zMin,zMax,yMin,yMax,xMin,xMax,tooCloseRois",
}


@pytest.mark.parametrize("naming", HEADER_BY_NAMING)
def test_parse_succeeds_when_all_records_have_single_roi_proximal(
    tmp_path, naming
) -> None:
    """When each proximity-rejected ROI has a single other ROI as neighbor, the parse must still work."""
    lines = f"""{HEADER_BY_NAMING[naming]}
0,P0001,16,0,13.019719,47.112637,2745.086570,7.019719,19.019719,35.112637,59.112637,2733.086570,2757.086570,1812
1,P0001,16,0,12.882916,128.017592,3067.997290,6.882916,18.882916,116.017592,140.017592,3055.997290,3079.997290,1816
2,P0001,16,0,13.033545,173.382776,3067.833044,7.033545,19.033545,161.382776,185.382776,3055.833044,3079.833044,1823
3,P0001,16,0,12.903005,418.229036,2878.154108,6.903005,18.903005,406.229036,430.229036,2866.154108,2890.154108,1831
5,P0001,16,0,13.200682,717.412058,3189.328873,7.200682,19.200682,705.412058,729.412058,3177.328873,3201.328873,2012
"""
    rois_file: Path = tmp_path / "tmp.csv"
    rois_file.write_text(lines)
    initial_result = _parse_proximity_rejects(rois_file)
    expected: list[set[RoiId]] = [{i} for i in [1812, 1816, 1823, 1831, 2012]]
    observed: list[set[RoiId]] = [r[1] for r in initial_result]
    assert observed == expected


@pytest.mark.parametrize("naming", HEADER_BY_NAMING)
def test_parse_keeps_integers_when_no_column_is_text(tmp_path, naming) -> None:
    """Without a column of text, such as the field of view, pandas gives each row's values as floats; the IDs, timepoint and channel must still be integers."""
    # The header without its field of view
    names = HEADER_BY_NAMING[naming].split(",")
    header = ",".join(names[:1] + names[2:])
    lines = f"""{header}
0,16,0,13.019719,47.112637,2745.086570,7.019719,19.019719,35.112637,59.112637,2733.086570,2757.086570,1812
1,16,0,12.882916,128.017592,3067.997290,6.882916,18.882916,116.017592,140.017592,3055.997290,3079.997290,1816
"""
    rois_file: Path = tmp_path / "tmp.csv"
    rois_file.write_text(lines)
    parsed = _parse_proximity_rejects(rois_file)
    observed = [
        (roi_id, neighbors, timepoint, channel)
        for roi_id, neighbors, timepoint, channel, _ in parsed
    ]
    assert observed == [(0, {1812}, 16, 0), (1, {1816}, 16, 0)]
    assert all(
        type(value) is int
        for roi_id, _, timepoint, channel in observed
        for value in (roi_id, timepoint, channel)
    )
