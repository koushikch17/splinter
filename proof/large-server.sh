#!/bin/bash
# proof/large.py for 4 GB, and then for 8 GB, on a server of our own. Usage: proof/large-server.sh, on a server with our programs.
# The size that does not fit is refused before anything is made. 8 GB is tried only when 4 GB was healed.
set -uo pipefail
cd "$(dirname "$0")/.."
. ~/splinter.env
echo "== before"
free -m
df -h / /var/tmp /run
vx node list
echo "== machines that run here now: each takes from what virtax may give"
vx machine list
code=0
for size in "4096 --minutes 40" "8192 --minutes 55"; do
    echo "== $size"
    proof/run.sh proof/large.py --memory $size
    code=$?
    [ $code = 3 ] && echo "== it does not fit here: this is no result about the search"
    [ $code = 0 ] || break
done
echo "== after"
free -m
df -h / /var/tmp /run
vx machine list
vx point list
exit $code
