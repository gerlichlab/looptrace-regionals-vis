# Changelog
All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [v0.12.0] - 2026-12-11

### Added
* A field of view's folder opens with the field of view's image, and the spots line up with it ([issue 33](https://github.com/gerlichlab/looptrace-regionals-vis/issues/33)). From `looptrace` 0.27.0 the folder holds `P0001.image_store.json`, a record of where the field of view's image store is: `image_store`, the store's path as the run reached it, and `image_shape`, the shape of its (t, c, z, y, x) array ([looptrace issue 666](https://github.com/gerlichlab/looptrace/issues/666)). The plugin looks for the store at the recorded path, then as `P0001.zarr` in the folder, then as `images_zarr3/seq_images_zarr/P0001.zarr` in each folder above it, as on a share mounted under another path, and takes the first whose array has the recorded shape. It shows the image as napari-ome-zarr does, a layer per channel, (t, z, y, x), read a plane at a time as napari shows it, scaled and with units by the store's OME metadata, named by the ND2 metadata's channel names, and in the store's OME channel colors when it has them, else gray. The channels the spots are in are shown and the others hidden, which napari then doesn't read; a folder without spots shows every channel. The spots are drawn in the same frame: (t, z, y, x), the channel left out, with the image's scale, units and axis labels, so they line up with the image, and with the store if it is also opened with napari-ome-zarr. When the spots are in more than one channel, each kind has a layer per channel, named by it, such as `singletons (channel 1)`. No z-slice is drawn beyond the image's last. Before, the spots were drawn in 5D, with a channel axis, in pixels, and the store opened with napari-ome-zarr, a 4D layer per channel in micrometers, put a spot's channel on the image's timepoint, and its z, y and x divided by the voxel's size: a spot at t=2, c=1, z=3, y=10, x=20 lay on the image's voxel t=1, z=10, y=93, x=187. A folder without a record, or whose store isn't found, can't be read, or doesn't hold its spots, is drawn as before, in pixels without the image.
* A folder whose spots are drawn in pixels, without the image, says so, in a notification in napari's window, a warning of the plugin's own, `PixelModeWarning`, in the terminal outside napari ([issue 33](https://github.com/gerlichlab/looptrace-regionals-vis/issues/33)). It says why: the folder names no image store, as `looptrace` before 0.27.0 named none; its record can't be read; the store is at none of the places looked at, each named with what was found there, nothing or a store of another shape; or the spots lie beyond the store's timepoints or channels. And it says how to see the image: drag the store's image array, `P0001.zarr/0`, into napari and open it with napari builtins, as the spots are drawn in pixels with a channel axis, or, for a folder with a record, put a copy of the store in the folder. A folder without spots says nothing. napari shows a note once per session.
* The example folder opens with an image, to try one drop without a `looptrace` run ([issue 33](https://github.com/gerlichlab/looptrace-regionals-vis/issues/33)). Beside its tables it holds a made-up image store, `P0001.zarr`, laid out as `looptrace` 0.27.0 writes one, with a Gaussian spot at each spot's center at timepoint 79 in channel `Cy5` and a bead in channel `Cy3`, and the record of it, `P0001.image_store.json`, whose path is one on the cluster that a user's machine doesn't have, so the plugin finds the copy in the folder. The other timepoints are empty, which zarr doesn't store, so the store takes 49 KB. `scripts/make_example.py` writes both from the tables, the same on every run. The example's README says what it holds, and the user guide's quickstart points at it. The `legacy` folder, which names no store, opens in pixels.

### Changed
* The user guide says to drag a field of view's folder alone, which opens with its image, and where the plugin finds the image ([issue 33](https://github.com/gerlichlab/looptrace-regionals-vis/issues/33)). It says what the window then shows, two sliders and a layer per channel, the spot channels shown, and how a folder from `looptrace` before 0.27.0 opens, in pixels, and is seen on the image: with its array, `P0001.zarr/0`, dragged too and opened with napari builtins, as v0.11.0's guide said for every folder. It says which stores line up with the spots opened beside them, and what the record holds.
* The plugin depends on `dask` directly, which gertils already requires, to read the image store a plane at a time; the lock changes only its content hash.
* Each layer of spots is named for the spots it shows, as the user guide's legend names them by their colors: `singletons` (pink), `merged` (yellow), `merge contributors` (purple), `proximity rejected` (blue) and `outside nuclei` (orange), where they were named for the classes that hold them, `SingletonRoi`, `MergedRoi`, `MergeContributorRoi`, `ProximityRejectedRoi` and `NonNuclearRoi` ([issue 33](https://github.com/gerlichlab/looptrace-regionals-vis/issues/33)).

## [v0.11.0] - 2026-12-11

### Added
* The user guide says which files a field of view's folder may hold, at the least and at the most ([issue 22](https://github.com/gerlichlab/looptrace-regionals-vis/issues/22)). A single table of one of the three kinds, with a spot, gives a layer; a folder of which no table gives a layer opens nothing. One table of each kind gives at most five layers; beside them a folder may hold any number of files the plugin doesn't read, and at most one CSV file named as a table of regional spots of none of the three kinds. A second table of one kind, or a second such file, makes the plugin refuse the folder.

### Changed
* Read the regional spots folders of `looptrace` 0.27.0, and still those of 0.26.x and earlier releases. From 0.27.0 a field of view's tables are named `P0001.regional_spots.<steps>.csv`, where 0.26.x wrote `P0001.rois.<steps>.csv`, and their columns are renamed: `index` is `spot_index`, `spotChannel` is `spot_channel`, `zc`, `yc` and `xc` are `z_center_px`, `y_center_px` and `x_center_px`, `zMin` to `xMax` are `z_min_px` to `x_max_px`, `mergeOutput` is `merge_output_index`, `tooCloseRois` is `too_close_spot_indices`, `neighbors` is `neighbor_indices`, `tracePartners` is `trace_partner_indices`, `traceId` is `trace_id` and `nucleusNumber` is `nucleus_id`. v0.10.0 read no file of a 0.27.0 folder, so napari showed no layer. A table of either naming is now read, and its columns are renamed to 0.27.0's names; a spot is read by its `spot_index`, or by its `index` in a table from an earlier release ([looptrace issue 586](https://github.com/gerlichlab/looptrace/issues/586)). The columns that list spot indices are read as text under both names: pandas ignores the type it is given for a column that a table lacks, so with only one naming's names, a field of view of the other in which no trace has more than two spots would again fail to load. `napari.yaml` lists the file names of all three namings, where it listed only those of releases before v0.24.
* The example folder holds a field of view's tables as `looptrace` 0.27.0 names them and their columns. The tables it held, named as releases before v0.24 named them, are in its `legacy` subfolder. The tests read both folders, and check the values parsed from each kind of table under each naming.
* The Nix development shell refuses any system but macOS, before it builds anything, with a message saying that the shell and viewing with napari are supported on macOS only. On Linux it installed no napari, which the plugin installs on macOS only, and a napari installed into it by hand failed to load numpy ([issue 27](https://github.com/gerlichlab/looptrace-regionals-vis/issues/27)). The README says so in a section, Platforms, which points to looptrace's own Nix shell for viewing its outputs.

### Removed
* The `dev` dependency group, which held pytest alone, at a bound other than the `testsuite` group's ([issue 23](https://github.com/gerlichlab/looptrace-regionals-vis/issues/23)). Neither CI nor the Nix shell installed it; the `testsuite` group gives the tests their pytest. The lock keeps pytest 7.4.4 and every other version.

### Fixed
* The user guide said to open a field of view's image store with napari's builtins, which cannot open a store that `looptrace` v0.25.0 or later wrote: they find its `nd2_metadata` group in place of the image. It now says to drag the store's image array, `P0001.zarr/0`, which they open as a single layer in pixels, as the plugin draws the spots. napari-ome-zarr, which opens the store, shows each channel as a layer of its own, in micrometers, so the spots don't line up with it. The guide also names the folders and settings of `looptrace` 0.27.0: the stores' folder `images_zarr3`, the napari folder `regional_spots_visualization`, and `nuclei_spot_selection`, whose selections each have a folder, `inside_nuclei/` or `outside_nuclei/`, where 0.26.x has `spot_in_nuc` and `NUCLEAR/` or `NON_NUCLEAR/`. An orange spot is one outside every nucleus, not one discarded, and every retained spot inside a nucleus is labeled with its trace ID.
* A spot outside every nucleus (orange) had no label ([looptrace issue 462](https://github.com/gerlichlab/looptrace/issues/462)). The plugin kept only its timepoint, channel and box, and dropped what the table has of it: its index, trace ID and trace partners, and for a merge's result the spots merged into it. It now keeps them, and labels such a spot by the rules of a spot inside a nucleus: with its trace ID, `t=<trace ID>`, a merge's result with its index too, `i=<index>`, and a singleton with its index if `LOOPTRACE__DISPLAY_SINGLETON_ROI_IDS` is set. A table without trace IDs, which the plugin could not read, now opens, and a spot without a trace ID shows no `t=`. Each layer's text comes from one feature, `label`, where it was put together from `mergeId`, `traceId`, `roiId` or `proximityAnnotation`; the other layers' text is unchanged.

## [v0.10.0] - 2026-11-04

### Added
* Support for Python 3.14, as gertils v0.9.0 has. CI runs on Python 3.12, 3.13 and 3.14.
* Support for napari 0.10 on macOS: the plugin allows napari 0.9.2 to 0.10. In napari 0.10, the example folder opens with all five layers of ROIs, on Python 3.12 and 3.14.

### Changed
* Depend on `gertils` v0.9.0, which no longer depends on numpydoc_decorator and allows Python 3.14.
* The lock is updated to the newest releases, among them napari 0.10.0, npe2 0.10.1 and PyQt6 6.12.

### Removed
* The dependency on numpydoc_decorator, whose newest release allows only Python below 3.14. See [looptrace issue 584](https://github.com/gerlichlab/looptrace/issues/584). Each docstring its `@doc` wrote when a module was imported is now written in the source, so ruff's docstring rules check it and an editor shows it. A test checks each Parameters section in the package, private functions' too, as `@doc` checked those it wrote: that it names the parameters, or a dataclass's fields, in order, with their defaults. Where `@doc` expanded a type from an annotation into a long string, or into `UnionType[...]`, which is neither Python nor numpydoc, the docstring names the type alias instead, such as `FloatLike`, `PathOrPaths` or `Reader`, as gertils and the other plugins do. `get_reader`'s docstring says that it reads a folder, where it spoke of a single-file parser, and `find_package_files`' that it lists the files of the resource folder it is given, not only the examples. The type information for numpydoc_decorator in `typings/` goes too, with its exemptions from ruff's rules. With gertils v0.9.0, which drops it too, it leaves the lock.

### Fixed
* A field of view in which no trace has more than two ROIs could not be read. Each ROI's trace partners in `*.with_trace_ids.csv` are then a single ID or none, and pandas reads such a column as floating-point numbers, which the plugin refused with a `TypeError`, so napari loaded nothing from the folder. The table's columns of ROI IDs, `neighbors` and `tracePartners`, are now read as text, as is `tooCloseRois` in `*.proximity_rejected.csv`.

## [v0.9.0] - 2026-11-02

### Added
* Support for Python 3.13, as gertils v0.8.0 has. CI runs on Python 3.12 and 3.13. The lock moves `numpydoc_decorator` 2.2.1 -> 2.3.0, which allows Python 3.13 where 2.2.1 stopped at 3.12, as gertils locks it.

### Changed
* Depend on `gertils` v0.8.0, which requires zarr 3.1 or later and numpy 1.26 or later. The plugin reads no zarr data itself; it declares zarr 3.1 or later, where it allowed zarr 2.4.12, since napari's own reader opens the image stores with it.
See [looptrace issue 579](https://github.com/gerlichlab/looptrace/issues/579), which moves looptrace to zarr 3.
* Require napari 0.9.2 or later on macOS, where 0.4.19.post1 was allowed too. The zarr reader of napari 0.4.19 cannot open a zarr 3 store, and looptrace's next release moves to napari 0.9.2 with numpy 2, where it kept 0.4.19 while it held numpy below 1.25. The plugin's lock and macOS CI already used 0.9.2.
* Type-check with `pyright` instead of `mypy`, as gertils and spotfishing do (#30). The package is checked strictly and the tests at the standard level. The line length is 88, ruff's default, where it was 100, as in the other repositories behind looptrace.
* ruff 0.7.4 -> 0.17.3 and pyright 1.1.411 -> 1.1.414, the newest releases, as in looptrace, gertils and the other plugins. The configuration names the rules that ruff renamed (`TC002`, `TC003`), no longer names those it removed (`ANN101`, `ANN102`), and ignores two that every rule now brings in: a copyright notice in each file (`CPY001`), as the LICENSE covers them all, and `X | None` for `Optional[X]` (`UP045`), which ruff split out of `UP007`, already ignored. pyright 1.1.414 finds nothing new. Five files are reformatted by ruff's newer style.

### Removed
* Support for Python 3.11. looptrace-regionals-vis requires Python 3.12 or 3.13, as gertils v0.8.0 does, and the newest releases of numpy, zarr and numcodecs. looptrace already requires Python 3.12. The Nix shell uses Python 3.12, the lowest supported, and ruff targets it.

## [v0.8.0] - 2026-10-13

### Changed
* Depend on `gertils` v0.7.0.
* Drop support for Python 3.10, which gertils v0.7.0 no longer supports: looptrace-regionals-vis requires Python 3.11 or 3.12, and no longer depends on `importlib_resources`.
* Allow napari 0.5 to 0.9 on macOS, as well as 0.4.19.post1, where it was pinned at 0.4.19.post1 since napari 0.9 needs Python 3.11. The plugin's own lock and macOS CI use napari 0.9.2; looptrace, which holds numpy below the 1.25 that napari 0.9 needs, keeps 0.4.19.
* The Nix shell uses nixpkgs 26.05, with Poetry 2, and `poetry.lock` is in Poetry 2's format.
* CI installs the newest Poetry, as it already did: the `poetry-version` the workflows set, `1.7.1`, is not an input of the action that installs Poetry, so it had no effect. Each CI job caches its environment separately, per Python.

## [v0.7.0] - 2026-10-07

### Changed
* Read the regional spots folders of `looptrace` v0.24. From v0.24 a field of view's tables are named `P0001.rois.<steps>.csv`, with `rois` a name part of its own, where earlier releases wrote `P0001_rois.<steps>.csv`; the plugin accepted only the latter, so dropping a v0.24 folder gave napari no data ("returned no data"). Both spellings are now read; the columns are the same.
* Checked under napari 0.9.2 as well as 0.4.19: the test suite passes on both. The napari pin (`==0.4.19.post1` on macOS) is unchanged, since napari 0.9 needs Python 3.11 or later and this project still supports 3.10.

## [v0.6.0] - 2026-04-19

### Changed
* Update expected files and columns list for compatibility with new `looptrace` release, version 0.18.0.

## [v0.5.8] - 2025-11-04

### Changed
* Depend on latest (v0.6.1) version of `gertils`.

## [v0.5.7] - 2025-07-18

### Fixed
* Finished the fix for the case of empty input data file.

## [v0.5.6] - 2025-07-17

### Fixed
* Now empty data files should cause no problem.

## [v0.5.5] - 2025-05-23

### Fixed
* Repaired bug by which parse of the column of adjacent ROI IDs can fail to parse when every value is a singleton, as this causes the column to be parsed as numeric rather than text.

## [v0.5.4] - 2025-04-01

### Changed
* Switch to Poetry for project build system

## [v0.5.3] - 2025-03-28

### Changed
* Fix version of `ruff` to v0.7.4, which should be the [last before a metadata info version update](https://github.com/astral-sh/ruff/issues/14681) which will require a Poetry update to at least 1.8.5.

## [v0.5.2] - 2025-03-26

### Changed
* Fix version of `ruff` to v0.8.0, which is the [last before a metadata info version update](https://github.com/astral-sh/ruff/issues/14681) which will require a Poetry update to at least 1.8.5.

## [v0.5.1] - 2025-03-21

### Changed
* Bump version of `gertils` dependency to v0.6.0.

## [v0.5.0] - 2025-02-21

### Added
* `LOOPTRACE__DISPLAY_SINGLETON_ROI_IDS`, as an environment variable to indicate that any singleton ROI should have its ID displayed. 
The default is false, but truth can be set with `1` or `TRUE`.
* `LOOPTRACE__DISPLAY_PROXIMITY_REJECTS_ANNOTATION`, as an environment variable to indicate that any ROI rejected for proximity should be labeled with its ID and those of its proximal neighbors. 
The default is false, but truth can be set with `1` or `TRUE`.
* `LOOPTRACE__MAX_PROXIMITY_PARTNERS_TO_DISPLAY`, as an environment variable to set the maximum number of neighbors which should be displayed for a ROI discarded on account of proximity to others. 
The default is 5.

## [v0.4.1] - 2024-12-03

### Changed
* Always display trace ID, for every final (merged or singleton) spot.
See [Issue 18](https://github.com/gerlichlab/looptrace-regionals-vis/issues/18) and [Issue 19](https://github.com/gerlichlab/looptrace-regionals-vis/issues/19).
* Use implementation of `NucleusNumber` from `gertils`.

## [v0.4.0] - 2024-11-27
This release supports `looptrace` v0.11.1.

### Changed
* Updated expected _intra_-field, _inter_-value delimiter to match changes in `looptrace`

## [v0.3.2] - 2024-11-21

### Changed
* Update version of `gertils` dependency to latest version (v0.5.1).

## [v0.3.1] - 2024-11-21
This is compatible with the 0.11.x line of `looptrace`.

### Changed
* Support Python 3.12.
* Bump up dependencies on `gertils` and `numpydoc_decorator`.

## [v0.3.0] - 2024-11-20
This is compatible with the 0.11.x line of `looptrace`.

### Changed
* Updated expected column and file names of input to match those emitted by `looptrace` processing; 
in particular, the file previously represented by `*_rois.proximity_accepted.nuclei_labeled.csv` is replaced by `*_rois.with_trace_ids.csv`.

### Added
* Now the joint tracing structure of ROIs from different regional barcodes / imaging timepoints can be visualised.

### Changed
* Adapted to new `looptrace` column names

## [v0.2.0] - 2024-10-21
* This is compatible with the 0.10.x line line of `looptrace`.

### Changed
* Patterns expected for input files:
    * `*_rois.merge_contributors.csv`
    * `*_rois.proximity_rejected.csv`
    * `*_rois.proximity_accepted.nuclei_labeled.csv`
* Visualising spots as discrete (nonoverlapping) sets
* Visualising 5 sets of spots:
    * Merge contributors
    * Proximity rejects (spots too close together)
    * Nuclear rejects (spots not in a nucleus)
    * Accepted singletons
    * Accepted mergers

## [v0.1.0] - 2024-04-28
 
### Added
* This package, first release
