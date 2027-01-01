#!/bin/bash
# Builds virtax's module with the repair of failed pages into a folder. It loads nothing.
# Usage: module/repair/build.sh FOLDER
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
to=$1
rm -rf "$to/host"
mkdir -p "$to"
cp -r /usr/src/virtax-host-0.1.28 "$to/host"
python3 "$here/add.py" "$to/host"
make -s -C "$to/host"
ls -l "$to/host/virtax_host.ko"
