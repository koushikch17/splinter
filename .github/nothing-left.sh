#!/bin/bash
# After setup/try.sh --remove: whether anything of virtax or of ours is still on this server. Used by the tests of it.
set -uo pipefail
work=$(dirname "$(cd "$(dirname "$0")/.." && pwd)")      # where GitHub puts the repository, in a folder of its name
mapping="$(dirname "$work")/_PipelineMapping/*/$(basename "$work")"      # GitHub's own note of where that is
left=$(
    sudo find / \( -path /proc -o -path /sys -o -path "$work" -o -path "$mapping" \) -prune -o \( -iname '*virtax*' -o -name '*splinter*' \) -print 2>/dev/null
    sudo find /sys/fs/bpf -name "*virtax*"
    grep -E '^virtax' /proc/modules
    grep -E '^splinter' /etc/passwd /etc/group
    ip -o link | grep -i virtax
    sudo ip netns | grep vx-
    sudo nft list tables | grep -i virtax
    systemctl list-units --all --no-legend 'virtax*'
    pgrep -a virtax
    dpkg-query -W 2>/dev/null | grep -i virtax
)
if [ "$left" ]; then
    printf 'still here:\n%s\n' "$left"
    exit 1
fi
echo "nothing of it is left"
