## Examples
This folder is one field of view's folder of regional spots as `looptrace` 0.27.0 publishes it, in `B13_REGIONAL_SPOT_POOLING/regional_spots_visualization/P0001/`, with a made-up image: drag it into napari to see what the plugin shows, then go to timepoint 79, where the spots are.

It holds:
* The field of view's three tables, `P0001.regional_spots.….csv`, with the names and columns of `looptrace` 0.27.0.
* `P0001.image_store.json`, the record of the field of view's image store, as `looptrace` 0.27.0 writes it. Its `image_store` is a path on the cluster, `/groups/example_lab/…/images_zarr3/seq_images_zarr/P0001.zarr`, which your machine doesn't have, so the plugin finds the copy of the store in this folder, `P0001.zarr`, as it finds a copy put into a field of view's folder taken elsewhere. Its `image_shape` is the shape of that copy's array.
* `P0001.zarr`, a made-up image store, laid out as `looptrace` 0.27.0 writes one: 80 timepoints, 2 channels, `Cy5`, the spots', and `Cy3`, with a bead, hidden at first, and 30 $z$-slices of 1714 × 1760 pixels, each voxel 0.3 × 0.1075 × 0.1075 µm. Only timepoint 79, the spots', holds an image: a Gaussian spot at each spot's center on a background of 0. Every other timepoint is 0 throughout, which zarr doesn't store, so the store takes about 50 KB.

`legacy/` holds the same spots' tables as `looptrace` releases before v0.24 named them and their columns. It names no image store, so it opens in pixels, with a note that says so.

`scripts/make_example.py`, in the repository, writes `P0001.zarr` and the record from the tables. It's deterministic: run again, it writes the same store.
