#!/bin/bash
# Builds virtax's module with a replaceable part and the repair of failed pages, two such parts, and the hook on memory failures, into a folder.
# Usage: module/first/build.sh FOLDER. It loads nothing.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
to=$1
source=$(ls -d /usr/src/virtax-host-0.1.28)
rm -rf "$to/host" "$to/part" "$to/catch"
mkdir -p "$to"
cp -r "$source" "$to/host"
cp -r "$here/part" "$here/catch" "$to/"
cp "$here/part/part.h" "$to/host/c/"
python3 "$here/shell.py" "$to/host"
python3 "$here/mend.py" "$to/host"
make -s -C "$to/host"
kernel=/lib/modules/$(uname -r)/build
make -s -C "$kernel" M="$to/part" KBUILD_EXTRA_SYMBOLS="$to/host/Module.symvers" modules
make -s -C "$kernel" M="$to/catch" KBUILD_EXTRA_SYMBOLS="$to/host/Module.symvers" modules
ls -l "$to"/*/*.ko
