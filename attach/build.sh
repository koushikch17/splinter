#!/bin/bash
# Builds the two test modules, and code with a planted fault, for the virtax_host that runs on this server. It loads nothing.
# Usage: attach/build.sh FOLDER
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$1"
to=$(cd "$1" && pwd)
source=$(echo /usr/src/virtax-host-*)
[ -f "$source/host.c" ] || { ls /usr/src; exit 1; }
installed=$(modinfo -n virtax_host)
case $installed in *.zst) zstd -qdf "$installed" -o "$to/stock.ko" ;; *) cp "$installed" "$to/stock.ko" ;; esac
id() { readelf -n "$1" | sed -n 's/.*Build ID: //p'; }
cp -r "$source" "$to/again"
make -s -C "$to/again" >"$to/build.log" 2>&1 || { tail -30 "$to/build.log"; exit 1; }
echo "virtax_host as installed: $(id "$to/stock.ko")"
echo "the same source, built again: $(id "$to/again/virtax_host.ko")"
# take: only takes over, and brings the repair
cp -r "$source" "$to/mended"
python3 "$here/shell/repair/add.py" "$to/mended"
python3 "$here/take/take.py" "$to/mended" "$to/virtax_take" virtax_take take "$to/stock.ko"
make -s -C "$to/virtax_take" >>"$to/build.log" 2>&1 || { tail -30 "$to/build.log"; exit 1; }
# attach: the shell with the trial, the gate and the repair, and a brain with a planted fault
export ATTACH=1
bash "$here/shell/join.sh" "$source" "$to/attach" shell
make -s -C "$to/attach" >>"$to/build.log" 2>&1 || { tail -30 "$to/build.log"; exit 1; }
EDIT="python3 $here/shell/plant.py" bash "$here/shell/join.sh" "$source" "$to/bad" brain virtax_brain_bad
make -s -C "$to/bad" SYMBOLS="$to/attach/Module.symvers" >>"$to/build.log" 2>&1 || { tail -30 "$to/build.log"; exit 1; }
ls -l "$to"/{virtax_take,attach,bad}/*.ko
