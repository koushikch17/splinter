#!/bin/bash
# Runs hold.py, then virtax's own tests of its module while brains a and b are swapped all the time.
# Usage: module/live/virtax_tests.sh FOLDER, after load.sh FOLDER. It stops virtax and ends every machine: use a server you can spare.
# With --own it runs the same tests on virtax's own module, without a swap: what fails there too is not ours.
# The 29 tests that need the module built with virtax's test hooks are left out.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
to=$(cd "$1" && pwd)/tests
says=/sys/module/virtax_host/parameters
wanted=106
commit=$(cat "$here/../../virtax/COMMIT")
mkdir -p "$to/zig" "$to/virtax"

echo "== build the tests of virtax $commit"
cd "$to/virtax"
[ -d .git ] || git init -q
git fetch -q --depth 1 https://github.com/boxd-sh/virtax.git "$commit"
git checkout -q "$commit"
if [ ! -x "$to/zig/ziglang/zig" ]; then
    python3 -m pip download -q --no-deps -d "$to/zig" ziglang==0.17.1
    python3 -m zipfile -e "$to"/zig/ziglang-*.whl "$to/zig"
    chmod +x "$to/zig/ziglang/zig"
fi
[ ! -f ~/.cargo/env ] || . ~/.cargo/env
PATH=$to/zig/ziglang:$PATH cargo test -q --locked --package virtax-host-module --test memory --no-run --message-format=json >"$to/built"
test=$(sed -n 's/.*"executable":"\([^"]*\/memory-[^"]*\)".*/\1/p' "$to/built")
skips=()
while read -r name; do skips+=(--skip "$name"); done < <(grep -v -e '^#' -e '^$' worker/kernel/tests/memory/hooked)
found=$("$test" --list --ignored "${skips[@]}" | grep -c ': test$')
[ "$found" = "$wanted" ] || { echo "virtax_tests: $found tests need no hooks, not $wanted" >&2; exit 1; }

echo "== stop virtax"
sudo systemctl stop virtax-worker virtax-storage virtax-ingress virtax-console virtax-control
sudo pkill -x virtax-vmm || true
# The worker may have ordered memory put away into a file: the tests order that themselves.
sudo python3 - <<'P'
import fcntl, os, struct
control = os.open('/dev/virtax-control', os.O_RDWR)
fcntl.ioctl(control, 3 << 30 | 4128 << 16 | ord('x') << 8 | 11, bytearray(struct.pack('<4096s3Q2I', b'', 2**64 - 1, 0, 0, 0, 0)))
held = bytearray(40)
fcntl.ioctl(control, 3 << 30 | 40 << 16 | ord('x') << 8 | 12, held)
print('the module holds', dict(zip(('in_memory', 'put_away', 'room', 'layers', 'regions'), struct.unpack('<5Q', held))))
P

# Five of the tests make a mapping of the module's memory executable. Ubuntu forbids that for everything in /dev.
findmnt -no OPTIONS /dev
sudo mount -o remount,exec /dev

if [ "${2:-}" = --own ]; then
    sudo rmmod virtax_host
    sudo modprobe virtax_host
    [ ! -e $says/brain ] || { echo "virtax_tests: this is not virtax's own module" >&2; exit 1; }
    echo "== $wanted tests on virtax's own module"
    sudo env VIRTAX_TRY_QUIET=1 timeout -k 30 50m "$test" --ignored --nocapture --test-threads 1 "${skips[@]}"
    exit
fi

for brain in a b; do [ -d /sys/module/virtax_brain_$brain ] || sudo insmod "$to/../$brain/virtax_brain_$brain.ko"; done

bad=0
since=$(date +%s)
echo "== hold one call inside"
sudo python3 "$here/hold.py" || bad=1

echo "== $wanted tests beside swaps, and every page is looked at"
echo Y | sudo tee $says/check_always >/dev/null
wrong=$(cat $says/pages_wrong) checked=$(cat $says/pages_checked) unsure=$(cat $says/pages_unsure)
# Swaps to the other brain as soon as the last swap is over. Writes: swaps done, swaps undone, orders refused.
sudo rm -f "$to/stop" "$to/swapped"
sudo sh -c '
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
    done' swaps "$says" "$to" &
swaps=$!
trap 'touch "$to/stop"' EXIT
began=$SECONDS
sudo env VIRTAX_TRY_QUIET=1 timeout -k 30 50m "$test" --ignored --nocapture --test-threads 1 "${skips[@]}" 2>&1 | tee "$to/said" || true
took=$((SECONDS - began))
touch "$to/stop"
for _ in $(seq 60); do [ -e /proc/$swaps ] || break; sleep 0.5; done
if [ -e /proc/$swaps ]; then echo "FAIL the last swap does not end: $(cat $says/state)"; bad=1; fi

read -r passed failed < <(sed -n 's/^test result: .* \([0-9]*\) passed; \([0-9]*\) failed;.*/\1 \2/p' "$to/said" | tail -1) || true
read -r swapped undone refused < <(cat "$to/swapped" 2>/dev/null) || true
trouble=$(sudo journalctl -k --no-pager --since "@$since" | grep -E 'BUG:|WARNING:|Oops|Call Trace|general protection|blocked for more than' || true)
echo "== result"
sudo sed 's/ [a-z_0-9]*=0//g' $says/calls || true
echo "tests: ${passed:-0} passed, ${failed:-?} failed, in $took s"
wrong=$(($(cat $says/pages_wrong) - wrong)) checked=$(($(cat $says/pages_checked) - checked)) unsure=$(($(cat $says/pages_unsure) - unsure))
echo N | sudo tee $says/check_always >/dev/null
echo "pages: $checked looked at, $unsure of them without an answer, $wrong called wrong"
echo "swaps: ${swapped:-0} done, ${undone:-0} undone, ${refused:-0} refused"
if [ "${passed:-0}" -lt "$wanted" ]; then
    echo "FAIL fewer than $wanted tests passed"
    sed -n '/^failures:$/,$p' "$to/said" | tail -40
    bad=1
fi
[ "$wrong" = 0 ] && [ "$checked" -gt 1000000 ] || { echo "FAIL the gate called a right page wrong ($(cat $says/wrong)), or saw too few"; bad=1; }
[ "${swapped:-0}" -gt 0 ] || { echo "FAIL no swap was done"; bad=1; }
[ "${refused:-0}" = 0 ] || { echo "FAIL an order to swap was refused"; bad=1; }
[ -z "$trouble" ] || { echo "FAIL the kernel says:"; echo "$trouble"; bad=1; }
echo built-in | sudo tee $says/brain >/dev/null || true
for _ in $(seq 50); do [ "$(cat $says/state)" = idle ] && break; sleep 0.1; done
sudo rmmod virtax_brain_a virtax_brain_b || { echo "FAIL the brains cannot be taken out"; bad=1; }
echo "== what the split costs"
sudo python3 "$here/cost.py" "$(dirname "$to")" "$test" || bad=1
[ $bad = 0 ] && echo "virtax_tests: all right"
exit $bad
