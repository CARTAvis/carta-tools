#!/usr/bin/env bash
# This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
# Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
# Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
# SPDX-License-Identifier: GPL-3.0-or-later

# Make the folder above this carta-tools checkout a CARTA workspace for coding agents.
# AGENTS.md there links to workspace/AGENTS.md, so it stays current with git pull.
# CLAUDE.md there imports AGENTS.md.
set -euo pipefail

checkout=$(cd "$(dirname "$0")/.." && pwd)
workspace=$(dirname "$checkout")

if [ "$workspace" = "$HOME" ] || [ "$workspace" = / ]; then
    echo "error: $checkout is directly in $workspace." >&2
    echo "Clone carta-tools into a folder that holds only CARTA repositories, such as ~/carta." >&2
    exit 1
fi
echo "workspace: $workspace"

if [ -e "$workspace/AGENTS.md" ] || [ -L "$workspace/AGENTS.md" ]; then
    echo "$workspace/AGENTS.md exists. Leaving it as it is." >&2
else
    ln -s "$(basename "$checkout")/workspace/AGENTS.md" "$workspace/AGENTS.md"
    echo "linked $workspace/AGENTS.md"
fi

if [ ! -e "$workspace/CLAUDE.md" ]; then
    printf '@AGENTS.md\n' > "$workspace/CLAUDE.md"
    echo "wrote $workspace/CLAUDE.md"
elif ! grep -qx '@AGENTS.md' "$workspace/CLAUDE.md"; then
    echo "$workspace/CLAUDE.md exists. Add the line @AGENTS.md to it." >&2
fi
