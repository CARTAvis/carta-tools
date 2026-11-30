#!/usr/bin/env bash
# This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
# Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
# Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
# SPDX-License-Identifier: GPL-3.0-or-later

# Runs setup.sh in scratch workspaces, and checks that every carta-tools/... path the docs name exists.
set -euo pipefail
unset CDPATH

repo=$(cd -- "$(dirname -- "$0")/../.." && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
failures=0

fail() { echo "FAIL: $*" >&2; failures=$((failures + 1)); }
pass() { echo "ok: $*"; }

# A workspace with a checkout of this repository named carta-tools.
new_workspace() {
    local ws="$scratch/$1"
    mkdir -p "$ws"
    ln -s "$repo" "$ws/carta-tools"
    echo "$ws"
}
setup() { "$1/carta-tools/agent-workspace/setup.sh" >/dev/null 2>&1; }

ws=$(new_workspace fresh)
if setup "$ws" && [ "$(readlink "$ws/AGENTS.md")" = carta-tools/agent-workspace/AGENTS.md ] \
    && [ -f "$ws/AGENTS.md" ] && [ "$(cat "$ws/CLAUDE.md")" = @AGENTS.md ]; then
    pass "a new workspace gets AGENTS.md and CLAUDE.md"
else
    fail "a new workspace gets AGENTS.md and CLAUDE.md"
fi
if setup "$ws" && [ "$(readlink "$ws/AGENTS.md")" = carta-tools/agent-workspace/AGENTS.md ]; then
    pass "a second run changes nothing"
else
    fail "a second run changes nothing"
fi

ws=$(new_workspace old-link)
ln -s carta-tools/workspace/AGENTS.md "$ws/AGENTS.md"
if setup "$ws" && [ "$(readlink "$ws/AGENTS.md")" = carta-tools/agent-workspace/AGENTS.md ]; then
    pass "a link to the old path is replaced"
else
    fail "a link to the old path is replaced"
fi

ws=$(new_workspace own-agents)
echo mine > "$ws/AGENTS.md"
if ! setup "$ws" && [ "$(cat "$ws/AGENTS.md")" = mine ]; then
    pass "an AGENTS.md of the user's own is kept, and the script fails"
else
    fail "an AGENTS.md of the user's own is kept, and the script fails"
fi

ws=$(new_workspace own-claude)
echo "# my notes" > "$ws/CLAUDE.md"
if setup "$ws" && [ "$(cat "$ws/CLAUDE.md")" = "# my notes" ]; then
    pass "a CLAUDE.md of the user's own is left as it is"
else
    fail "a CLAUDE.md of the user's own is left as it is"
fi

mkdir -p "$scratch/renamed"
ln -s "$repo" "$scratch/renamed/tools"
if ! "$scratch/renamed/tools/agent-workspace/setup.sh" >/dev/null 2>&1 && [ ! -e "$scratch/renamed/AGENTS.md" ] \
    && [ ! -L "$scratch/renamed/AGENTS.md" ]; then
    pass "a checkout not named carta-tools is refused"
else
    fail "a checkout not named carta-tools is refused"
fi

ws=$(new_workspace home)
for home in "$ws" "$ws/"; do
    if ! HOME="$home" setup "$ws" && [ ! -e "$ws/AGENTS.md" ] && [ ! -L "$ws/AGENTS.md" ]; then
        pass "a checkout directly in the home folder $home is refused"
    else
        fail "a checkout directly in the home folder $home is refused"
    fi
done

# Every carta-tools/... path in the docs exists, other than patterns such as <repository>, the
# literal carta-tools/... and the old path that the README names on purpose.
missing=$(find "$repo/agent-workspace" -name '*.md' -exec grep -ohE 'carta-tools/[A-Za-z0-9_./<>-]+' {} + \
    | sed 's/\.*$//' | grep -v '<' | grep -Fvx -e carta-tools/ -e carta-tools/workspace/AGENTS.md \
    | sort -u | while read -r path; do
        [ -e "$repo/${path#carta-tools/}" ] || echo "$path"
    done || true)
if [ -z "$missing" ]; then
    pass "every carta-tools path in the docs exists"
else
    fail "these carta-tools paths in the docs do not exist: $missing"
fi

[ "$failures" -eq 0 ] || exit 1
