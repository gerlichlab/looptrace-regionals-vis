## Using the plugin

### Quickstart
1. Ensure that you have an environment with the necessary dependencies installed. 
Perhaps the easiest way is to use this project's Nix shell. 
Alternatively, you could use a virtual environment that you manage yourself. 
For more, refer to the section about [installation and setup](./README.md#installation-and-environment).
1. Start Napari by typing `napari` from this project's Nix shell or with your environment activated.
1. Click and drag into the Napari window the image array of the field of view (FOV) you wish to view: the folder `0` in the FOV's ZARR store, e.g. `P0001.zarr/0`. 
For output of the `looptrace` Nextflow pipeline, the stores are in the experiment folder and shared by all analysis runs: `[EXPERIMENT]/images_zarr3/seq_images_zarr/P0001.zarr` from `looptrace` v0.25.0 on, `[EXPERIMENT]/images_zarr/seq_images_zarr/P0001.zarr` before (see [where to find the files](#where-to-find-the-files)).
1. If prompted, select to open the array with Napari builtins. 
Drag the array, not the store: Napari's builtin reader can't open a store that `looptrace` v0.25.0 or later wrote, since it finds the store's `nd2_metadata` group in place of the image ("No arrays found in zarr group"). 
napari-ome-zarr, which opens the store itself, shows each channel as a layer of its own and scales it to micrometers, so the spots, which this plugin draws in pixels and with a channel axis, don't line up with it.
1. Select "continuous" for the "auto-contrast" option in the upper-left (layer controls) pane of the Napari window.
1. Click and drag into the Napari window the folder of regional spots files for the same FOV, e.g. `P0001`. 
For output of the `looptrace` Nextflow pipeline, this is `[EXPERIMENT]/Analysis_<NNN>_<timestamp>/B13_REGIONAL_SPOT_POOLING/regional_spots_visualization/P0001`, taken from the analysis run you wish to inspect; `looptrace` 0.26.x and earlier spell the folder `regional_spots_visualisation`. 
A run with several nuclei selections has a `B13_REGIONAL_SPOT_POOLING` for each, in a folder named after it (see [where to find the files](#where-to-find-the-files)). 
Drag the FOV folder itself: dragging `B13_REGIONAL_SPOT_POOLING`, `regional_spots_visualization`, or the individual CSV files inside the FOV folder will not produce any layers.
1. If prompted, select `looptrace-regionals-vis` (this plugin) to open (the files in) this folder.
1. Use the sliders to adjust $z$ position (top), timepoint (bottom), or channel (middle).
1. Once you're finished viewing a particular FOV, select all layers and click the garbage can icon to remove them, then repeat the process for the next FOV of interest.

### What you should see
The Napari window should have three sliders:
* Bottom: the imaging timepoint
* Middle: the imaging channel
* Top: the $z$-slice

To support the possibility of detecting and visualising spots in multiple channels, we retain data from all imaging channels. We also keep all imaging timepoints for the moment (not just those with regional spot detection), though that may change. 

The spots are color-coded, each kind in a layer of its own:
* _Blue_, `proximity rejected`: discarded on account of being too close to another spot
* _Orange_, `outside nuclei`: outside every nucleus, its nucleus `0`
* _Pink_, `singletons`: individual (unmerged), and retained
* _Purple_, `merge contributors`: merge contributor
* _Yellow_, `merged`: resulting from a merge, and retained

Not every color need appear. 
Which spots the table of retained spots holds depends on the analysis run's `nuclei_spot_selection` (`looptrace` 0.27.0 and later): with `inside_nuclei` (`spot_in_nuc: true` before 0.27.0), spots outside nuclei are removed before the table is written, so there are no orange spots; with `outside_nuclei` (`use_only_non_nuclear_spots: true` before 0.27.0), every retained spot is orange; with `all_labeled` (neither setting before 0.27.0), both kinds are there. 
Likewise, if no spots were merged, the merge contributors file is empty and there are no purple or yellow spots.

Spot shape differs by $z$-slice; the $z$-slice closest to the truncated $z$-coordinate of the spot's centroid will be square while everywhere else will be circular. We do not add $z$ slices for spots for which the bounding box extends below $0$, but there can be $z$ slices "beyond" the true images, if a spot was detected close to the max $z$ depth. This may also change in a future release.

Some spots are labeled:
* For the spots _resulting from_ a merger, you should see the index of the spot itself (`i=<merge index>`).
* For the spots _contributing to_ a merger, you should see the index of the spot the merger resulted in (`i=<merge index>`).
* For the retained spots, you should see the ID of the trace each belongs to (`t=<trace ID>`). The spots outside every nucleus (orange) are labeled like those inside one (pink or yellow): a merge's result among them shows its index too.

### Necessary data files
1. The image array of each field of view you wish to view, `P0001.zarr/0` (see the [quickstart](#quickstart))
1. A folder of the field of view's tables of regional spots, named for the field of view, e.g. `P0001`, with at most one table of each of these kinds (see [the smallest and the largest folder](#the-smallest-and-the-largest-folder)):
    - A `*.merge_or_discard_contributors.csv` file: spots initially detected which were then merged together to create a new spot, or discarded
    - A `*.proximity_rejected.csv` file: spots which were discarded due to proximity to another spot
    - A `*.with_trace_ids.csv` file: spots after proximity-based filtration and labeling attribution to nuclei, with their trace IDs

A filename must say it holds regional spots, as `regional_spots` its second dot-separated part (`P0001.regional_spots.…`, as `looptrace` 0.27.0 and later name it), as `rois` its second part (`P0001.rois.…`, as v0.24 to 0.26.x do), or with its first part ending in `_rois` (`P0001_rois.…`, as earlier releases do), and must end with one of the 3 suffixes above; any further dot-separated parts in between are allowed.
For example, for FOV `P0001` and `nuclei_spot_selection: inside_nuclei`, the `looptrace` Nextflow pipeline (0.27.0 and later) writes these files:

* `P0001.regional_spots.proximity_assessed.merge_or_discard_contributors.csv`
* `P0001.regional_spots.proximity_assessed.post_merge.nuclei_labeled.nuclei_filtered.proximity_rejected.csv`
* `P0001.regional_spots.proximity_assessed.post_merge.nuclei_labeled.nuclei_filtered.proximity_accepted.with_trace_ids.csv`

The part after `nuclei_labeled` names the nuclei selection: `nuclei_filtered` for `inside_nuclei`, `outside_nuclei` for `outside_nuclei`, and none for `all_labeled` (`P0001.regional_spots.proximity_assessed.post_merge.nuclei_labeled.proximity_accepted.with_trace_ids.csv`). 
Each is read the same way, as are the files of v0.24 to 0.26.x, named the same with `rois` in place of `regional_spots`.

#### The smallest and the largest folder
__The smallest folder__ that gives a layer holds a single table of one of the three kinds, with at least one spot in it. 
Each table gives its own layers, and a table that is missing gives none: a merge contributors table gives one layer (purple), a proximity rejects table one (blue), and a table with trace IDs up to three, one for each kind of spot it holds (pink, yellow and orange). 
A table without a spot, whether an empty file or a header alone, as the merge contributors table is when no spots were merged, is fine; it simply produces no layer. 
A folder of which no table gives a layer, an empty folder among them, opens nothing: napari reports that the plugin "returned no data".

__The largest folder__ holds one table of each of the three kinds, which give at most five layers. 
Beside them it may hold:
* Any number of files that the plugin doesn't read: a file whose name doesn't end in `.csv`, in lower case (`.tsv` or `.CSV`, say), a CSV file whose name doesn't say it holds regional spots, such as `summary.csv`, and a subfolder, whose files the plugin doesn't look at.
* At most one CSV file whose name says it holds regional spots but ends in none of the three suffixes, such as `P0001.regional_spots.proximity_assessed.csv`, which the plugin doesn't read either.

A second table of one kind, whichever naming either table has, or a second CSV file of that last sort, makes the plugin refuse the whole folder: napari reports that the plugin "refused the file", and shows no layer from it. 
`looptrace` writes nothing into a field of view's folder but at most one table of each kind.

#### Where to find the files
__`looptrace` Nextflow pipeline__: the experiment folder holds the ZARRs, shared by all analysis runs, and one `Analysis_<NNN>_<timestamp>` folder per analysis run. 
Since runs may use different parameters, take the regional spots folder from the particular run you wish to inspect:

```text
[EXPERIMENT]/
├── images_zarr3/
│   └── seq_images_zarr/
│       ├── P0001.zarr/
│       │   └── 0/                            <- 1. drag this array
│       └── ...
└── Analysis_<NNN>_<timestamp>/
    └── B13_REGIONAL_SPOT_POOLING/
        └── regional_spots_visualization/
            ├── P0001/                        <- 2. then drag this folder
            │   ├── P0001.regional_spots.proximity_assessed.merge_or_discard_contributors.csv
            │   ├── P0001.regional_spots.proximity_assessed.[...].proximity_rejected.csv
            │   └── P0001.regional_spots.proximity_assessed.[...].with_trace_ids.csv
            └── ...
```

A run with several nuclei selections, such as `nuclei_spot_selection: [inside_nuclei, outside_nuclei]`, has a `B13_REGIONAL_SPOT_POOLING` for each, in a folder named after it: `Analysis_<NNN>_<timestamp>/inside_nuclei/B13_REGIONAL_SPOT_POOLING/…` and `Analysis_<NNN>_<timestamp>/outside_nuclei/B13_REGIONAL_SPOT_POOLING/…`.

__Earlier `looptrace` output__ works in the same way:
* __0.26.x and earlier:__ the folder is `regional_spots_visualisation`, and a run with nuclei branches has its folders `NUCLEAR/` and `NON_NUCLEAR/`. From v0.24 on, the files are named like `P0001.rois.proximity_assessed.merge_or_discard_contributors.csv`.
* __Before v0.25.0:__ the stores are in `[EXPERIMENT]/images_zarr/`.
* __Before v0.24:__ a per-FOV folder with files named like `P0001_rois.proximity_assessed.merge_or_discard_contributors.csv` (Nextflow pipeline), or `P0001_rois.merge_or_discard_contributors.csv`, `P0001_rois.proximity_rejected.csv`, and `P0001_rois.with_trace_ids.csv` (earlier still).

### File format notes
* For each spot, the following must be parsed:
    * Index
    * Center point
    * Bounding box
    * Detection timepoint
    * Detection channel
* The index is read from the `spot_index` column, which restarts in each field of view.
* The center point's coordinates are read from `z_center_px`, `y_center_px` and `x_center_px` columns.
* The bounding box is defined by columns named `z_min_px`, `z_max_px`, `y_min_px`, `y_max_px`, `x_min_px` and `x_max_px`.
* The timepoint is read from column `timepoint`.
* The channel is read from the `spot_channel` column.
* For the merge contributors file, the `merge_output_index` column is parsed to get the index of the merge result.
* For the proximity rejects file, the `too_close_spot_indices` column is parsed to get the indices of the spots each was too close to.
* For the `*.with_trace_ids.csv` file, the following additional columns are parsed:
    * `neighbor_indices` (to tell singleton spots from merger output spots)
    * `nucleus_id` (to tell nuclear from non-nuclear spots)
    * `trace_id` (to label each spot with its trace)
    * `trace_partner_indices` (the other spots in the same trace)
* A column that lists spot indices (`neighbor_indices`, `too_close_spot_indices`, `trace_partner_indices`) separates them with spaces.
* `looptrace` 0.26.x and earlier name these columns `index`, `zc`, `yc`, `xc`, `zMin`, `zMax`, `yMin`, `yMax`, `xMin`, `xMax`, `timepoint`, `spotChannel`, `mergeOutput`, `tooCloseRois`, `neighbors`, `nucleusNumber`, `traceId` and `tracePartners`; a table with these names is read the same way.

### Customizability
* `LOOPTRACE__DISPLAY_SINGLETON_ROI_IDS` can be used to indicate that any singleton spot should have its index displayed. 
This behavior is triggered by setting this environment variable to `1` or `TRUE`.
* `LOOPTRACE__DISPLAY_PROXIMITY_REJECTS_ANNOTATION` can be used to indicate that any spot rejected for proximity should be labeled with its index and those of its proximal neighbors. 
This behavior is triggered by setting this environment variable to `1` or `TRUE`.
* `LOOPTRACE__MAX_PROXIMITY_PARTNERS_TO_DISPLAY` can be used to set the maximum number of neighbors which should be displayed for a spot discarded on account of proximity to others. 
The default is 5.
