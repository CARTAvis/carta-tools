#!/usr/bin/env bash
# This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
# Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
# Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
# SPDX-License-Identifier: GPL-3.0-or-later

# Run the tests with the versions in carta-usage.py.lock. Extra arguments go to pytest.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
requirements=$(mktemp)
trap 'rm -f "$requirements"' EXIT
uv export --quiet --script "$here/../carta-usage.py" --no-hashes > "$requirements"
uv run --quiet --no-project --python-preference only-managed --with-requirements "$requirements" --with pytest \
    pytest -p no:cacheprovider "$here" "$@"
