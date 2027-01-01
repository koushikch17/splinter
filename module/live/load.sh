#!/bin/bash
# Puts the module that build.sh made in place of the one that runs. Nothing of virtax may run meanwhile.
# Usage: module/live/load.sh FOLDER
set -euo pipefail
sudo systemctl stop virtax-worker virtax-storage virtax-ingress virtax-console virtax-control
sudo pkill -x virtax-vmm || true
# A loaded brain holds the module. The one built in takes over, and the others can go.
if [ -e /sys/module/virtax_host/parameters/brain ]; then
    echo built-in | sudo tee /sys/module/virtax_host/parameters/brain >/dev/null 2>&1 || true
    for brain in virtax_brain_a virtax_brain_b; do
        for _ in $(seq 20); do [ -d /sys/module/$brain ] || break; sudo rmmod $brain 2>/dev/null || sleep 0.5; done
    done
fi
for _ in $(seq 20); do sudo rmmod virtax_host 2>/dev/null && break; sleep 0.5; done
[ ! -d /sys/module/virtax_host ] || { echo "load: the old module is still in use" >&2; exit 1; }
sudo insmod "$1/host/virtax_host.ko"
[ -e /sys/module/virtax_host/parameters/brain ] || { echo "load: this is not the module whose brain can be replaced" >&2; exit 1; }
sudo systemctl start virtax-control
sleep 2
sudo systemctl start virtax-console virtax-storage virtax-worker virtax-ingress
. ~/splinter.env
for _ in $(seq 30); do vx node list 2>/dev/null | grep -q 'worker.*alive' && break; sleep 1; done
vx node list
