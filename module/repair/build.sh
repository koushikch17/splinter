#!/bin/bash
# Builds virtax's module with the repair of failed pages, and the hook on memory failures, into a folder. It loads nothing.
# Usage: module/repair/build.sh FOLDER
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
to=$1
rm -rf "$to/host" "$to/catch"
mkdir -p "$to"
cp -r /usr/src/virtax-host-0.1.28 "$to/host"
cp -r "$here/../first/catch" "$to/"
python3 "$here/add.py" "$to/host"
make -s -C "$to/host"
make -s -C "/lib/modules/$(uname -r)/build" M="$to/catch" KBUILD_EXTRA_SYMBOLS="$to/host/Module.symvers" modules
ls -l "$to"/*/*.ko
