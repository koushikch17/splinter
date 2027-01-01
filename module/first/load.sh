#!/bin/bash
# Puts the module that build.sh made in place of the one that runs. Nothing of virtax may run meanwhile.
# Usage: module/first/load.sh FOLDER
set -euo pipefail
sudo systemctl stop virtax-worker virtax-storage virtax-ingress virtax-console virtax-control
sudo pkill -x virtax-vmm || true
for _ in $(seq 20); do sudo rmmod virtax_host 2>/dev/null && break; sleep 0.5; done
[ ! -d /sys/module/virtax_host ] || { echo "load: the old module is still in use" >&2; exit 1; }
sudo insmod "$1/host/virtax_host.ko"
[ -e /sys/module/virtax_host/parameters/swaps ] || { echo "load: this is not the module with a replaceable part" >&2; exit 1; }
sudo systemctl start virtax-control
sleep 2
sudo systemctl start virtax-console virtax-storage virtax-worker virtax-ingress
. ~/splinter.env
for _ in $(seq 30); do vx node list 2>/dev/null | grep -q 'worker.*alive' && break; sleep 1; done
vx node list
