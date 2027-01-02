#!/bin/bash
# Puts virtax's programs with our changes on a server that has virtax as it is released. The kernel module is not touched.
# Usage: proof/our-programs.sh PROGRAMS.tgz, after module/attach/stock.sh. It ends every machine.
set -euo pipefail
id() { sudo cat /sys/module/virtax_host/notes/.note.gnu.build-id | xxd -p | tr -d '\n'; }
before=$(id)
mkdir -p ~/programs
tar -xzf "$1" -C ~/programs
. ~/splinter.env
sudo systemctl stop virtax-worker virtax-storage virtax-ingress virtax-console virtax-control
# The worker keeps spare monitors ready: an old one left here would run the next machine.
sudo pkill -x virtax-vmm || true
for program in control console worker vmm ingress; do
    sudo install -m 755 ~/programs/virtax-$program /usr/local/bin/virtax-$program
done
install -m 755 ~/programs/vx ~/.local/bin/vx
sudo systemctl start virtax-control
sleep 2
sudo systemctl start virtax-console virtax-storage virtax-worker virtax-ingress
for _ in $(seq 30); do vx node list 2>/dev/null | grep -q 'worker.*alive' && break; sleep 1; done
vx node list
[ "$(id)" = "$before" ] || { echo "our-programs: another kernel module runs now" >&2; exit 1; }
echo "the kernel module is still virtax's own: build ID $before"
