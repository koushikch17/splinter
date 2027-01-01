#!/bin/bash
# Builds the attach module for the virtax_host that runs, with module/live/build.sh. Usage: module/attach/build.sh TO RUNNING_BUILD_ID
# The source is built as it is first: only when that gives the build that runs do we know its code and its records.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
version=$(modinfo -F version virtax_host 2>/dev/null || true)
source=${SOURCE:-$(ls -d /usr/src/virtax-host-${version:-*} 2>/dev/null | sort -V | tail -1)}
[ -f "$source/host.c" ] || { echo "virtax's source is not in /usr/src: its package virtax-host-dkms is missing" >&2; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
if ! ATTACH=1 BRAINS="" MADE_FOR=$2 SOURCE=$source bash "$here/../live/build.sh" "$work" >"$work/log" 2>&1; then
    tail -20 "$work/log" >&2
    grep -q '^build: ' "$work/log" || echo "the module cannot be built here" >&2
    exit 1
fi
mkdir -p "$1"
cp "$work/host/Module.symvers" "$1/"
mv "$work/host/virtax_attach.ko" "$1/"      # last: with it the folder counts as built
