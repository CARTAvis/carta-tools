#!/usr/bin/env bash
# This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
# Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
# Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
# SPDX-License-Identifier: GPL-3.0-or-later

# Make the folder above this carta-tools checkout a CARTA workspace for coding agents.
# AGENTS.md there links to agent-workspace/AGENTS.md, so it stays current with git pull.
# CLAUDE.md there imports AGENTS.md.
set -euo pipefail
unset CDPATH

checkout=$(cd -- "$(dirname -- "$0")/.." && pwd)
workspace=$(dirname "$checkout")
target=carta-tools/agent-workspace/AGENTS.md

# The docs name their paths from the workspace, through the folder name carta-tools.
if [ "$(basename "$checkout")" != carta-tools ]; then
    echo "error: the checkout is $checkout. Its folder must be named carta-tools." >&2
    exit 1
fi
home=${HOME:-}
if [ "$workspace" = "${home%/}" ] || [ "$workspace" = / ]; then
    echo "error: $checkout is directly in $workspace." >&2
    echo "Clone carta-tools into a folder that holds only CARTA repositories, such as ~/carta." >&2
    exit 1
fi
echo "workspace: $workspace"

if [ "$(readlink "$workspace/AGENTS.md" 2>/dev/null)" = "$target" ]; then
    echo "AGENTS.md is already linked"
elif [ "$(readlink "$workspace/AGENTS.md" 2>/dev/null)" = carta-tools/workspace/AGENTS.md ]; then
    # Before agent-workspace/ held it, AGENTS.md was in workspace/.
    ln -sfn "$target" "$workspace/AGENTS.md"
    echo "relinked $workspace/AGENTS.md to $target"
elif [ -e "$workspace/AGENTS.md" ] || [ -L "$workspace/AGENTS.md" ]; then
    echo "error: $workspace/AGENTS.md exists and is not a link to $target." >&2
    echo "Move it away, and run this script again." >&2
    exit 1
else
    ln -s "$target" "$workspace/AGENTS.md"
    echo "linked $workspace/AGENTS.md"
fi

if [ ! -e "$workspace/CLAUDE.md" ] && [ ! -L "$workspace/CLAUDE.md" ]; then
    printf '@AGENTS.md\n' > "$workspace/CLAUDE.md"
    echo "wrote $workspace/CLAUDE.md"
elif ! grep -Fqx '@AGENTS.md' "$workspace/CLAUDE.md" 2>/dev/null; then
    echo "$workspace/CLAUDE.md exists. Add the line @AGENTS.md to it." >&2
fi
