#!/bin/sh
# Swaps between the brains a and b, each as soon as the last swap is over, until FOLDER/stop is there.
# Usage, as root: module/live/swaps.sh /sys/module/virtax_host/parameters FOLDER
# Writes into FOLDER/swapped: swaps done, swaps undone, orders refused.
done=0 undone=0 refused=0
while [ ! -e "$2/stop" ]; do
    next=virtax_brain_a
    [ "$(cat "$1/brain")" != $next ] || next=virtax_brain_b
    if echo $next >"$1/brain"; then
        while [ "$(cat "$1/state")" != idle ]; do sleep 0.01; done
        if [ "$(cat "$1/brain")" = $next ]; then done=$((done + 1)); else undone=$((undone + 1)); fi
    else
        refused=$((refused + 1))
        sleep 1
    fi
    echo "$done $undone $refused" >"$2/swapped"
    sleep 0.05
done
