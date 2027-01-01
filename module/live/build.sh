#!/bin/bash
# Builds virtax's module as a shell with its first brain built in, and two brains that can be loaded, into a folder. It loads nothing.
# Usage: module/live/build.sh FOLDER               FOLDER/host/virtax_host.ko, in place of virtax's own
#        ATTACH=1 module/live/build.sh FOLDER      FOLDER/host/virtax_attach.ko, which takes over virtax's own while it runs
# SOURCE and KERNELDIR can name another source or kernel. BRAINS names the brains to build: "a b", or "" for none.
# For ATTACH virtax's source is built as it is first, into FOLDER/again. The module takes over only that very build. With
# MADE_FOR, the build ID that runs, it stops when the source gives another one.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
source=${SOURCE:-$(ls -d /usr/src/virtax-host-* 2>/dev/null | sort -V | tail -1)}
[ -f "$source/host.c" ] || { echo "build: virtax's source is not in ${source:-/usr/src}" >&2; exit 1; }
mkdir -p "$1"
to=$(cd "$1" && pwd)
if [ "${ATTACH:-}" ]; then
    rm -rf "$to/again"
    cp -r "$source" "$to/again"
    make -s -C "$to/again"
    again=$(readelf -n "$to/again/virtax_host.ko" | sed -n 's/.*Build ID: //p')
    [ "${MADE_FOR:=$again}" = "$again" ] || { echo "build: the virtax_host that runs is build $MADE_FOR, and the source in $source gives $again: we do not know its code" >&2; exit 1; }
    export MADE_FOR
fi
python3 "$here/split.py" "$source" "$to/host" shell
make -s -C "$to/host"
for brain in ${BRAINS-a b}; do
    python3 "$here/split.py" "$source" "$to/$brain" brain "virtax_brain_$brain"
    make -s -C "$to/$brain" SYMBOLS="$to/host/Module.symvers"
done
ls -l "$to"/*/*.ko
