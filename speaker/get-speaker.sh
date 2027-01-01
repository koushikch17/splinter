#!/bin/bash
# Fetches virtax 0.1.28's released worker, which has the fabric speaker in it, and puts beside it the glibc of
# this host, which the machine's Alpine image lacks. Nothing is compiled. Run as root on the worker.
set -euo pipefail
place=${SPLINTER_CACHE:-/var/cache/splinter}/virtax-0.1.28
from=https://github.com/boxd-sh/virtax/releases/download/v0.1.28
archive=virtax-server-linux-x86_64.tar.gz
mkdir -p "$place/glibc"
cd "$place"
curl -fsSLO --retry 3 --retry-all-errors "$from/$archive"
curl -fsSL --retry 3 "$from/SHA256SUMS" | grep " $archive\$" | sha256sum -c
tar xzf "$archive" --strip-components=2 ./bin/virtax-worker
rm "$archive"
cp -L /lib64/ld-linux-x86-64.so.2 /lib/x86_64-linux-gnu/{libc.so.6,libm.so.6,libgcc_s.so.1} glibc/
echo "$place is ready"
