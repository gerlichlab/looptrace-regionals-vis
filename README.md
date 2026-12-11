# looptrace-regionals-vis
[![CI - Test](https://github.com/gerlichlab/looptrace-regionals-vis/actions/workflows/tests.yaml/badge.svg)](https://github.com/gerlichlab/looptrace-regionals-vis/actions/workflows/tests.yaml)
[![Formatting](https://github.com/gerlichlab/looptrace-regionals-vis/actions/workflows/format.yaml/badge.svg)](https://github.com/gerlichlab/looptrace-regionals-vis/actions/workflows/format.yaml)
[![Linting](https://github.com/gerlichlab/looptrace-regionals-vis/actions/workflows/lint.yaml/badge.svg)](https://github.com/gerlichlab/looptrace-regionals-vis/actions/workflows/lint.yaml)

A `napari` plugin to facilitate interactive viewing of regional barcode spots

## Platforms
Viewing with napari, and this project's Nix development shell, are supported on macOS only.
* On Linux and Windows, `nix-shell` stops before it builds anything, with the message "looptrace-regionals-vis: the development shell and viewing with napari are supported on macOS only."
* napari and PyQt6 aren't installed there: `pyproject.toml` marks them `sys_platform == 'darwin'`.
* CI still tests the plugin's reader on Linux, macOS and Windows, without napari.

To view looptrace's outputs, use looptrace's own Nix shell on macOS, which installs napari with all three of looptrace's napari plugins (this one, [looptrace-loci-vis](https://github.com/gerlichlab/looptrace-loci-vis) and [nuclei-vis-napari](https://github.com/gerlichlab/nuclei-vis-napari)) and napari-ome-zarr.
