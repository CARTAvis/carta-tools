#!/usr/bin/env bash
# This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
# Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
# Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
# SPDX-License-Identifier: GPL-3.0-or-later

# Run the tests with the versions in fits2zarr.py.lock. Set CARTA_ZARR_BENCH to carta-zarr-bench to
# also read the output through carta-zarr. Set FITS2ZARR_LATEST=1 to test the latest XRADIO and the
# latest packages instead. Extra arguments go to pytest.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
requirements=$(mktemp)
trap 'rm -f "$requirements"' EXIT
if [ "${FITS2ZARR_LATEST:-}" = 1 ]; then
    printf '%s\n' "xradio[zarr]" astropy dask zarr > "$requirements"
else
    uv export --quiet --script "$here/../fits2zarr.py" --no-hashes > "$requirements"
fi
uv run --quiet --no-project --python-preference only-managed --with-requirements "$requirements" --with pytest \
    pytest -p no:cacheprovider "$here" "$@"
