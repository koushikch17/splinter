#!/bin/bash
# Builds virtax's module as a shell with its first brain built in, and two brains that can be loaded, into a folder.
# Usage: module/live/build.sh FOLDER. It loads nothing. SOURCE and KERNELDIR can name another source or kernel.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
source=${SOURCE:-/usr/src/virtax-host-0.1.28}
mkdir -p "$1"
to=$(cd "$1" && pwd)
python3 "$here/split.py" "$source" "$to/host" shell
make -s -C "$to/host"
for brain in a b; do
    python3 "$here/split.py" "$source" "$to/$brain" brain "virtax_brain_$brain"
    make -s -C "$to/$brain" SYMBOLS="$to/host/Module.symvers"
done
ls -l "$to"/{host,a,b}/*.ko
